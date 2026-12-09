"""C1 candidatos: piloto sobre as falhas V3 e controlos.
Reutiliza a trie B7; não altera MVP, modelo, DB ou regras linguísticas.
A quantidade/unidade é condicionada pela evidência explícita da pergunta.
"""
import argparse,json,math,random,re,sqlite3,time
from pathlib import Path
from collections import defaultdict
from contextlib import closing
from statistics import median
import mvp_abc as mvp
import tools_c1 as tools
import ingredientes_normalizados as ix
import experimentar_otimizacao_b7 as b7
from avaliar_mvp_abc_massivo import sha,M5B

FAIL_IDS={631,633,703,916,1183,1439,1440,1441,1488,1489,1490}
MASS={"g","kg","mg"}
VOLUME={"ml","l","dl","cl"}
UNCONFIRMED="Não foi possível confirmar uma quantidade comparável para esse ingrediente."

def available(q):
    text=ix.key(tools.normalizar(mvp.normalizar_pedido(q)))
    numbers=re.findall(tools.NUM,text)
    if len(numbers)!=1 or re.search(r"[-−+]\s*\d",text):return None
    m=re.search(r"(?<![\w.,/])("+tools.NUM+r")\s+("+ix.UNITS+r")\b",text)
    if not m or m[1]!=numbers[0]:return None
    try:
        if tools.numero(m[1])<0:return None
    except (ValueError,ZeroDivisionError):return None
    return m[1],m[2]

def build(q,r):
    measurement=available(q)
    if measurement is None:return {}
    n,u=measurement
    group=MASS if u in MASS else VOLUME
    catalog=ix.index_recipe(r)
    ownership=defaultdict(set)
    for item in catalog:
        for alias in item["aliases"]:ownership[alias].add(item["index"])
    candidates={}
    for item in catalog:
        if item["pending"] or not item["quantity"] or item["unit"] not in group:continue
        name=item["name"]
        if len(ownership[name])!=1:continue
        canonical=f"Tenho {n} {u} de {name}."
        forms=set()
        for alias in item["aliases"]:
            if not alias or len(ownership[alias])!=1:continue
            for de in (" de "," "):
                form=f"Tenho {n} {u}{de}{alias}"
                forms.update((form+".",form))
        if forms:candidates[canonical]=sorted(forms)
    return candidates

def score(bot,q,candidates):
    torch=bot.torch
    prefix="Tarefa: Extrair quantidade disponível e ingrediente.\nPergunta: "+q+"\nParâmetro:"
    base=bot.tok.encode(prefix,add_special_tokens=False)
    eos=bot.tok.eos_token_id
    sequences={}
    for p,forms in candidates.items():
        for form in forms:
            for space in (" ",""):
                whole=bot.tok.encode(prefix+space+form,add_special_tokens=False)
                if whole[:len(base)]!=base:continue
                suffix=tuple(whole[len(base):]+[eos])
                if len(suffix)<=1 or eos in suffix[:-1]:continue
                if suffix in sequences and sequences[suffix][0]!=p:raise ValueError("Candidatos sobrepostos")
                sequences[suffix]=(p,space+form)
    if {p for p,_ in sequences.values()}!=set(candidates):raise ValueError("Candidato sem tokenização compatível")
    if len(base)+max(map(len,sequences))-1>512:raise ValueError("Contexto excedido")
    children=defaultdict(set)
    for seq in sequences:
        for i,tok in enumerate(seq):children[seq[:i]].add(tok)
    forms=[];calls=1;peak=1
    with torch.inference_mode():
        out=bot.model(input_ids=torch.tensor([base],device=bot.device),use_cache=True)
        cache=out.past_key_values
        logits=out.logits[:,-1,:].float().log_softmax(-1)
        del out
        active=[((),0.,[])]
        while active:
            nxt=[];parents=[];tokens=[]
            for i,(path,lp,history) in enumerate(active):
                for tok in sorted(children[path]):
                    v=float(logits[i,tok]);seq=path+(tok,);total=lp+v;h=history+[v]
                    if seq in sequences:
                        p,form=sequences[seq]
                        forms.append(dict(parameter=p,form=form,ids=list(seq),logp=total,token_logp=h))
                    if seq in children:
                        nxt.append((seq,total,h));parents.append(i);tokens.append(tok)
            if not nxt:break
            cache.batch_select_indices(torch.tensor(parents,device=bot.device,dtype=torch.long))
            x=torch.tensor(tokens,device=bot.device,dtype=torch.long).unsqueeze(1)
            mask=torch.ones((len(nxt),len(base)+len(nxt[0][0])),device=bot.device,dtype=torch.long)
            out=bot.model(input_ids=x,attention_mask=mask,past_key_values=cache,use_cache=True)
            cache=out.past_key_values
            logits=out.logits[:,-1,:].float().log_softmax(-1)
            del out
            calls+=1;peak=max(peak,len(nxt));active=nxt
    if len(forms)!=len(sequences):raise ValueError("Trie incompleta")
    ranking,mass=b7.aggregate(forms)
    if mass>1.0001:raise ValueError("Massa superior a 1")
    return ranking,mass,calls,peak

def answer(q,r,ranking,k):
    for row in ranking[:k]:
        p=row["parameter"]
        # Existing source validation only; candidate must equal the
        # canonical result. Never accept another ingredient silently.
        resolved=ix.resolve_mass_volume(mvp.normalizar_pedido(q),p,r)
        if resolved!=p:continue
        value=tools.falta(r,p)
        if value=="A quantidade disponível é suficiente.":
            return "Sim. A quantidade que tens é suficiente.",p
        if value.startswith("Quantidade em falta: "):
            shortage=value.removeprefix("Quantidade em falta: ").removesuffix(".")
            return "Não. Precisas de mais "+shortage+".",p
        return value,None
    return UNCONFIRMED,None

def self_test():
    r={"ingredients":["300 g brócolos congelados Pingo Doce","200 g frango","100 ml leite"]}
    q="Ainda tenho 150 g de brócolos congelados. É preciso mais?"
    c=build(q,r)
    expected="Tenho 150 g de brócolos congelados pingo doce."
    assert expected in c and "Tenho 150 g de frango." in c
    assert not any("leite" in p for p in c)
    assert answer(q,r,[{"parameter":expected}],1)==("Não. Precisas de mais 150 g de brócolos congelados pingo doce.",expected)
    assert answer(q,r,[{"parameter":"Tenho 150 g de frango."}],1)==(UNCONFIRMED,None)
    assert not build("Tenho 150 g e 200 g de brócolos.",r)
    assert not build("Tenho -150 g de brócolos.",r)
    assert answer("Tenho 150 g de um ingrediente desconhecido.",r,[{"parameter":expected}],1)==(UNCONFIRMED,None)
    print("[OK] Testes de construção e validação de candidatos",flush=True)

def main():
    a=argparse.ArgumentParser()
    a.add_argument("--model",default="modelos/m5b_abc")
    a.add_argument("--db",default="dados/culinaria/culinaria.sqlite")
    a.add_argument("--config",default="relatorios_locais/mvp_abc_massivo_v3/config.json")
    a.add_argument("--out",default="relatorios_locais/experiencia_c_candidatos_v1")
    a.add_argument("--self-test",action="store_true")
    args=a.parse_args();self_test()
    if args.self_test:return
    cfg=json.loads(Path(args.config).read_text())
    for name,p in [("model_sha",Path(args.model)/"model.safetensors"),("tokenizer_sha",Path(args.model)/"tokenizer.json"),("db_sha",args.db),("mvp_sha",mvp.__file__),("tools_sha",tools.__file__)]:
        if sha(p)!=cfg[name]:raise SystemExit("SHA diferente do V3: "+name)
    if cfg["model_sha"]!=M5B:raise SystemExit("Checkpoint errado")
    cases=[x for x in cfg["cases"] if x["cls"]=="C" and x["kind"]=="supported"]
    assert len(cases)==504
    failures=[x for x in cases if x["id"] in FAIL_IDS]
    assert len(failures)==11
    rng=random.Random(42)
    controls=rng.sample([x for x in cases if x["id"] not in FAIL_IDS],11)
    ambiguous=rng.sample([x for x in cfg["cases"] if x["cls"]=="C" and x["kind"]=="ambiguous"],6)
    plan=[(x,"failure") for x in failures]+[(x,"control") for x in controls]+[(x,"ambiguous") for x in ambiguous]
    db=Path(args.db).resolve()
    with closing(sqlite3.connect(db.as_uri()+"?mode=ro",uri=True)) as con:
        recipes=[]
        for url in cfg["recipes"]:
            title,payload=con.execute("SELECT title,payload FROM recipes WHERE url=?",(url,)).fetchone()
            recipes.append((title,json.loads(payload)))
    root=Path(args.out);root.mkdir(parents=True,exist_ok=True)
    target=root/"resultados.jsonl"
    if target.exists():raise SystemExit("Usa outra pasta --out.")
    bot=mvp.Assistant(args.model,"cpu",True)
    results=[]
    print("[OK] 11 falhas V3 + 11 controlos + 6 ambiguidades",flush=True)
    with target.open("x",encoding="utf-8") as f:
        for i,(case,group) in enumerate(plan,1):
            q=case["q"];title,r=recipes[case["recipe"]]
            t=time.perf_counter();observed,prob=bot.classify(q);ct=time.perf_counter()-t
            t=time.perf_counter();c=build(q,r) if observed=="C" else {}
            ranking,mass,calls,peak=score(bot,q,c) if c else ([],0.,0,0)
            st=time.perf_counter()-t
            expected=case["oracle"] if group!="ambiguous" else UNCONFIRMED
            p=case["p"]
            rank=next((j for j,z in enumerate(ranking,1) if z["parameter"]==p),None)
            decisions=[]
            for k in (1,2):
                response,param=answer(q,r,ranking,k)
                correct=observed=="C" and response==expected and (group!="ambiguous" and param==p or group=="ambiguous" and param is None)
                wrong=param is not None and (group=="ambiguous" or param!=p or response!=expected)
                decisions.append(dict(k=k,response=response,parameter=param,correct=correct,wrong=wrong))
            row=dict(case,group=group,title=title,observed=observed,prob=prob,expected=expected,expected_rank=rank,measurement=available(q),ranking=ranking,candidate_mass=mass,other_sequence_mass=1-mass,forward_calls=calls,peak_batch=peak,classify_seconds=ct,scoring_seconds=st,decisions=decisions)
            results.append(row);f.write(json.dumps(row,ensure_ascii=False)+"\n");f.flush()
            print(f"[{i}/{len(plan)}] {group} | {q} | classe={observed} | candidatos={len(c)} | posição={rank} | massa={mass:.6%} | {ct+st:.3f}s",flush=True)
            for j,z in enumerate(ranking[:3],1):print(f"  {j}. {z['parameter']} | absoluta={z['mass']:.6%} | relativa={z['relative']:.6%}",flush=True)
            for d in decisions:print("  ",d,flush=True)
    report=dict(cases=len(results),config_sha=sha(args.config),groups={})
    for group in ("failure","control","ambiguous"):
        rr=[r for r in results if r["group"]==group]
        report["groups"][group]=dict(n=len(rr),top1=sum(r["expected_rank"]==1 for r in rr),top2=sum(r["expected_rank"] in (1,2) for r in rr),median_inference_seconds=median(r["classify_seconds"]+r["scoring_seconds"] for r in rr),decisions={str(k):dict(correct=sum(d["correct"] for r in rr for d in r["decisions"] if d["k"]==k),wrong=sum(d["wrong"] for r in rr for d in r["decisions"] if d["k"]==k)) for k in (1,2)})
    (root/"resumo.json").write_text(json.dumps(report,ensure_ascii=False,indent=2))
    print("===== C CANDIDATOS =====\n"+json.dumps(report,ensure_ascii=False,indent=2),flush=True)
    print("[AVISO] Piloto de massa/volume, não cobre contagens. Quantidade/unidade condicionadas à evidência, não inferidas independentemente pelo LLM. Probabilidades não calibradas. Resposta determinística, sem geração final. Não publicar os resultados de origem.",flush=True)
if __name__=="__main__":main()
