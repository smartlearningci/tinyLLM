"""Validação C massiva: 534 casos congelados V3 + fixtures originais.
Reutiliza a trie do piloto. Sem alterações ao MVP, modelo ou SQLite.
"""
import argparse,json,re,sqlite3,time
from pathlib import Path
from statistics import median
from collections import defaultdict
from contextlib import closing
import mvp_abc as mvp
import tools_c1 as tools
import ingredientes_normalizados as ix
import experimentar_c_candidatos_v1 as pilot
from avaliar_mvp_abc_massivo import sha,M5B

def count_measurement(q):
    text=ix.key(tools.normalizar(mvp.normalizar_pedido(q)))
    numbers=re.findall(tools.NUM,text)
    if len(numbers)!=1 or not re.fullmatch(r"\d+",numbers[0]):return None
    if re.search(r"[-−+]\s*\d",text) or pilot.available(q):return None
    return numbers[0],text

def count_candidates(q,r):
    measurement=count_measurement(q)
    if not measurement:return {}
    n,_=measurement
    catalog=ix.index_recipe(r)
    ownership=defaultdict(set)
    for item in catalog:
        for alias in item["aliases"]:ownership[alias].add(item["index"])
    result={}
    for item in catalog:
        if item["pending"] or not item["quantity"] or item["unit"] is not None:continue
        # Only plain count names or explicit units; reject spoon/cup/package
        # measures, which are not ordinary ingredient counts.
        if not re.fullmatch(r"\d+",item["quantity"]):continue
        if re.match(r"(?:colher|colheres|chávena|chávenas|copo|copos|embalagem|embalagens|lata|latas|pitada|pitadas|ramo|ramos|dente|dentes|fatia|fatias|folha|folhas)\b",item["name"]):continue
        name=item["name"]
        if len(ownership[name])!=1:continue
        p=f"Tenho {n} {name}."
        forms=set()
        for alias in item["aliases"]:
            if alias and len(ownership[alias])==1:
                forms.update((f"Tenho {n} {alias}.",f"Tenho {n} {alias}",f"Tenho {n} unidades de {alias}."))
        if forms:result[p]=sorted(forms)
    return result

def count_resolve(q,r,p):
    measurement=count_measurement(q)
    if not measurement:return False
    n,text=measurement
    # Reuse the same conservative boundary convention as the existing
    # mass/volume resolver; not a new intention classifier.
    prefix=r"(?<![\w.,/])"+re.escape(n)+r"\s+(?:unidades?\s+(?:de\s+)?)?"
    end=r"(?=\s*(?:[.?!,;]|$)|\s+(?:em casa|no armário|na despensa|no frigorífico|chega|chegam|é suficiente|dá para|consigo fazer|para esta receita|para isto)\b)"
    catalog=ix.index_recipe(r)
    matches=[item for item in catalog if any(re.search(prefix+re.escape(alias)+end,text) for alias in item["aliases"] if alias)]
    if len(matches)!=1:return False
    item=matches[0]
    return not item["pending"] and item["unit"] is None and p==f"Tenho {n} {item['name']}." and p in count_candidates(q,r)

def count_answer(q,r,ranking,k):
    for row in ranking[:k]:
        p=row["parameter"]
        if not count_resolve(q,r,p):continue
        value=tools.falta(r,p)
        if value=="A quantidade disponível é suficiente.":return "Sim. A quantidade que tens é suficiente.",p
        if value.startswith("Quantidade em falta: "):
            shortage=value.removeprefix("Quantidade em falta: ").removesuffix(".")
            if shortage=="1 ovos":shortage="1 ovo"
            return "Não. Precisas de mais "+shortage+".",p
        return value,None
    return pilot.UNCONFIRMED,None

YES="Sim. A quantidade que tens é suficiente."
NO=pilot.UNCONFIRMED
def fixtures():
    # Synthetic fixtures and hand-written references; no source recipe text.
    r={"ingredients":["3 ovos","4 maçãs","500 g farinha","200 g açúcar","500 ml leite","100 ml azeite"]}
    rr={"ingredients":["200 g farinha","300 g farinha"]}
    r2={"ingredients":["300 g cebola","200 g cebola roxa"]}
    cases=[]
    def add(group,q,p,oracle,recipe=r):
        cases.append(dict(id="new-"+str(len(cases)+1),cls="C",kind=group,q=q,p=p,oracle=oracle,fixture=recipe))
    add("count","Só tenho 2 ovos. Chegam?","Tenho 2 ovos.","Não. Precisas de mais 1 ovo.")
    add("count","Tenho 3 ovos em casa. É suficiente?","Tenho 3 ovos.",YES)
    add("count","Tenho 6 ovos. Chegam?","Tenho 6 ovos.",YES)
    add("count","Só tenho dois ovos. Chegam?","Tenho 2 ovos.","Não. Precisas de mais 1 ovo.")
    add("count","Tenho 2 maçãs. Chega?","Tenho 2 maçãs.","Não. Precisas de mais 2 maçãs.")
    add("count","Tenho 4 maçãs. É suficiente?","Tenho 4 maçãs.",YES)
    add("count","Tenho 8 maçãs. Chegam?","Tenho 8 maçãs.",YES)
    add("count","Ainda tenho 0 ovos. É preciso mais?","Tenho 0 ovos.","Não. Precisas de mais 3 ovos.")
    add("conversion","Tenho 0,3 kg de farinha. Chega?","Tenho 0,3 kg de farinha.","Não. Precisas de mais 200 g de farinha.")
    add("conversion","Tenho 0,5 kg de farinha. Chega?","Tenho 0,5 kg de farinha.",YES)
    add("conversion","Tenho 1 kg de farinha. Chega?","Tenho 1 kg de farinha.",YES)
    add("conversion","Tenho 0,1 kg de açúcar. Chega?","Tenho 0,1 kg de açúcar.","Não. Precisas de mais 100 g de açúcar.")
    add("conversion","Tenho 0,25 l de leite. Chega?","Tenho 0,25 l de leite.","Não. Precisas de mais 250 ml de leite.")
    add("conversion","Tenho 5 dl de leite. É suficiente?","Tenho 5 dl de leite.",YES)
    add("conversion","Tenho 10 cl de azeite. Chega?","Tenho 10 cl de azeite.",YES)
    add("conversion","Tenho 750 g de farinha. Chega?","Tenho 750 g de farinha.",YES)
    add("new_ambiguous","Tenho 500 ml de farinha. Chega?",None,NO)
    add("new_ambiguous","Tenho 500 g de leite. Chega?",None,NO)
    add("new_ambiguous","Tenho 2 ovos e 3 maçãs. Chegam?",None,NO)
    add("new_ambiguous","Tenho 2 peras. Chegam?",None,NO)
    add("new_ambiguous","Tenho 100 g de chocolate. Chega?",None,NO)
    add("new_ambiguous","Tenho 100 g de farinha. Chega?",None,NO,rr)
    add("new_ambiguous","Tenho 100 g de cebola frita. Chega?",None,NO,r2)
    add("new_ambiguous","Tenho 2 ovos de codorniz. Chegam?",None,NO)
    # Same tool may legitimately refuse overlapping names even when the
    # requested alias is explicit; record separately instead of changing it.
    add("similar","Tenho 100 g de cebola roxa. Chega?","Tenho 100 g de cebola roxa.","Não. Precisas de mais 100 g de cebola roxa.",r2)
    add("similar","Tenho 100 g de cebola. Chega?","Tenho 100 g de cebola.","Não. Precisas de mais 200 g de cebola.",r2)
    return cases

def self_test():
    pilot.self_test()
    r={"ingredients":["3 ovos","4 maçãs","500 g farinha"]}
    p="Tenho 2 ovos."
    assert p in count_candidates("Tenho 2 ovos. Chegam?",r)
    assert count_answer("Tenho 2 ovos. Chegam?",r,[{"parameter":p}],1)==("Não. Precisas de mais 1 ovo.",p)
    assert not count_resolve("Tenho 2 ovos de codorniz. Chegam?",r,p)
    assert not count_candidates("Tenho 2 ovos e 3 maçãs.",r)
    assert count_answer("Tenho 2 peras. Chegam?",r,[{"parameter":p}],1)==(NO,None)
    assert pilot.answer("Tenho 0,3 kg de farinha. Chega?",r,[{"parameter":"Tenho 0,3 kg de farinha."}],1)==("Não. Precisas de mais 200 g de farinha.","Tenho 0,3 kg de farinha.")
    print("[OK] Controlos de contagem, ambiguidade e conversão",flush=True)

def main():
    a=argparse.ArgumentParser()
    a.add_argument("--model",default="modelos/m5b_abc")
    a.add_argument("--db",default="dados/culinaria/culinaria.sqlite")
    a.add_argument("--config",default="relatorios_locais/mvp_abc_massivo_v3/config.json")
    a.add_argument("--out",default="relatorios_locais/experiencia_c_massiva_v2")
    a.add_argument("--self-test",action="store_true")
    args=a.parse_args();self_test()
    if args.self_test:return
    cfg=json.loads(Path(args.config).read_text())
    for name,p in [("model_sha",Path(args.model)/"model.safetensors"),("tokenizer_sha",Path(args.model)/"tokenizer.json"),("db_sha",args.db),("mvp_sha",mvp.__file__),("tools_sha",tools.__file__)]:
        if sha(p)!=cfg[name]:raise SystemExit("SHA diferente do V3: "+name)
    if cfg["model_sha"]!=M5B:raise SystemExit("Checkpoint errado")
    cases=[dict(x) for x in cfg["cases"] if x["cls"]=="C" and x["kind"] in {"supported","ambiguous"}]
    assert sum(x["kind"]=="supported" for x in cases)==504
    assert sum(x["kind"]=="ambiguous" for x in cases)==30
    cases+=fixtures()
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
    print("[OK] Casos:",len(cases),"| V3: 534 | novos:",len(cases)-534,flush=True)
    with target.open("x",encoding="utf-8") as f:
        for i,case in enumerate(cases,1):
            q=case["q"];kind=case["kind"]
            title,r=("Fixture original",case["fixture"]) if "fixture" in case else recipes[case["recipe"]]
            expected=NO if kind=="ambiguous" else case["oracle"]
            p=case["p"];t=time.perf_counter();observed,prob=bot.classify(q);ct=time.perf_counter()-t
            t=time.perf_counter();mode="mass_volume" if pilot.available(q) else "count"
            c=(pilot.build(q,r) if mode=="mass_volume" else count_candidates(q,r)) if observed=="C" else {}
            error=None
            try:ranking,mass,calls,peak=pilot.score(bot,q,c) if c else ([],0.,0,0)
            except (ValueError,RuntimeError) as e:
                error=repr(e);ranking,mass,calls,peak=[],0.,0,0
            st=time.perf_counter()-t
            rank=next((j for j,z in enumerate(ranking,1) if z["parameter"]==p),None)
            decisions=[]
            for k in (1,2):
                start=time.perf_counter()
                response,param=(pilot.answer if mode=="mass_volume" else count_answer)(q,r,ranking,k)
                vt=time.perf_counter()-start
                extraction_ok=param==p
                # A refusal with a different wording is still a safe refusal;
                # track strict output fidelity independently.
                refusal=param is None
                correct=observed=="C" and not error and ((p is None and refusal) or (p is not None and extraction_ok and response==expected))
                wrong=param is not None and (p is None or param!=p or response!=expected)
                decisions.append(dict(k=k,response=response,parameter=param,correct=correct,wrong=wrong,strict_response=response==expected,refusal=refusal,validation_seconds=vt))
            row=dict(id=case["id"],q=q,kind=kind,title=title,observed=observed,prob=prob,expected=expected,expected_parameter=p,mode=mode,expected_rank=rank,candidate_count=len(c),candidate_mass=mass,ranking=ranking,forward_calls=calls,peak_batch=peak,classify_seconds=ct,scoring_seconds=st,error=error,decisions=decisions)
            results.append(row);f.write(json.dumps(row,ensure_ascii=False)+"\n");f.flush()
            print(f"[{i}/{len(cases)}] {kind} | {q} | classe={observed} | candidatos={len(c)} | posição={rank} | top1={decisions[0]['correct']} | top2={decisions[1]['correct']} | {ct+st:.3f}s",flush=True)
            if error or not decisions[0]["correct"]:print("  [DIAGNÓSTICO]",error,expected,decisions,flush=True)
    report=dict(cases=len(results),config_sha=sha(args.config),groups={},technical_errors=sum(bool(r["error"]) for r in results))
    for group in sorted({r["kind"] for r in results}):
        rr=[r for r in results if r["kind"]==group]
        report["groups"][group]=dict(n=len(rr),class_correct=sum(r["observed"]=="C" for r in rr),top1=sum(r["expected_rank"]==1 for r in rr),top2=sum(r["expected_rank"] in (1,2) for r in rr),median_inference_seconds=median(r["classify_seconds"]+r["scoring_seconds"] for r in rr),peak_batch=max(r["peak_batch"] for r in rr),decisions={str(k):dict(correct=sum(d["correct"] for r in rr for d in r["decisions"] if d["k"]==k),wrong=sum(d["wrong"] for r in rr for d in r["decisions"] if d["k"]==k),strict_response=sum(d["strict_response"] for r in rr for d in r["decisions"] if d["k"]==k),refusals=sum(d["refusal"] for r in rr for d in r["decisions"] if d["k"]==k)) for k in (1,2)})
    report["failures_top1"]=[dict(q=r["q"],kind=r["kind"],expected=r["expected"],observed=r["observed"],rank=r["expected_rank"],decision=r["decisions"][0],error=r["error"]) for r in results if not r["decisions"][0]["correct"]]
    (root/"resumo.json").write_text(json.dumps(report,ensure_ascii=False,indent=2))
    print("===== C MASSIVA =====\n"+json.dumps(report,ensure_ascii=False,indent=2),flush=True)
    print("[AVISO] Testes V3 reutilizados; fixtures novas pequenas. Contagens simples, não medidas culinárias. Recusa segura não equivale a resposta textual exata. Sem calibração de confiança nem avaliação global de classificação.",flush=True)
if __name__=="__main__":main()
