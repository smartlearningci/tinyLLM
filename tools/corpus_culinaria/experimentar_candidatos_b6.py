"""B6: pontuação de sequências completas por teacher forcing.
Experiência offline. Não altera pesos, MVP nem dados. B6.2/B6.3 são
simulações exploratórias, nunca autorização de execução em produção.
"""
import argparse,json,math,time,sqlite3
from pathlib import Path
from collections import defaultdict
from contextlib import closing
from statistics import median
import mvp_abc as mvp
import experimentar_extracao_b4 as b4
from avaliar_mvp_abc_massivo import sha,M5B,parameter_eq

def variants():
    result={}
    for n in range(1,13):
        p=f"{n} "+("pessoa" if n==1 else "pessoas")
        result[p]=[p,str(n),f"{n}.",p+"."]
        if n==1:result[p]+=["1 pessoas","1 pessoas."]
    for p in ("Dobro da receita","Metade da receita"):
        result[p]=[p,p+"."]
    return result

def candidates(bot,q,batch_size):
    torch=bot.torch
    prompt="Tarefa: Extrair ajuste de quantidades.\nPergunta: "+q+"\nParâmetro:"
    base=bot.tok.encode(prompt,add_special_tokens=False)
    eos=bot.tok.eos_token_id
    sequences={}
    for p,forms in variants().items():
        for form in forms:
            for space in (" ",""):
                whole=bot.tok.encode(prompt+space+form,add_special_tokens=False)
                if whole[:len(base)]!=base:continue
                suffix=tuple(whole[len(base):]+[eos])
                if len(suffix)<=1 or eos in suffix[:-1]:continue
                if suffix in sequences and sequences[suffix][0]!=p:raise ValueError("Candidatos sobrepostos")
                sequences[suffix]=(p,space+form)
    if {p for p,_ in sequences.values()}!=set(variants()):raise ValueError("Candidato sem tokenização compatível")
    items=list(sequences.items());scores=[]
    with torch.inference_mode():
        for start in range(0,len(items),batch_size):
            chunk=items[start:start+batch_size]
            lengths=[len(base)+len(s)-1 for s,_ in chunk]
            width=max(lengths)
            if width>512:raise ValueError("Contexto excedido")
            inputs=[];masks=[]
            for (s,_),length in zip(chunk,lengths):
                inputs.append(base+list(s[:-1])+[eos]*(width-length))
                masks.append([1]*length+[0]*(width-length))
            x=torch.tensor(inputs,device=bot.device)
            mask=torch.tensor(masks,device=bot.device)
            logits=bot.model(input_ids=x,attention_mask=mask).logits
            for i,(suffix,(p,form)) in enumerate(chunk):
                lp=logits[i,len(base)-1:len(base)-1+len(suffix)].float().log_softmax(-1)
                ids=torch.tensor(suffix,device=bot.device)
                token_lp=lp.gather(1,ids[:,None]).squeeze(1).tolist()
                scores.append(dict(parameter=p,form=form,ids=list(suffix),logp=sum(token_lp),token_logp=token_lp))
    grouped=defaultdict(list)
    for row in scores:grouped[row["parameter"]].append(row)
    def logsum(vals):
        m=max(vals);return m+math.log(sum(math.exp(x-m) for x in vals))
    ranked=[dict(parameter=p,logp=logsum([x["logp"] for x in rr]),best_form=max(rr,key=lambda x:x["logp"])["form"]) for p,rr in grouped.items()]
    ranked.sort(key=lambda x:x["logp"],reverse=True)
    total=logsum([x["logp"] for x in ranked])
    mass=math.exp(total)
    if mass>1.0001:raise ValueError("Massa superior a 1: verificar tokenização")
    for row in ranked:
        row["mass"]=math.exp(row["logp"])
        row["relative"]=math.exp(row["logp"]-total)
    return ranked,scores,min(1.,mass)

def choose(q,ranked,k,recipe,observed):
    # Reutiliza a validação B4 intacta. Sem novas regras linguísticas.
    if observed!="B":return "other",None,"classificação não-B"
    first=ranked[0]["parameter"]
    action,param,why,_=b4.decide(q,first,observed,recipe)
    if action!="clarify":return action,param,why
    for row in ranked[1:k]:
        action,param,why,_=b4.decide(q,row["parameter"],observed,recipe)
        if action=="adjust":return action,param,"concordância com candidato alternativo (exploratório)"
    return "clarify",None,"sem candidato validado"

def main():
    a=argparse.ArgumentParser()
    a.add_argument("--previous",default="relatorios_locais/experiencia_b_v2/resultados.jsonl")
    a.add_argument("--confidence",default="relatorios_locais/experiencia_b_v5/resultados.jsonl")
    a.add_argument("--config",default="relatorios_locais/mvp_abc_massivo_v3/config.json")
    a.add_argument("--model",default="modelos/m5b_abc")
    a.add_argument("--db",default="dados/culinaria/culinaria.sqlite")
    a.add_argument("--out",default="relatorios_locais/experiencia_b_v6")
    a.add_argument("--batch-size",type=int,default=8)
    a.add_argument("--pilot",action="store_true")
    args=a.parse_args()
    if args.batch_size<1:raise SystemExit("Batch inválido")
    cfg=json.loads(Path(args.config).read_text())
    for name,p in [("model_sha",Path(args.model)/"model.safetensors"),("tokenizer_sha",Path(args.model)/"tokenizer.json"),("db_sha",args.db),("mvp_sha",mvp.__file__)]:
        if sha(p)!=cfg[name]:raise SystemExit("SHA diferente do V3: "+name)
    if cfg["model_sha"]!=M5B:raise SystemExit("Checkpoint errado")
    rows=[json.loads(line) for line in Path(args.previous).read_text().splitlines()]
    conf={r["q"]:r for r in map(json.loads,Path(args.confidence).read_text().splitlines())}
    assert len(rows)==918 and all(r["version"]=="B4" for r in rows)
    groups=defaultdict(list)
    for r in rows:groups[r["q"]].append(r)
    assert len(groups)==187 and set(groups)==set(conf)
    assert all(r["previous_consistent"] for r in conf.values())
    for q,rr in groups.items():
        assert all(r["observed"]==conf[q]["observed"] and r.get("llm")==conf[q]["llm"] for r in rr)
    if args.pilot:
        questions=["Tenho 9 pessoas para jantar. Ajustas?","Vamos jantar a sete.","Vamos jantar às sete.","Quanto tempo demora para 4 pessoas?","Somos 2 adultos e uma criança.","Faz para 8, por favor."]
        groups={q:groups[q] for q in questions}
        if args.out=="relatorios_locais/experiencia_b_v6":args.out+="_piloto"
    db=Path(args.db).resolve()
    with closing(sqlite3.connect(db.as_uri()+"?mode=ro",uri=True)) as con:
        recipes=[json.loads(con.execute("SELECT payload FROM recipes WHERE url=?",(url,)).fetchone()[0]) for url in cfg["recipes"]]
    root=Path(args.out);root.mkdir(parents=True,exist_ok=True)
    target=root/"resultados.jsonl"
    if target.exists():raise SystemExit("Usa outra pasta --out.")
    bot=mvp.Assistant(args.model,"cpu",True)
    results=[];decisions=[]
    print("[OK] Perguntas:",len(groups),"| parâmetros:",len(variants()),flush=True)
    with target.open("x",encoding="utf-8") as f:
        for i,(q,rr) in enumerate(groups.items(),1):
            observed=conf[q]["observed"];t=time.perf_counter()
            ranked,forms,mass=candidates(bot,q,args.batch_size) if observed=="B" else ([],[],None)
            elapsed=time.perf_counter()-t
            expected={r.get("p") for r in rr if r["expected_action"]=="adjust"}
            rank=next((j for j,z in enumerate(ranked,1) if z["parameter"] in expected),None)
            ev=b4.evidence(q)
            evparam=None
            if not ev["risks"] and not ev["unknown"] and len(ev["numbers"])+len(ev["factors"])==1:
                if ev["numbers"]:
                    n=ev["numbers"][0]
                    evparam=f"{n} "+("pessoa" if n==1 else "pessoas")
                else:evparam=ev["factors"][0]
            evidence_rank=next((j for j,z in enumerate(ranked,1) if z["parameter"]==evparam),None)
            per=[]
            for r in rr:
                for k in (1,2,3):
                    action,param,why=choose(q,ranked,k,recipes[r["recipe"]],observed)
                    expected_action=r["expected_action"]
                    correct=action==expected_action and (action!="adjust" or parameter_eq(param,r["p"]))
                    if expected_action=="unsupported":correct=None if action=="other" else False
                    wrong=action=="adjust" and (expected_action!="adjust" or not parameter_eq(param,r["p"]))
                    d=dict(id=r["id"],kind=r["kind"],q=q,k=k,action=action,parameter=param,reason=why,correct=correct,wrong_adjust=wrong,b4_correct=r["correct"],b4_wrong=r["wrong_adjust"])
                    per.append(d);decisions.append(d)
            item=dict(q=q,n=len(rr),observed=observed,free=conf[q]["llm"],class_scores=conf[q]["class_scores"],expected=sorted(expected),expected_rank=rank,evidence=ev,evidence_rank=evidence_rank,candidate_mass=mass,other_sequence_mass=1-mass if mass is not None else None,ranking=ranked,forms=forms,scoring_seconds=elapsed,decisions=per)
            results.append(item);f.write(json.dumps(item,ensure_ascii=False)+"\n");f.flush()
            print(f"[{i}/{len(groups)}] {q} | classe={observed} | livre={item['free']!r} | esperado={item['expected']} posição={rank} | evidência posição={evidence_rank} | massa={mass} | {elapsed:.3f}s",flush=True)
            for j,z in enumerate(ranked[:3],1):print(f"  {j}. {z['parameter']} | relativa={z['relative']:.6%} | massa={z['mass']:.6%}",flush=True)
            if any(d["wrong_adjust"] for d in per):print("  [AVISO] Ajuste incorreto em simulação",flush=True)
    report=dict(unique_questions=len(results),cases=sum(r["n"] for r in results),pilot=args.pilot,input_sha=sha(args.previous),confidence_sha=sha(args.confidence),strategies={},ranking={})
    valid=[r for r in results if r["expected"]]
    report["ranking"]=dict(n=len(valid),top1=sum(r["expected_rank"]==1 for r in valid),top2=sum(r["expected_rank"] in (1,2) for r in valid),top3=sum(r["expected_rank"] in (1,2,3) for r in valid),missing=sum(r["expected_rank"] is None for r in valid))
    for k in (1,2,3):
        report["strategies"][str(k)]={}
        for kind in sorted({d["kind"] for d in decisions}):
            rr=[d for d in decisions if d["kind"]==kind and d["k"]==k]
            report["strategies"][str(k)][kind]=dict(n=len(rr),scored=sum(d["correct"] is not None for d in rr),correct=sum(d["correct"] is True for d in rr),wrong_adjust=sum(d["wrong_adjust"] for d in rr),clarify=sum(d["action"]=="clarify" for d in rr),recovered=sum(d["correct"] is True and d["b4_correct"] is False for d in rr),regressed=sum(d["correct"] is False and d["b4_correct"] is True for d in rr))
    report["median_scoring_seconds"]=median(r["scoring_seconds"] for r in results if r["observed"]=="B")
    report["diagnostics"]=[{k:r[k] for k in ("q","free","expected","expected_rank","evidence_rank","candidate_mass","ranking")} for r in results if r["q"] in ("Tenho 9 pessoas para jantar. Ajustas?","Vamos jantar a sete.","Vamos jantar às sete.","Quanto tempo demora para 4 pessoas?") or any(d["wrong_adjust"] for d in r["decisions"])]
    (root/"resumo.json").write_text(json.dumps(report,ensure_ascii=False,indent=2))
    print("===== B6 =====\n"+json.dumps(report,ensure_ascii=False,indent=2),flush=True)
    print("[AVISO] Probabilidades condicionadas a formas enumeradas, não calibradas. Massa restante inclui grafias não enumeradas; não é rejeição semântica. Top-k com evidência pode sobrepor-se ao LLM; apenas diagnóstico. Tempo de pontuação em batch, não latência Raspberry Pi.",flush=True)
if __name__=="__main__":main()
