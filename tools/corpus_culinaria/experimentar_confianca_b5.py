"""B5: diagnóstico de confiança, sem alterar decisões B4 ou treinar.
Reexecuta apenas perguntas distintas. Scores não calibrados.
"""
import argparse,json,math,hashlib,time
from pathlib import Path
from collections import defaultdict
from statistics import median
import mvp_abc as mvp
import experimentar_extracao_b4 as b4
from avaliar_mvp_abc_massivo import sha,M5B

def infer(bot,q):
    torch=bot.torch
    x=bot.inputs("Tarefa: Classificar intenção.\nPergunta: "+q+"\nClasse:")
    t=time.perf_counter()
    with torch.inference_mode():
        logits=bot.model(input_ids=x).logits[0,-1].float()
        rel=logits[bot.ids].softmax(-1)
        full=logits.softmax(-1)
        order=rel.argsort(descending=True).tolist()
        i,j=order[:2]
        c=bot.classes[i]
        result=dict(observed=c,class_scores={k:float(rel[z]) for z,k in enumerate(bot.classes)},
            class_top=float(rel[i]),class_second=bot.classes[j],class_margin=float(rel[i]-rel[j]),
            class_full=float(full[bot.ids[i]]),class_mass=float(full[bot.ids].sum()),
            classify_seconds=time.perf_counter()-t,llm=None,token_scores=[],complete=None)
        if c!="B":return result
        x=bot.inputs("Tarefa: Extrair ajuste de quantidades.\nPergunta: "+q+"\nParâmetro:")
        t=time.perf_counter()
        out=bot.model.generate(input_ids=x,attention_mask=torch.ones_like(x),
            max_new_tokens=min(128,512-x.shape[1]),do_sample=False,
            pad_token_id=bot.tok.eos_token_id,eos_token_id=bot.tok.eos_token_id,
            return_dict_in_generate=True,output_scores=True)
        ids=out.sequences[0,x.shape[1]:].tolist()
        eos=bot.tok.eos_token_id
        for token,score in zip(ids,out.scores):
            lp=float(score[0].float().log_softmax(-1)[token])
            result["token_scores"].append(dict(id=token,text=bot.tok.decode([token]),logp=lp,p=math.exp(lp),eos=token==eos))
        vals=[z["logp"] for z in result["token_scores"] if not z["eos"]]
        result.update(complete=eos in ids,extract_seconds=time.perf_counter()-t,
            llm=bot.tok.decode(ids[:ids.index(eos)],skip_special_tokens=True).strip() if eos in ids else None,
            extract_geom=math.exp(sum(vals)/len(vals)) if vals else None,
            extract_min=math.exp(min(vals)) if vals else None,
            eos_p=next((z["p"] for z in result["token_scores"] if z["eos"]),None))
        return result

def main():
    a=argparse.ArgumentParser()
    a.add_argument("--previous",default="relatorios_locais/experiencia_b_v2/resultados.jsonl")
    a.add_argument("--config",default="relatorios_locais/mvp_abc_massivo_v3/config.json")
    a.add_argument("--model",default="modelos/m5b_abc")
    a.add_argument("--out",default="relatorios_locais/experiencia_b_v5")
    args=a.parse_args()
    cfg=json.loads(Path(args.config).read_text())
    for name,p in [("model_sha",Path(args.model)/"model.safetensors"),("tokenizer_sha",Path(args.model)/"tokenizer.json"),("mvp_sha",mvp.__file__)]:
        if sha(p)!=cfg[name]:raise SystemExit("SHA diferente do V3: "+name)
    if cfg["model_sha"]!=M5B:raise SystemExit("Checkpoint errado")
    rows=[json.loads(line) for line in Path(args.previous).read_text().splitlines()]
    assert len(rows)==918 and all(r["version"]=="B4" for r in rows)
    groups=defaultdict(list)
    for r in rows:groups[r["q"]].append(r)
    root=Path(args.out);root.mkdir(parents=True,exist_ok=True)
    target=root/"resultados.jsonl"
    if target.exists():raise SystemExit("Usa outra pasta --out.")
    bot=mvp.Assistant(args.model,"cpu",True)
    results=[]
    print("[OK] Casos:",len(rows),"| perguntas distintas:",len(groups),flush=True)
    with target.open("x",encoding="utf-8") as f:
        for i,(q,rr) in enumerate(groups.items(),1):
            z=infer(bot,q)
            consistent=all(r["observed"]==z["observed"] and r.get("llm")==z["llm"] for r in rr)
            # Do not silently score prior decisions against changed predictions.
            actions={r["action"] for r in rr}
            accepted=[r for r in rr if r["action"]=="adjust"]
            # Evaluate accepted adjustments only; not classification accuracy.
            label=None
            if consistent and accepted:
                label=not any(r["wrong_adjust"] for r in accepted)
            item=dict(q=q,n=len(rr),kinds=sorted({r["kind"] for r in rr}),
                actions=sorted(actions),expected=sorted({r["expected_action"] for r in rr}),
                expected_params=sorted({str(r.get("p")) for r in rr}),
                previous_consistent=consistent,accepted_correct=label,
                accepted_count=len(accepted),wrong_adjust_count=sum(r["wrong_adjust"] for r in accepted),**z)
            results.append(item);f.write(json.dumps(item,ensure_ascii=False)+"\n");f.flush()
            print(f"[{i}/{len(groups)}] {q} | classe={z['observed']} | B={z['class_scores']['B']:.6f} | margem={z['class_margin']:.6f} | extração={z['llm']!r} | geom={z.get('extract_geom')} | min={z.get('extract_min')} | ajuste correto={label} | consistente={consistent}",flush=True)
    accepted=[r for r in results if r["accepted_correct"] is not None]
    good=[r for r in accepted if r["accepted_correct"]]
    bad=[r for r in accepted if not r["accepted_correct"]]
    metrics=["class_top","class_margin","class_full","class_mass","extract_geom","extract_min","eos_p"]
    def describe(rr,key):
        v=[r[key] for r in rr if r.get(key) is not None]
        return dict(n=len(v),minimum=min(v),median=median(v),maximum=max(v)) if v else dict(n=0)
    # Pairwise discrimination diagnostic; not a calibrated probability or
    # a validated threshold. Unique utterances avoid recipe repetition bias.
    def auc(key):
        g=[r[key] for r in good if r.get(key) is not None]
        b=[r[key] for r in bad if r.get(key) is not None]
        return sum((x>y)+.5*(x==y) for x in g for y in b)/(len(g)*len(b)) if g and b else None
    report=dict(cases=len(rows),unique_questions=len(results),
        replay_mismatches=sum(not r["previous_consistent"] for r in results),
        accepted_unique=len(accepted),correct_unique=len(good),wrong_unique=len(bad),
        metrics={k:dict(correct=describe(good,k),wrong=describe(bad,k),auc_exploratory=auc(k)) for k in metrics},
        incorrect_adjustments=bad,
        divergence=[r for r in results if r["observed"]=="B" and r["llm"] and "clarify" in r["actions"]],
        thresholds=[])
    # Prespecified threshold grid, descriptive only. No optimal threshold selected.
    for key in ["class_top","class_margin","extract_geom","extract_min"]:
        for threshold in [.5,.8,.9,.95,.99,.999]:
            kept=[r for r in accepted if r.get(key) is not None and r[key]>=threshold]
            report["thresholds"].append(dict(metric=key,threshold=threshold,
                kept=len(kept),correct=sum(r["accepted_correct"] for r in kept),
                wrong=sum(not r["accepted_correct"] for r in kept),
                correct_blocked=sum(r["accepted_correct"] for r in accepted)-sum(r["accepted_correct"] for r in kept)))
    report["input_sha"]=sha(args.previous)
    (root/"resumo.json").write_text(json.dumps(report,ensure_ascii=False,indent=2))
    print("===== RESUMO =====",flush=True)
    print(json.dumps({k:v for k,v in report.items() if k not in ("divergence","incorrect_adjustments")},ensure_ascii=False,indent=2),flush=True)
    for r in bad:print("[AJUSTE INCORRETO]",r["q"],r["llm"],{k:r.get(k) for k in metrics},flush=True)
    print("[AVISO] Scores não calibrados; amostra de erros pequena; grelha descritiva, não valida limiar. Não publicar resultados de origem.",flush=True)
if __name__=="__main__":main()
