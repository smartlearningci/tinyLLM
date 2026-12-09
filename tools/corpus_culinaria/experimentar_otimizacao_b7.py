"""B7: piloto de beam search livre e trie exata com KV cache.
Compara com B6 sem alterar modelo, MVP ou SQLite. CPU, apenas diagnóstico.
"""
import argparse,json,math,time,sqlite3
from pathlib import Path
from statistics import median
from collections import defaultdict
from contextlib import closing
import mvp_abc as mvp
import experimentar_extracao_b4 as b4
import experimentar_candidatos_b6 as b6
from avaliar_mvp_abc_massivo import sha,M5B,parameter_eq

def logsum(values):
    m=max(values)
    return m+math.log(sum(math.exp(x-m) for x in values))

def aggregate(forms):
    groups=defaultdict(list)
    for row in forms:groups[row["parameter"]].append(row)
    ranked=[dict(parameter=p,logp=logsum([z["logp"] for z in rr]),
                 best_form=max(rr,key=lambda z:z["logp"])["form"]) for p,rr in groups.items()]
    ranked.sort(key=lambda z:z["logp"],reverse=True)
    total=logsum([z["logp"] for z in ranked]) if ranked else None
    for z in ranked:
        z["mass"]=math.exp(z["logp"])
        z["relative"]=math.exp(z["logp"]-total)
    return ranked,math.exp(total) if total is not None else 0.

def prompt(q):
    return "Tarefa: Extrair ajuste de quantidades.\nPergunta: "+q+"\nParâmetro:"

def trie(bot,q):
    torch=bot.torch
    prefix=prompt(q)
    base=bot.tok.encode(prefix,add_special_tokens=False)
    eos=bot.tok.eos_token_id
    sequences={}
    for p,forms in b6.variants().items():
        for form in forms:
            for space in (" ",""):
                whole=bot.tok.encode(prefix+space+form,add_special_tokens=False)
                if whole[:len(base)]!=base:continue
                suffix=tuple(whole[len(base):]+[eos])
                if len(suffix)<=1 or eos in suffix[:-1]:continue
                if suffix in sequences and sequences[suffix][0]!=p:raise ValueError("Candidatos sobrepostos")
                sequences[suffix]=(p,space+form)
    if {p for p,_ in sequences.values()}!=set(b6.variants()):raise ValueError("Candidato ausente")
    if len(base)+max(map(len,sequences))-1>512:raise ValueError("Contexto excedido")
    # Construir trie: cada prefixo distinto é processado uma única vez.
    children=defaultdict(set)
    for seq in sequences:
        for i,tok in enumerate(seq):children[seq[:i]].add(tok)
    forms=[];calls=0;processed=0;peak=1
    with torch.inference_mode():
        x=torch.tensor([base],device=bot.device)
        out=bot.model(input_ids=x,use_cache=True)
        cache=out.past_key_values
        logits=out.logits[:,-1,:].float().log_softmax(-1)
        del out
        calls+=1;processed+=len(base)
        active=[((),0.,[])]
        while active:
            nxt=[];parents=[];tokens=[]
            for i,(path,lp,history) in enumerate(active):
                for tok in sorted(children[path]):
                    v=float(logits[i,tok])
                    seq=path+(tok,)
                    total=lp+v
                    h=history+[v]
                    if seq in sequences:
                        p,form=sequences[seq]
                        forms.append(dict(parameter=p,form=form,ids=list(seq),logp=total,token_logp=h))
                    if seq in children:
                        nxt.append((seq,total,h));parents.append(i);tokens.append(tok)
            if not nxt:break
            # DynamicCache permite repetir índices: ramifica o contexto
            # sem voltar a executar os tokens da pergunta.
            if not hasattr(cache,"batch_select_indices"):
                raise RuntimeError("Cache sem batch_select_indices; consultar versão transformers.")
            cache.batch_select_indices(torch.tensor(parents,device=bot.device,dtype=torch.long))
            x=torch.tensor(tokens,device=bot.device,dtype=torch.long).unsqueeze(1)
            mask=torch.ones((len(nxt),len(base)+len(nxt[0][0])),device=bot.device,dtype=torch.long)
            out=bot.model(input_ids=x,attention_mask=mask,past_key_values=cache,use_cache=True)
            cache=out.past_key_values
            logits=out.logits[:,-1,:].float().log_softmax(-1)
            del out
            calls+=1;processed+=len(nxt);peak=max(peak,len(nxt))
            active=nxt
    if len(forms)!=len(sequences):raise ValueError("Trie incompleta")
    ranked,mass=aggregate(forms)
    if mass>1.0001:raise ValueError("Massa superior a 1")
    return dict(ranking=ranked,forms=forms,mass=mass,forward_calls=calls,processed_tokens=processed,peak_batch=peak)

def beam(bot,q,width):
    torch=bot.torch
    x=bot.inputs(prompt(q))
    eos=bot.tok.eos_token_id
    # Pesquisa livre: não forçar o modelo a produzir uma quantidade.
    # Comprimento limitado para o contrato curto B; truncados não aceites.
    with torch.inference_mode():
        out=bot.model.generate(input_ids=x,attention_mask=torch.ones_like(x),
             do_sample=False,num_beams=width,num_return_sequences=width,
             length_penalty=0.0,early_stopping=False,
             max_new_tokens=min(24,512-x.shape[1]),pad_token_id=eos,eos_token_id=eos,
             return_dict_in_generate=True,output_scores=True)
        transitions=bot.model.compute_transition_scores(out.sequences,out.scores,out.beam_indices,normalize_logits=True)
    raw=[];valid=[];seen=set()
    for i,seq in enumerate(out.sequences):
        ids=seq[x.shape[1]:].tolist()
        complete=eos in ids
        ids=ids[:ids.index(eos)+1] if complete else ids
        if tuple(ids) in seen:continue
        seen.add(tuple(ids))
        text=bot.tok.decode(ids[:-1] if complete else ids,skip_special_tokens=True).strip()
        lp=transitions[i,:len(ids)].tolist()
        if len(lp)!=len(ids):raise ValueError("Scores beam incompletos")
        param=b4.canonical(text) if complete else None
        row=dict(form=text,ids=ids,complete=complete,logp=sum(lp),token_logp=lp,parameter=param)
        raw.append(row)
        if param in b6.variants():valid.append(row)
    ranked,mass=aggregate(valid)
    return dict(ranking=ranked,forms=raw,mass=mass,beam_width=width)

def decide(q,result,k,r,observed):
    if observed!="B":return "other",None,"classificação não-B"
    if not result["ranking"]:
        return "clarify",None,"nenhum candidato completo válido"
    return b6.choose(q,result["ranking"],k,r,observed)

def main():
    a=argparse.ArgumentParser()
    a.add_argument("--model",default="modelos/m5b_abc")
    a.add_argument("--config",default="relatorios_locais/mvp_abc_massivo_v3/config.json")
    a.add_argument("--db",default="dados/culinaria/culinaria.sqlite")
    a.add_argument("--previous",default="relatorios_locais/experiencia_b_v2/resultados.jsonl")
    a.add_argument("--reference",default="relatorios_locais/experiencia_b_v6_piloto/resultados.jsonl")
    a.add_argument("--out",default="relatorios_locais/experiencia_b_v7_piloto")
    a.add_argument("--repeats",type=int,default=3)
    args=a.parse_args()
    if args.repeats<1:raise SystemExit("repeats inválido")
    cfg=json.loads(Path(args.config).read_text())
    for name,p in [("model_sha",Path(args.model)/"model.safetensors"),("tokenizer_sha",Path(args.model)/"tokenizer.json"),("db_sha",args.db),("mvp_sha",mvp.__file__)]:
        if sha(p)!=cfg[name]:raise SystemExit("SHA diferente do V3: "+name)
    if cfg["model_sha"]!=M5B:raise SystemExit("Checkpoint errado")
    refs=[json.loads(line) for line in Path(args.reference).read_text().splitlines()]
    assert len(refs)==6 and sum(r["n"] for r in refs)==9
    previous=[json.loads(line) for line in Path(args.previous).read_text().splitlines()]
    groups=defaultdict(list)
    for r in previous:groups[r["q"]].append(r)
    for ref in refs:
        assert len(groups[ref["q"]])==ref["n"]
        assert all(r["observed"]==ref["observed"] and r["llm"]==ref["free"] for r in groups[ref["q"]])
    db=Path(args.db).resolve()
    with closing(sqlite3.connect(db.as_uri()+"?mode=ro",uri=True)) as con:
        recipes=[json.loads(con.execute("SELECT payload FROM recipes WHERE url=?",(url,)).fetchone()[0]) for url in cfg["recipes"]]
    root=Path(args.out);root.mkdir(parents=True,exist_ok=True)
    target=root/"resultados.jsonl"
    if target.exists():raise SystemExit("Usa outra pasta --out.")
    bot=mvp.Assistant(args.model,"cpu",True)
    import transformers
    print("[CONTROLO] torch",bot.torch.__version__,"transformers",transformers.__version__,"threads",bot.torch.get_num_threads(),flush=True)
    methods={"beam2":lambda q:beam(bot,q,2),"beam4":lambda q:beam(bot,q,4),"trie":lambda q:trie(bot,q)}
    # Aquecimento separado; não incluir carregamento inicial nos tempos.
    for name,fn in methods.items():
        try:fn(refs[0]["q"]);print("[OK] Aquecimento",name,flush=True)
        except Exception as e:print("[ERRO] Aquecimento",name,repr(e),flush=True)
    results=[]
    with target.open("x",encoding="utf-8") as f:
        for i,ref in enumerate(refs,1):
            q=ref["q"];observed=ref["observed"]
            print(f"\n[{i}/{len(refs)}] {q}",flush=True)
            for name,fn in methods.items():
                samples=[];error=None;result=None
                try:
                    for _ in range(args.repeats):
                        t=time.perf_counter();z=fn(q);samples.append(time.perf_counter()-t)
                        if result is not None and [x["parameter"] for x in z["ranking"]]!=[x["parameter"] for x in result["ranking"]]:raise ValueError("Ranking não reprodutível")
                        result=z
                except Exception as e:error=repr(e)
                if error:
                    item=dict(q=q,method=name,error=error)
                    print("[ERRO]",name,error,flush=True)
                else:
                    rank=result["ranking"]
                    expected=ref["expected"]
                    expected_rank=next((j for j,z in enumerate(rank,1) if z["parameter"] in expected),None)
                    refmass={z["parameter"]:z["mass"] for z in ref["ranking"]}
                    delta=max(abs(z["mass"]-refmass[z["parameter"]]) for z in rank) if name=="trie" else None
                    exact_top3=[z["parameter"] for z in rank[:3]]==[z["parameter"] for z in ref["ranking"][:3]]
                    form_delta=None
                    if name=="trie":
                        oldforms={tuple(z["ids"]):z["logp"] for z in ref["forms"]}
                        newforms={tuple(z["ids"]):z["logp"] for z in result["forms"]}
                        if set(oldforms)!=set(newforms):raise ValueError("Formas diferentes da B6")
                        form_delta=max(abs(newforms[k]-oldforms[k]) for k in oldforms)
                    decisions=[]
                    for r in groups[q]:
                        for k in (1,2):
                            action,param,why=decide(q,result,k,recipes[r["recipe"]],observed)
                            correct=action==r["expected_action"] and (action!="adjust" or parameter_eq(param,r["p"]))
                            wrong=action=="adjust" and (r["expected_action"]!="adjust" or not parameter_eq(param,r["p"]))
                            decisions.append(dict(id=r["id"],k=k,action=action,parameter=param,correct=correct,wrong_adjust=wrong,reason=why))
                    item=dict(q=q,method=name,error=None,seconds=samples,median_seconds=median(samples),
                              b6_seconds=ref["scoring_seconds"],expected=expected,expected_rank=expected_rank,
                              exact_top3=exact_top3,max_mass_delta=delta,max_form_logp_delta=form_delta,
                              decisions=decisions,**result)
                    print(f"[{name}] {median(samples):.3f}s | esperado posição={expected_rank} | massa={result['mass']:.6f} | delta={delta}",flush=True)
                    for j,z in enumerate(rank[:3],1):print(f"  {j}. {z['parameter']} | massa={z['mass']:.6%}",flush=True)
                    for z in result["forms"] if name.startswith("beam") else []:
                        print("  sequência:",repr(z["form"]),"completa:",z["complete"],flush=True)
                results.append(item);f.write(json.dumps(item,ensure_ascii=False)+"\n");f.flush()
    report=dict(reference_sha=sha(args.reference),repeats=args.repeats,methods={})
    for name in methods:
        rr=[r for r in results if r["method"]==name and r["error"] is None]
        valid=[r for r in rr if r["expected"]]
        s=dict(n=len(rr),errors=sum(r["method"]==name and r["error"] is not None for r in results),
               median_seconds=median(r["median_seconds"] for r in rr) if rr else None,
               top1=sum(r["expected_rank"]==1 for r in valid),top2=sum(r["expected_rank"] in (1,2) for r in valid),
               expected_n=len(valid),exact_top3=sum(r["exact_top3"] for r in rr))
        for k in (1,2):
            ds=[d for r in rr for d in r["decisions"] if d["k"]==k]
            s["decision_top"+str(k)]=dict(n=len(ds),correct=sum(d["correct"] for d in ds),wrong_adjust=sum(d["wrong_adjust"] for d in ds))
        if name=="trie" and rr:
            s["max_mass_delta"]=max(r["max_mass_delta"] for r in rr)
            s["max_form_logp_delta"]=max(r["max_form_logp_delta"] for r in rr)
            s["numerically_equivalent"]=len(rr)==6 and s["max_mass_delta"]<1e-4 and s["max_form_logp_delta"]<0.01
        report["methods"][name]=s
    (root/"resumo.json").write_text(json.dumps(report,ensure_ascii=False,indent=2))
    print("===== B7 =====\n"+json.dumps(report,ensure_ascii=False,indent=2),flush=True)
    print("[AVISO] Beam mass is partial; relative scores not comparable to exhaustive B6. No calibrated rejection. Timings CPU pilot, excludes classification. Semantic errors remain possible.",flush=True)
if __name__=="__main__":main()
