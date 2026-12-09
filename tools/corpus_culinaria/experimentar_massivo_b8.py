"""B8: avaliação massiva da trie B7, com decisões B2/B4 e memória Linux.
Não altera o MVP nem o modelo. Resultados locais, sem publicação de receitas.
"""
import argparse,json,time,resource,sqlite3
from pathlib import Path
from statistics import median
from collections import defaultdict,Counter
from contextlib import closing
import mvp_abc as mvp
import experimentar_otimizacao_b7 as b7
import experimentar_candidatos_b6 as b6
from avaliar_mvp_abc_massivo import sha,M5B,parameter_eq

def memory():
    # Linux: ru_maxrss e /proc em KiB. HWM é acumulado no processo.
    result={"peak_rss_mib":resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024}
    for line in Path("/proc/self/status").read_text().splitlines():
        if line.startswith("VmRSS:"):result["rss_mib"]=int(line.split()[1])/1024
    return result

def main():
    a=argparse.ArgumentParser()
    a.add_argument("--model",default="modelos/m5b_abc")
    a.add_argument("--db",default="dados/culinaria/culinaria.sqlite")
    a.add_argument("--config",default="relatorios_locais/mvp_abc_massivo_v3/config.json")
    a.add_argument("--b4",default="relatorios_locais/experiencia_b_v2/resultados.jsonl")
    a.add_argument("--b2",default="relatorios_locais/experiencia_b_v1/resultados.jsonl")
    a.add_argument("--out",default="relatorios_locais/experiencia_b_v8")
    args=a.parse_args()
    cfg=json.loads(Path(args.config).read_text())
    for name,p in [("model_sha",Path(args.model)/"model.safetensors"),("tokenizer_sha",Path(args.model)/"tokenizer.json"),("db_sha",args.db),("mvp_sha",mvp.__file__)]:
        if sha(p)!=cfg[name]:raise SystemExit("SHA diferente do V3: "+name)
    if cfg["model_sha"]!=M5B:raise SystemExit("Checkpoint errado")
    rows=[json.loads(line) for line in Path(args.b4).read_text().splitlines()]
    old={r["id"]:r for r in map(json.loads,Path(args.b2).read_text().splitlines()) if r["version"]=="B2"}
    assert len(rows)==918 and all(r["version"]=="B4" for r in rows) and len(old)==902
    groups=defaultdict(list)
    for r in rows:
        groups[r["q"]].append(r)
        if r["id"] in old:
            assert all(r[k]==old[r["id"]][k] for k in ("q","recipe","kind","p","expected_action"))
    assert len(groups)==187
    db=Path(args.db).resolve()
    with closing(sqlite3.connect(db.as_uri()+"?mode=ro",uri=True)) as con:
        recipes=[json.loads(con.execute("SELECT payload FROM recipes WHERE url=?",(url,)).fetchone()[0]) for url in cfg["recipes"]]
    root=Path(args.out);root.mkdir(parents=True,exist_ok=True)
    target=root/"resultados.jsonl"
    if target.exists():raise SystemExit("Usa outra pasta --out.")
    before=memory();bot=mvp.Assistant(args.model,"cpu",True);loaded=memory()
    import transformers
    print("[CONTROLO] torch",bot.torch.__version__,"transformers",transformers.__version__,"threads",bot.torch.get_num_threads(),flush=True)
    print("[MEMÓRIA] antes",before,"| modelo",loaded,flush=True)
    warm=next(q for q,rr in groups.items() if rr[0]["observed"]=="B")
    bot.classify(warm);b7.trie(bot,warm)
    print("[OK] Aquecimento concluído",memory(),flush=True)
    results=[];decisions=[]
    with target.open("x",encoding="utf-8") as f:
        for i,(q,rr) in enumerate(groups.items(),1):
            t=time.perf_counter();observed,prob=bot.classify(q);ct=time.perf_counter()-t
            consistent=all(r["observed"]==observed for r in rr)
            t=time.perf_counter()
            result=b7.trie(bot,q) if observed=="B" else dict(ranking=[],forms=[],mass=None,forward_calls=0,processed_tokens=0,peak_batch=0)
            st=time.perf_counter()-t
            ranked=result["ranking"]
            expected={r["p"] for r in rr if r["expected_action"]=="adjust"}
            rank=next((j for j,z in enumerate(ranked,1) if z["parameter"] in expected),None)
            per=[]
            for r in rr:
                for k in (1,2,3):
                    t=time.perf_counter()
                    action,param,why=b7.decide(q,result,k,recipes[r["recipe"]],observed)
                    vt=time.perf_counter()-t
                    exp=r["expected_action"]
                    correct=action==exp and (action!="adjust" or parameter_eq(param,r["p"]))
                    if exp=="unsupported":correct=None if action=="other" else False
                    wrong=action=="adjust" and (exp!="adjust" or not parameter_eq(param,r["p"]))
                    prev=old.get(r["id"])
                    d=dict(id=r["id"],kind=r["kind"],k=k,action=action,parameter=param,reason=why,correct=correct,wrong_adjust=wrong,b4_correct=r["correct"],b4_wrong=r["wrong_adjust"],b2_available=prev is not None,b2_correct=prev["correct"] if prev else None,b2_wrong=prev["wrong_adjust"] if prev else None,decision_seconds=vt)
                    per.append(d);decisions.append(d)
            item=dict(q=q,n=len(rr),observed=observed,prob=prob,consistent=consistent,expected=sorted(expected),expected_rank=rank,classify_seconds=ct,scoring_seconds=st,total_inference_seconds=ct+st,memory=memory(),other_sequence_mass=1-result["mass"] if result["mass"] is not None else None,decisions=per,**result)
            results.append(item);f.write(json.dumps(item,ensure_ascii=False)+"\n");f.flush()
            print(f"[{i}/{len(groups)}] {q} | classe={observed} | posição correta={rank} | massa={result['mass']} | {ct+st:.3f}s | RSS={item['memory'].get('rss_mib',0):.1f} MiB | pico={item['memory']['peak_rss_mib']:.1f} MiB | batch={result['peak_batch']}",flush=True)
            for j,z in enumerate(ranked[:3],1):print(f"  {j}. {z['parameter']} | absoluta={z['mass']:.6%} | relativa={z['relative']:.6%}",flush=True)
            if any(d["wrong_adjust"] for d in per):print("  [AVISO] Ajuste incorreto em simulação",flush=True)
    valid=[r for r in results if r["expected"]]
    br=[r for r in results if r["observed"]=="B"]
    report=dict(cases=len(rows),unique_questions=len(results),class_replay_mismatches=sum(not r["consistent"] for r in results),ranking=dict(n=len(valid),top1=sum(r["expected_rank"]==1 for r in valid),top2=sum(r["expected_rank"] in (1,2) for r in valid),top3=sum(r["expected_rank"] in (1,2,3) for r in valid),missing=sum(r["expected_rank"] is None for r in valid)),memory_before=before,memory_loaded=loaded,memory_final=memory(),peak_batch=max(r["peak_batch"] for r in results),median_classify_seconds=median(r["classify_seconds"] for r in results),median_scoring_seconds_B=median(r["scoring_seconds"] for r in br),median_inference_seconds_B=median(r["total_inference_seconds"] for r in br),strategies={},baseline={},input_sha=sha(args.b4),b2_sha=sha(args.b2))
    def summarize(rr,key,wrong):
        return dict(n=len(rr),scored=sum(d[key] is not None for d in rr),correct=sum(d[key] is True for d in rr),wrong_adjust=sum(d[wrong] is True for d in rr))
    for k in (1,2,3):
        report["strategies"][str(k)]={}
        for kind in sorted({d["kind"] for d in decisions}):
            rr=[d for d in decisions if d["kind"]==kind and d["k"]==k]
            common=[d for d in rr if d["b2_available"]]
            s=summarize(rr,"correct","wrong_adjust")
            s.update(clarify=sum(d["action"]=="clarify" for d in rr),recovered_vs_b4=sum(d["correct"] is True and d["b4_correct"] is False for d in rr),regressed_vs_b4=sum(d["correct"] is False and d["b4_correct"] is True for d in rr),common_b2=summarize(common,"b2_correct","b2_wrong"),common_b8=summarize(common,"correct","wrong_adjust"))
            report["strategies"][str(k)][kind]=s
            if k==1:report["baseline"][kind]=dict(b4=summarize(rr,"b4_correct","b4_wrong"),b2=summarize(common,"b2_correct","b2_wrong"))
    report["wrong_adjust_questions"]=[dict(q=r["q"],mass=r["mass"],ranking=r["ranking"][:3],decisions=[d for d in r["decisions"] if d["wrong_adjust"]]) for r in results if any(d["wrong_adjust"] for d in r["decisions"])]
    (root/"resumo.json").write_text(json.dumps(report,ensure_ascii=False,indent=2))
    print("===== B8 =====\n"+json.dumps(report,ensure_ascii=False,indent=2),flush=True)
    print("[AVISO] RSS inclui Python, PyTorch, modelo, cache, dados e alocador; pico acumulado, não memória exclusiva da KV cache. CPU Linux, não Raspberry Pi. Não executa ferramentas de outras classes nem mede cálculo culinário. Top-k exploratório; confiança não calibrada.",flush=True)
if __name__=="__main__":main()
