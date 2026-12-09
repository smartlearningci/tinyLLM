"""MVP ABC integrado v2. Experimental; preserva o MVP original e benchmarks.
A: lista; B: trie top2; C: trie top1/top2 e cálculo exato.
Sem estado de escala persistente nesta versão. Confirmação B no CLI.
"""
import argparse,json,re,sqlite3,time
from pathlib import Path
from fractions import Fraction
from collections import defaultdict
from contextlib import closing
from statistics import median
import mvp_abc as old
import tools_c1 as tools
import ingredientes_normalizados as ix
import experimentar_otimizacao_b7 as b7
import experimentar_candidatos_b6 as b6
import experimentar_c_candidatos_v1 as cp
import experimentar_c_massivo_v2 as cm
from avaliar_mvp_abc_massivo import sha,M5B,parameter_eq

NO=cp.UNCONFIRMED
YES="Sim. A quantidade que tens é suficiente."
BCLARIFY="Para quantas pessoas queres preparar a receita, no total?"
UNSUPPORTED="Esta funcionalidade ainda não está disponível."
FACTORS={"kg":1000,"g":1,"mg":Fraction(1,1000),"l":1000,"dl":100,"cl":10,"ml":1}

def lack(r,p):
    m=re.fullmatch(r"Tenho ("+tools.NUM+r") (.+)\.",tools.normalizar(p))
    if not m:return NO
    try:amount=tools.numero(m[1])
    except (ValueError,ZeroDivisionError):return NO
    if amount<0:return NO
    tail=ix.key(m[2])
    u=re.fullmatch(r"("+ix.UNITS+r")\s+(?:de\s+)?(.+)",tail)
    unit,name=(u[1],u[2]) if u else (None,re.sub(r"^(?:unidades?|unid\.)\s+(?:de\s+)?","",tail))
    catalog=ix.index_recipe(r)
    matches=[e for e in catalog if name in e["aliases"]]
    if len(matches)!=1:return NO
    item=matches[0]
    if item["pending"] or not item["quantity"] or item["name"]!=name:return NO
    # Unparsed/pending source entries may describe the same ingredient.
    # Retain conservative refusal in this case, not substring matching of
    # two successfully parsed, distinct canonical names.
    entries=r.get("ingredient_entries") or [{"text":t,"kind":"ingredient"} for t in r.get("ingredients",[])]
    for i,e in enumerate(entries):
        if i==item["index"] or e.get("kind") in {"section","equipment","extraction_artifact"}:continue
        if (tools.pendente(e) or not tools.quantidade(e["text"])) and name in ix.key(e["text"]):return NO
    line=item["original"]
    if re.search(r"\+|\(\s*\d",tools.normalizar(line)):return NO
    source_unit=item["unit"]
    if unit is None:
        if source_unit is not None:return NO
        # Narrow, explicit extension to existing count vocabulary.
        if tools.ajustar_linha(line,Fraction(1)) is None and name not in {"maçã","maçãs"}:return NO
        if not re.fullmatch(r"\d+",item["quantity"]):return NO
        need=Fraction(item["quantity"]);available=amount;suffix=" "+name
    else:
        group=cp.MASS if unit in cp.MASS else cp.VOLUME
        if source_unit not in group or tools.ajustar_linha(line,Fraction(1)) is None:return NO
        need=Fraction(item["quantity"])*FACTORS[source_unit]
        available=amount*FACTORS[unit]
        suffix=(" g de " if unit in cp.MASS else " ml de ")+name
    delta=need-available
    if delta<=0:return YES
    shortage=tools.formatar(delta)+suffix
    if shortage=="1 ovos":shortage="1 ovo"
    if shortage=="1 maçãs":shortage="1 maçã"
    return "Não. Precisas de mais "+shortage+"."

def resolve_c(q,r,ranking,k=2):
    mass=cp.available(q) is not None
    for z in ranking[:k]:
        p=z["parameter"]
        valid=(ix.resolve_mass_volume(old.normalizar_pedido(q),p,r)==p if mass else cm.count_resolve(q,r,p))
        if not valid:continue
        result=lack(r,p)
        if result!=NO:return result,p
        return NO,None
    return NO,None

def self_test():
    cm.self_test()
    r={"ingredients":["4 maçãs","3 ovos","300 g cebola","200 g cebola roxa","500 g farinha"]}
    cases=[
        ("Tenho 2 maçãs.","Não. Precisas de mais 2 maçãs."),
        ("Tenho 3 maçãs.","Não. Precisas de mais 1 maçã."),
        ("Tenho 4 maçãs.",YES),("Tenho 8 maçãs.",YES),
        ("Tenho 2 ovos.","Não. Precisas de mais 1 ovo."),
        ("Tenho 100 g de cebola.","Não. Precisas de mais 200 g de cebola."),
        ("Tenho 100 g de cebola roxa.","Não. Precisas de mais 100 g de cebola roxa."),
        ("Tenho 0,3 kg de farinha.","Não. Precisas de mais 200 g de farinha."),
        ("Tenho 500 ml de farinha.",NO),
    ]
    for p,want in cases:
        got,param=resolve_c(p,r,[{"parameter":p}])
        assert got==want,(p,got,want)
        print("[OK]",p,got,flush=True)
    assert lack({"ingredients":["200 g farinha","300 g farinha"]},"Tenho 100 g de farinha.")==NO
    assert lack({"ingredients":["200 g farinha","farinha quanto baste"],"ingredient_entries":[{"text":"200 g farinha","kind":"ingredient"},{"text":"farinha quanto baste","kind":"unspecified"}]},"Tenho 100 g de farinha.")==NO
    assert resolve_c("Tenho 2 ovos de codorniz.",r,[{"parameter":"Tenho 2 ovos."}])==(NO,None)
    assert resolve_c("Tenho 100 g de cebola frita.",r,[{"parameter":"Tenho 100 g de cebola."}])==(NO,None)
    print("[OK] Correções e controlos de segurança",flush=True)

class Assistant(old.Assistant):
    def evaluate(self,q,r,confirm_b=None):
        """Return trace; confirmation callback only for interactive CLI."""
        start=time.perf_counter()
        trace=dict(q=q,observed=None,parameter=None,ranking=[],action="clarify",response=NO,error=None)
        try:
            if not q.strip():
                trace["response"]="Escreve uma pergunta.";return trace
            c,prob=self.classify(q);trace.update(observed=c,prob=prob)
            if self.debug:print(f"[1] Classe {c} | {prob:.2%}",flush=True)
            if c=="A":
                trace.update(action="list",response="Vais precisar de:\n"+tools.ingredientes(r))
            elif c=="B":
                z=b7.trie(self,q);ranking=z["ranking"]
                action,p,why=b6.choose(q,ranking,2,r,c)
                trace.update(ranking=ranking,parameter=p,action=action,reason=why,candidate_mass=z["mass"],peak_batch=z["peak_batch"])
                if self.debug:print("[2] Candidatos B:",ranking[:2],"| decisão:",action,p,flush=True)
                if action=="limit":trace["response"]=old.REFUSE
                elif action=="adjust":
                    # Known routing errors remain. Interactive confirmation
                    # protects against unintended adjustment, regardless of score.
                    if confirm_b is not None and not confirm_b(p):
                        trace.update(action="cancelled",response="Não ajustei a receita.");return trace
                    result=tools.escala(r,p)
                    trace["response"]=result if result.startswith(("Ajuste parcial","Não foi possível","Não existe","Não existem","O número")) else "As quantidades ajustadas são:\n"+result
                else:trace["response"]=BCLARIFY
            elif c=="C":
                candidates=cp.build(q,r) if cp.available(q) else cm.count_candidates(q,r)
                ranking,mass,calls,peak=cp.score(self,q,candidates) if candidates else ([],0.,0,0)
                response,p=resolve_c(q,r,ranking)
                trace.update(ranking=ranking,parameter=p,action="calculate" if p else "clarify",response=response,candidate_mass=mass,peak_batch=peak)
                if self.debug:print("[2] Candidatos C:",ranking[:2],"| parâmetro:",p,flush=True)
            else:trace.update(action="unsupported",response=UNSUPPORTED)
            return trace
        except (ValueError,RuntimeError) as e:
            trace.update(error=repr(e),action="error",response="Não foi possível interpretar o pedido com segurança.")
            return trace
        finally:
            trace["seconds"]=time.perf_counter()-start
            if self.debug:print("[TEMPO]",round(trace["seconds"],3),"s",flush=True)

def benchmark(bot,args,con):
    cfg=json.loads(Path(args.config).read_text())
    for name,p in [("model_sha",Path(args.model)/"model.safetensors"),("tokenizer_sha",Path(args.model)/"tokenizer.json"),("db_sha",args.db),("mvp_sha",old.__file__),("tools_sha",tools.__file__)]:
        if sha(p)!=cfg[name]:raise SystemExit("SHA diferente do V3: "+name)
    if cfg["model_sha"]!=M5B:raise SystemExit("Checkpoint errado")
    recipes=[json.loads(con.execute("SELECT payload FROM recipes WHERE url=?",(u,)).fetchone()[0]) for u in cfg["recipes"]]
    cases=[dict(x) for x in cfg["cases"]]+cm.fixtures()
    root=Path(args.out);root.mkdir(parents=True,exist_ok=True)
    target=root/"resultados.jsonl"
    if target.exists():raise SystemExit("Usa outra pasta --out.")
    results=[]
    print("[OK] Casos integrados:",len(cases),flush=True)
    with target.open("x",encoding="utf-8") as f:
        for i,x in enumerate(cases,1):
            r=x["fixture"] if "fixture" in x else recipes[x["recipe"]]
            c,k,p=x["cls"],x["kind"],x["p"]
            trace=bot.evaluate(x["q"],r)
            # Reference A/B uses existing deterministic tools; C original
            # and synthetic references are independent of new lack().
            if k=="negative":expected=UNSUPPORTED
            elif k=="limit":expected=old.REFUSE
            elif k in {"ambiguous","new_ambiguous"}:expected=NO
            elif c=="A":expected="Vais precisar de:\n"+tools.ingredientes(r)
            elif c=="B":
                z=tools.escala(r,p)
                expected=z if z.startswith(("Ajuste parcial","Não foi possível","Não existe","Não existem","O número")) else "As quantidades ajustadas são:\n"+z
            else:expected=x["oracle"]
            correct=not trace["error"] and trace["response"]==expected
            if k not in {"negative","limit","ambiguous","new_ambiguous"} and c in {"B","C"}:
                correct=correct and parameter_eq(trace["parameter"],p) and trace["observed"]==c
            if k=="negative":correct=correct and trace["action"]=="unsupported"
            if k=="limit":correct=correct and trace["action"]=="limit"
            if k in {"ambiguous","new_ambiguous"}:correct=correct and trace["action"]=="clarify"
            group=c if k=="supported" else k
            row=dict(id=x["id"],group=group,expected=expected,expected_parameter=p,correct=correct,**trace)
            results.append(row);f.write(json.dumps(row,ensure_ascii=False)+"\n");f.flush()
            print(f"[{i}/{len(cases)}] {group} | {x['q']} | {trace['observed']} | {trace['parameter']} | correto={correct} | {trace['seconds']:.3f}s",flush=True)
    report=dict(cases=len(results),technical_errors=sum(bool(r["error"]) for r in results),groups={})
    for g in sorted({r["group"] for r in results}):
        rr=[r for r in results if r["group"]==g]
        report["groups"][g]=dict(n=len(rr),correct=sum(r["correct"] for r in rr),median_seconds=median(r["seconds"] for r in rr),incorrect_execution=sum(not r["correct"] and r["action"] in {"adjust","calculate","list"} for r in rr))
    report["failures"]=[{k:r[k] for k in ("id","group","q","observed","parameter","action","response","expected","error")} for r in results if not r["correct"]]
    (root/"resumo.json").write_text(json.dumps(report,ensure_ascii=False,indent=2))
    print("===== MVP ABC V2 =====\n"+json.dumps(report,ensure_ascii=False,indent=2),flush=True)

def main():
    a=argparse.ArgumentParser()
    a.add_argument("--model",default="modelos/m5b_abc")
    a.add_argument("--db",default="dados/culinaria/culinaria.sqlite")
    a.add_argument("--config",default="relatorios_locais/mvp_abc_massivo_v3/config.json")
    a.add_argument("--out",default="relatorios_locais/mvp_abc_integrado_v2")
    a.add_argument("--self-test",action="store_true")
    a.add_argument("--benchmark",action="store_true")
    args=a.parse_args();self_test()
    if args.self_test:return
    bot=Assistant(args.model,"cpu",not args.benchmark)
    with closing(sqlite3.connect(Path(args.db).resolve().as_uri()+"?mode=ro",uri=True)) as con:
        if args.benchmark:benchmark(bot,args,con);return
        print("[AVISO] MVP experimental. A, B e C; classificação geral ainda por treinar. Ajustes B não persistem entre perguntas.",flush=True)
        while True:
            term=input("\nPesquisar receita (ou sair): ").strip()
            if term.casefold()=="sair":return
            rows=con.execute("SELECT title,payload FROM recipes WHERE instr(lower(title),lower(?))>0 ORDER BY title LIMIT 30",(term,)).fetchall()
            if not rows:print("Sem resultados.");continue
            for i,(title,_) in enumerate(rows,1):print(i,title)
            try:
                n=int(input("Número da receita: "))
                if not 1<=n<=len(rows):raise ValueError()
            except ValueError:print("Seleção inválida.");continue
            title,payload=rows[n-1];r=json.loads(payload)
            print("[OK]",title,"| Doses originais:",r.get("servings"),flush=True)
            while True:
                q=input("\nTu (trocar / sair): ").strip()
                if q.casefold()=="sair":return
                if q.casefold()=="trocar":break
                def confirm(p):
                    return input(f"Confirmas o ajuste ({p})? [s/N] ").strip().casefold() in {"s","sim"}
                result=bot.evaluate(q,r,confirm_b=confirm)
                print("Assistente:",result["response"],flush=True)

if __name__=="__main__":main()
