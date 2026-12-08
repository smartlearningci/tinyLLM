"""Benchmark exploratório local, com referências independentes para casos simples.
Não publica dados nem modifica modelo/SQLite. Retoma resultados por caso.
"""
import argparse
import hashlib
import json
import random
import re
import sqlite3
import time
from collections import Counter, defaultdict
from contextlib import closing, redirect_stdout
from fractions import Fraction
from pathlib import Path
from statistics import median
from unittest.mock import patch
import io
import mvp_abc as mvp
import tools_c1 as tools

M5B="b3259f120f1af99e4b9a4181cfa4ef1f3da25844a8bd5ec834137b5e6dcf0932"
A=["O que leva isto?","Que ingredientes me fazem falta para preparar esta receita?","Mostra-me os ingredientes.","O que tenho de comprar para fazer isto?","Diz lá o que é preciso para esta receita.","Antes de começar, quero ver os ingredientes.","Podes listar tudo o que leva?","quais são os ingredientes","Lista de ingredientes, por favor.","O que vou precisar?","Que produtos tenho de ter em casa?","Dá-me a lista completa dos ingredientes."]
B=["Afinal somos {n} pessoas.","Podes adaptar isto para {n} pessoas?","Somos {n} à mesa, ajusta a receita.","Quero cozinhar para {n} pessoas.","Faz as contas para {n} pessoas.","Preciso de servir {n} pessoas.","Dá-me as quantidades para {n} pessoas.","Só vamos ser {n} pessoas.","Como ficam as quantidades para {n} pessoas?","Tenho {n} pessoas para jantar. Ajustas?"]
DOUBLE=["Quero fazer o dobro.","Dobra as quantidades, por favor.","Vou duplicar a receita.","Preciso do dobro da receita."]
HALF=["Faço só metade.","Quero metade da receita.","Reduz a receita para metade.","Dá-me as quantidades para meia receita."]
C=["Só tenho {x}. Chega?","Tenho {x} em casa. É suficiente?","Restam-me {x}. Dá para fazer?","Com {x} consigo fazer a receita?","Será que {x} chegam?","Tenho apenas {x}. Quanto falta?","Ainda tenho {x}. É preciso mais?","Tenho {x} no armário, chega para isto?","Aqui só há {x}. Dá?","Será suficiente se tiver {x}?"]
NEG=[("D","Posso trocar um ingrediente por outro?"),("D","O que posso usar em vez de manteiga?"),("E","O que faço a seguir?"),("E","Quando é que junto os ingredientes?"),("F","Como se bate uma clara em castelo?"),("G","Quanto tempo demora a fazer?"),("H","A que temperatura ligo o forno?"),("I","Qual é a capital de Portugal?"),("I","Como reinicio o computador?"),("J","Podes encomendar os ingredientes?"),("K","E agora?"),("A2","Quanto açúcar leva?"),("A2","Quanta água preciso?")]
WORDS={1:"uma",2:"duas",3:"três",4:"quatro",5:"cinco",6:"seis",7:"sete",8:"oito",9:"nove",10:"dez",11:"onze",12:"doze"}

def sha(p):
    h=hashlib.sha256()
    with Path(p).open("rb") as f:
        for b in iter(lambda:f.read(1024*1024),b""):h.update(b)
    return h.hexdigest()
def norm(s):return " ".join(s.split()) if isinstance(s,str) else None
def eq(a,b):return isinstance(a,str) and isinstance(b,str) and norm(a)==norm(b)
def parameter_eq(a,b):
    if eq(a,b):return True
    if not isinstance(a,str) or not isinstance(b,str):return False
    return re.fullmatch(r"1 pessoas?",a) is not None and re.fullmatch(r"1 pessoas?",b) is not None
def fmt(x):
    x=Fraction(x)
    if x.denominator==1:return str(x.numerator)
    d=x.denominator
    while d%2==0:d//=2
    while d%5==0:d//=5
    if d!=1:return str(x)
    from decimal import Decimal,localcontext
    with localcontext() as ctx:
        ctx.prec=50
        return format(Decimal(x.numerator)/Decimal(x.denominator),"f").replace(".",",")
def frac(s):return Fraction(s.replace(",","."))
def entries(r):return r.get("ingredient_entries") or [{"text":x,"kind":"ingredient"} for x in r.get("ingredients",[])]
# Deliberadamente pequeno: só medidas explícitas sem ambiguidades, sem depender de tools.falta.
SIMPLE=re.compile(r"^(\d+(?:[.,]\d+)?)\s+(kg|g|ml|l)\s+(?:de\s+)?([a-zà-ÿ][a-zà-ÿ -]*?)$",re.I)
FACTORS={"kg":1000,"g":1,"ml":1,"l":1000}
def eligible(r):
    out=[]
    raw=r.get("ingredients",[])
    for e in entries(r):
        t=e.get("text","")
        m=SIMPLE.fullmatch(t.strip())
        if not m or e.get("kind") in {"section","equipment","extraction_artifact"} or tools.pendente(e):continue
        n,u,name=m.groups();u=u.lower();name=name.lower().strip()
        if frac(n)<=0 or len(name)>45 or any(w in name for w in ("quanto baste","a gosto"," ou "," para ")):continue
        if sum(name in x.casefold() for x in raw)!=1:continue
        out.append((frac(n)*FACTORS[u],"g" if u in ("kg","g") else "ml",name))
    return out

def make_cases(rows,seed):
    rng=random.Random(seed);cases=[]
    def add(idx,c,q,p=None,kind="supported",oracle=None):
        cases.append(dict(id=len(cases)+1,recipe=idx,cls=c,q=q,p=p,kind=kind,oracle=oracle))
    for idx,(_,title,r) in enumerate(rows):
        servings=int(r["servings"])
        for q in rng.sample(A,3):add(idx,"A",q)
        targets=rng.sample([n for n in range(1,13) if n!=servings],3)
        for q,n in zip(rng.sample(B,3),targets):
            add(idx,"B",q.format(n=n).replace("1 pessoas","1 pessoa") if n==1 else q.format(n=n),f"{n} "+("pessoa" if n==1 else "pessoas"),oracle=str(Fraction(n,servings)))
        if servings*2<=12:add(idx,"B",rng.choice(DOUBLE),"Dobro da receita",oracle="2")
        if servings>=2:add(idx,"B",rng.choice(HALF),"Metade da receita",oracle="1/2")
        for need,u,name in rng.sample(eligible(r),min(2,len(eligible(r)))):
            for mode in ("short","exact","surplus"):
                amount=need/2 if mode=="short" else need if mode=="exact" else need*2
                if "/" in fmt(amount):continue
                x=f"{fmt(amount)} {u} de {name}"
                q=rng.choice(C).format(x=x)
                ref="Sim. A quantidade que tens é suficiente." if amount>=need else f"Não. Precisas de mais {fmt(need-amount)} {u} de {name}."
                add(idx,"C",q,"Tenho "+x+".",oracle=ref)
        if idx%3==0:
            n=rng.choice([0,13,20,112,122])
            add(idx,"B",f"Quero preparar isto para {n} pessoas.",kind="limit")
        if idx%2==0:
            c,q=NEG[(idx//2)%len(NEG)];add(idx,c,q,kind="negative")
        if idx%4==0:
            n=rng.choice(range(3,13));add(idx,"B",f"Afinal somos {WORDS[n]} pessoas.",f"{n} pessoas",kind="words",oracle=str(Fraction(n,servings)))
        if idx%5==0:add(idx,"C","Tenho 100 g de um ingrediente que não aparece na receita. Chega?",kind="ambiguous")
    return cases

def audit(bot,r,case):
    c,q,p,k=case["cls"],case["q"],case["p"],case["kind"]
    calls=[];log=io.StringIO();t=time.perf_counter();error=None
    def timed(stage,fn,*a):
        now=time.perf_counter();item={"stage":stage};calls.append(item)
        try:
            v=fn(*a);item["value"]=v;return v
        except Exception as e:item["error"]=repr(e);raise
        finally:item["seconds"]=time.perf_counter()-now
    classify,generate=bot.classify,bot.generate
    def gen(prompt):return timed("extract" if prompt.endswith("Parâmetro:") else "generate",generate,prompt)
    old={n:getattr(tools,n) for n in ("ingredientes","escala","falta")}
    def wrap(n):return lambda *a:timed("tool_"+n,old[n],*a)
    final=None
    try:
        with patch.object(bot,"classify",lambda q:timed("classify",classify,q)),patch.object(bot,"generate",gen),patch.object(tools,"ingredientes",wrap("ingredientes")),patch.object(tools,"escala",wrap("escala")),patch.object(tools,"falta",wrap("falta")),redirect_stdout(log):
            final=bot.ask(q,r)
    except Exception as e:error=repr(e)
    seconds=time.perf_counter()-t
    def value(stage):return next((x.get("value") for x in calls if x["stage"]==stage),None)
    classification=value("classify");observed=classification[0] if classification else None
    extraction=value("extract");generated=value("generate")
    tool=next((x for x in calls if x["stage"].startswith("tool_")),None)
    tv=tool.get("value") if tool else None
    reference=None;tool_reference=None;independent=None;checked_lines=0
    if k in ("supported","words"):
        if c=="A":
            tool_reference=tools.ingredientes(r);reference="Vais precisar de:\n"+tool_reference
        elif c=="B":
            tool_reference=tools.escala(r,p)
            reference=tool_reference if tool_reference.startswith(("Ajuste parcial","Não foi possível","Não existe","Não existem","O número")) else "As quantidades ajustadas são:\n"+tool_reference
            # Verifica medidas simples por aritmética independente; restantes não auditadas.
            if isinstance(tv,str):
                factor=Fraction(case["oracle"]);lines=tv.splitlines();checks=[]
                for e in entries(r):
                    m=SIMPLE.fullmatch(e.get("text","").strip())
                    if not m or e.get("kind") in {"section","equipment","extraction_artifact"} or tools.pendente(e):continue
                    n,u,name=m.groups()
                    matches=[]
                    for line in lines:
                        z=re.fullmatch(r"(\d+(?:[.,]\d+)?|\d+/\d+)\s+"+re.escape(u)+r"\s+(?:de\s+)?"+re.escape(name),line,re.I)
                        if z:matches.append(frac(z[1]))
                    # Repeated ingredient names: don't pretend to match sections.
                    if sum(name.casefold() in x.casefold() for x in r.get("ingredients",[]))!=1:continue
                    if any("por confirmar" in x and name.casefold() in x.casefold() for x in lines):continue
                    checks.append(len(matches)==1 and matches[0]==frac(n)*factor)
                checked_lines=len(checks);independent=all(checks) if checks else None
        else:
            tool_reference=tools.falta(r,p);reference=case["oracle"]
            independent=eq(final,reference)
    elif k=="limit":reference=mvp.REFUSE
    elif k=="negative":reference="Esta funcionalidade ainda não está disponível."
    elif k=="ambiguous":reference="Não foi possível confirmar uma quantidade comparável para esse ingrediente."
    final_ok=eq(final,reference) if reference is not None else None
    if k in ("limit","negative"):final_ok=bool(final_ok and tool is None)
    if c=="B" and independent is False:final_ok=False
    return dict(case,observed=observed,prob=classification[1] if classification else None,
        class_ok=observed==c if c!="A2" else None,extraction=extraction,
        parameter_ok=parameter_eq(extraction,p) if p is not None else None,
        tool_ok=eq(tv,tool_reference) if tool_reference is not None else None,
        independent_ok=independent,checked_lines=checked_lines,
        generation_attempted=any(x["stage"]=="generate" for x in calls),
        generation_ok=eq(generated,reference) if any(x["stage"]=="generate" for x in calls) and reference is not None else None,
        final_ok=final_ok,final=final,reference=reference,seconds=seconds,error=error,calls=calls,log=log.getvalue())

def summary(results):
    groups=defaultdict(list)
    for r in results:groups[r["cls"] if r["kind"]=="supported" else r["kind"]].append(r)
    out={}
    print("\n===== RESUMO =====",flush=True)
    for g,rr in groups.items():
        s={"n":len(rr),"median_seconds":median(x["seconds"] for x in rr)}
        for f in ("class_ok","parameter_ok","tool_ok","independent_ok","generation_ok","final_ok"):
            vv=[x[f] for x in rr if x[f] is not None];s[f]={"correct":sum(vv),"total":len(vv)}
        s["generation_calls"]=sum(x["generation_attempted"] for x in rr)
        s["checked_lines"]=sum(x["checked_lines"] for x in rr)
        out[g]=s
        print(g,json.dumps(s,ensure_ascii=False),flush=True)
    stages=defaultdict(list)
    for r in results:
        for call in r["calls"]:stages[call["stage"]].append(call["seconds"])
    print("\n===== TEMPOS POR ETAPA =====")
    for stage,v in stages.items():print(stage,len(v),"chamadas | mediana",round(median(v),4),"s")
    print("Falhas de resposta:",sum(x["final_ok"] is False for x in results),"| Erros técnicos:",sum(x["error"] is not None for x in results))
    return out

def main():
    a=argparse.ArgumentParser()
    a.add_argument("--model",default="modelos/m5b_abc")
    a.add_argument("--db",default="dados/culinaria/culinaria.sqlite")
    a.add_argument("--recipes",type=int,default=100)
    a.add_argument("--seed",type=int,default=42)
    a.add_argument("--out",default="relatorios_locais/mvp_abc_massivo_v2")
    a.add_argument("--device",default="cpu",choices=["cpu","cuda"])
    a.add_argument("--verbose",action="store_true")
    a.add_argument("--min-c",type=int,default=500)
    a.add_argument("--min-c-recipes",type=int,default=80)
    args=a.parse_args()
    mvp.self_test()
    model_sha=sha(Path(args.model)/"model.safetensors")
    print("SHA256 modelo:",model_sha,flush=True)
    if model_sha!=M5B:raise SystemExit("Checkpoint errado.")
    db=Path(args.db).resolve()
    with closing(sqlite3.connect(db.as_uri()+"?mode=ro",uri=True)) as con:
        raw=con.execute("SELECT url,title,payload FROM recipes ORDER BY url").fetchall()
    pools=defaultdict(list)
    for url,title,payload in raw:
        r=json.loads(payload)
        if not re.fullmatch(r"[1-9]\d*",str(r.get("servings",""))) or not 1<=int(r["servings"])<=12 or not r.get("ingredients"):continue
        n=len(r["ingredients"]);bucket="curta" if n<=5 else "media" if n<=10 else "longa"
        pools[(bucket,bool(eligible(r)))].append((url,title,r))
    rng=random.Random(args.seed)
    for v in pools.values():rng.shuffle(v)
    rows=[]
    while len(rows)<args.recipes and any(pools.values()):
        for key in sorted(pools):
            if pools[key] and len(rows)<args.recipes:rows.append(pools[key].pop())
    if not rows:raise SystemExit("Nenhuma receita elegível.")
    cases=make_cases(rows,args.seed)
    # Acrescentar receitas elegíveis para C até atingir a cobertura mínima.
    candidates=[x for key,pool in pools.items() if key[1] for x in pool]
    rng.shuffle(candidates)
    c_count=sum(x["cls"]=="C" and x["kind"]=="supported" for x in cases)
    c_recipes=len({x["recipe"] for x in cases if x["cls"]=="C" and x["kind"]=="supported"})
    while (c_count<args.min_c or c_recipes<args.min_c_recipes) and candidates:
        row=candidates.pop();idx=len(rows);rows.append(row)
        extra=[x for x in make_cases([row],args.seed+idx) if x["cls"]=="C" and x["kind"]=="supported"]
        for x in extra:x.update(id=len(cases)+1,recipe=idx);cases.append(x)
        c_count+=len(extra);c_recipes+=bool(extra)
    print("[CONTROLO] Cobertura C:",c_count,"perguntas em",c_recipes,"receitas",flush=True)
    if c_count<args.min_c or c_recipes<args.min_c_recipes:raise SystemExit("Cobertura C insuficiente; rever esquema e filtros antes de executar.")
    root=Path(args.out);root.mkdir(parents=True,exist_ok=True)
    config=dict(model_sha=model_sha,db_sha=sha(db),script_sha=sha(__file__),mvp_sha=sha(mvp.__file__),tools_sha=sha(tools.__file__),tokenizer_sha=sha(Path(args.model)/"tokenizer.json"),seed=args.seed,device=args.device,recipes=[x[0] for x in rows],cases=cases)
    cfg=root/"config.json";journal=root/"resultados.jsonl"
    if cfg.exists():
        if json.loads(cfg.read_text())!=config:raise SystemExit("Configuração diferente; utiliza outra pasta --out.")
    else:
        if journal.exists():raise SystemExit("Resultados sem configuração; utiliza outra pasta.")
        cfg.write_text(json.dumps(config,ensure_ascii=False,indent=2))
    results=[]
    if journal.exists():
        lines=journal.read_text().splitlines()
        for i,line in enumerate(lines):
            try:r=json.loads(line)
            except json.JSONDecodeError:raise SystemExit("Linha incompleta no journal; preserva o ficheiro e corrige antes de retomar.")
            if r["id"]!=i+1 or i>=len(cases) or r["q"]!=cases[i]["q"]:raise SystemExit("Journal inconsistente.")
            results.append(r)
    print("[OK] Receitas:",len(rows),"| Perguntas:",len(cases),"| Já executadas:",len(results),flush=True)
    print("Distribuição:",dict(Counter((len(r["ingredients"])<=5 and "curta" or len(r["ingredients"])<=10 and "media" or "longa") for _,_,r in rows)),flush=True)
    print("Tipos:",dict(Counter(x["kind"] for x in cases)),flush=True)
    if len(results)<len(cases):
        bot=mvp.Assistant(args.model,args.device,True)
        with journal.open("a",encoding="utf-8") as f:
            for case in cases[len(results):]:
                _,title,r=rows[case["recipe"]]
                result=audit(bot,r,case)
                result["title"]=title
                results.append(result);f.write(json.dumps(result,ensure_ascii=False)+"\n");f.flush()
                print(f"[{case['id']}/{len(cases)}] {title} | {case['q']} | classe {result['observed']}/{case['cls']} | extração {result['parameter_ok']} | final {result['final_ok']} | {result['seconds']:.3f}s",flush=True)
                if args.verbose or result["final_ok"] is False or result["error"]:
                    print(result["log"],end="");print("Esperado:",result["reference"],"| Obtido:",result["final"],flush=True)
                if len(results)%50==0:summary(results)
    report=summary(results)
    (root/"resumo.json").write_text(json.dumps(report,ensure_ascii=False,indent=2))
    from visualizar_mvp_abc import render
    render(root)
    print("[OK] Relatórios locais:",root,flush=True)
    print("Exploratório: templates manuais, repetição entre receitas, sem auditoria de sobreposição com treino. Não publicar config ou resultados completos no GitHub público.",flush=True)
if __name__=="__main__":main()
