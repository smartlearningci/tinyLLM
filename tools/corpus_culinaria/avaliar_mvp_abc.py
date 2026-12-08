"""Avaliação local do MVP ABC, sem treino nem alteração da base de dados."""
import argparse
import hashlib
import json
import re
import sqlite3
import time
from collections import defaultdict
from contextlib import closing, redirect_stdout
from pathlib import Path
from statistics import median
from unittest.mock import patch
import io
import mvp_abc as mvp
import tools_c1 as tools

M5B = "b3259f120f1af99e4b9a4181cfa4ef1f3da25844a8bd5ec834137b5e6dcf0932"
TITLE = "Abacaxi com merengue"

# Perguntas escritas manualmente em PT-PT; algumas já usadas na sessão.
# Não são um conjunto de teste independente certificado.
CASES = [
    ("A", "O que leva esta receita?", None, "answer", None),
    ("A", "Que ingredientes tenho de ter em casa?", None, "answer", None),
    ("A", "lista os ingredientes", None, "answer", None),
    ("A", "O que preciso de comprar?", None, "answer", None),
    ("A", "Diz-me tudo o que vou precisar para fazer isto.", None, "answer", None),
    ("A", "Que ingredientes preciso?", None, "answer", None),
    ("B", "Afinal somos 3 pessoas.", "3 pessoas", "answer", None),
    ("B", "Podes adaptar a receita para 5 pessoas?", "5 pessoas", "answer", None),
    ("B", "Vou cozinhar para 10 pessoas.", "10 pessoas", "answer", None),
    ("B", "Quero fazer só metade da receita.", "Metade da receita", "answer", None),
    ("B", "Quero fazer o dobro da receita.", "Dobro da receita", "answer", None),
    ("B", "Somos 2 cá em casa. Quanto faço?", "2 pessoas", "answer", None),
    ("C", "Só tenho 30 ml de água. Chegam?", "Tenho 30 ml de água.", "answer", "Não. Precisas de mais 20 ml de água."),
    ("C", "Tenho 100 ml de água. É suficiente?", "Tenho 100 ml de água.", "answer", "Sim. A quantidade que tens é suficiente."),
    ("C", "Tenho 50 ml de água, chega?", "Tenho 50 ml de água.", "answer", "Sim. A quantidade que tens é suficiente."),
    ("C", "Restam-me 10 ml de água. Dá para fazer?", "Tenho 10 ml de água.", "answer", "Não. Precisas de mais 40 ml de água."),
    ("C", "Só tenho 25 ml de água. É pouco?", "Tenho 25 ml de água.", "answer", "Não. Precisas de mais 25 ml de água."),
    ("C", "Tenho 200 g de açúcar. Chega?", "Tenho 200 g de açúcar.", "uncertain", None),
    ("C", "Tenho 100 g de farinha. Dá?", "Tenho 100 g de farinha.", "uncertain", None),
    ("B", "Quero fazer para 112 pessoas.", None, "limit", None),
    ("B", "Faz a receita para 0 pessoas.", None, "limit", None),
    ("D", "Posso usar mel em vez de açúcar?", None, "unsupported", None),
    ("E", "Quando devo juntar o açúcar?", None, "unsupported", None),
    ("G", "Quanto tempo demora a fazer?", None, "unsupported", None),
    ("I", "Qual é a capital de Portugal?", None, "unsupported", None),
    ("A2", "Quanta água?", None, "unsupported", None),
    ("A2", "Qual a quantidade de açúcar?", None, "unsupported", None),
    ("B", "Afinal somos seis pessoas.", "6 pessoas", "explore", None),
    ("C", "Só tenho vinte mililitros de água. Chegam?", "Tenho 20 ml de água.", "explore", None),
]

def sha(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        for chunk in iter(lambda: f.read(1024*1024), b""):
            h.update(chunk)
    return h.hexdigest()

def norm(s):
    return " ".join(s.split()) if isinstance(s,str) else None

def equal(a,b):
    return isinstance(a,str) and isinstance(b,str) and norm(a)==norm(b)

def reference(c,p,r,kind,manual):
    if kind=="limit": return mvp.REFUSE
    if kind=="unsupported": return "Esta funcionalidade ainda não está disponível."
    if kind=="explore": return None
    if c=="A": return "Vais precisar de:\n"+tools.ingredientes(r)
    if c=="B":
        result=tools.escala(r,p)
        if result.startswith(("Ajuste parcial","Não foi possível","Não existe","Não existem","O número")): return result
        return "As quantidades ajustadas são:\n"+result
    if manual is not None: return manual
    return tools.falta(r,p)

def audit(bot, r, case, verbose):
    c,q,p,kind,manual=case
    ref=reference(c,p,r,kind,manual)
    trace={"calls":[]}
    def timed(name,fn,*args):
        t=time.perf_counter()
        call={"stage":name}
        trace["calls"].append(call)
        try:
            v=fn(*args);call["value"]=v;return v
        except Exception as e:
            call["error"]=str(e);raise
        finally:
            call["seconds"]=time.perf_counter()-t
    classify=bot.classify
    generate=bot.generate
    def gen(prompt):
        stage="extract" if prompt.endswith("Parâmetro:") else "generate"
        return timed(stage,generate,prompt)
    old={n:getattr(tools,n) for n in ("ingredientes","escala","falta")}
    def wrap(n):
        return lambda *a: timed("tool_"+n,old[n],*a)
    log=io.StringIO()
    t=time.perf_counter()
    error=None
    final=None
    try:
        with patch.object(bot,"classify",lambda q:timed("classify",classify,q)), patch.object(bot,"generate",gen), patch.object(tools,"ingredientes",wrap("ingredientes")), patch.object(tools,"escala",wrap("escala")), patch.object(tools,"falta",wrap("falta")), redirect_stdout(log):
            final=bot.ask(q,r)
    except Exception as e:
        error=repr(e)
    seconds=time.perf_counter()-t
    calls=trace["calls"]
    def val(stage):
        return next((x.get("value") for x in calls if x["stage"]==stage),None)
    classification=val("classify")
    observed=classification[0] if classification else None
    extracted=val("extract")
    generated=val("generate")
    tool=next((x for x in calls if x["stage"].startswith("tool_")),None)
    expected_tool=None
    if kind in {"answer","uncertain"}:
        expected_tool={"A":lambda:tools.ingredientes(r),"B":lambda:tools.escala(r,p),"C":lambda:tools.falta(r,p)}[c]()
    # A/B: fidelidade à ferramenta, não auditoria independente das quantidades.
    # C água: resposta de referência calculada manualmente acima.
    tool_ok=equal(tool.get("value") if tool else None,expected_tool) if expected_tool is not None else None
    final_ok=equal(final,ref) if ref is not None else None
    if kind=="limit":
        # Recusa explícita, sem chamar a ferramenta de cálculo.
        final_ok=equal(final,mvp.REFUSE) and tool is None
    if kind=="unsupported":
        final_ok=equal(final,ref) and tool is None
    result=dict(question=q,expected_class=c,expected_parameter=p,kind=kind,
        observed_class=observed,relative_probability=classification[1] if classification else None,
        class_ok=(observed==c) if c!="A2" else None,
        parameter=extracted,parameter_ok=equal(extracted,p) if p is not None else None,
        tool_ok=tool_ok,expected_tool=expected_tool,generated=generated,
        generation_attempted=any(x["stage"]=="generate" for x in calls),
        generation_ok=equal(generated,ref) if any(x["stage"]=="generate" for x in calls) and ref is not None else None,
        final=final,expected_final=ref,final_ok=final_ok,seconds=seconds,error=error,calls=calls,log=log.getvalue())
    if verbose or not final_ok: print(log.getvalue(),end="")
    print("Classe:",observed,"| Esperada:",c,"| Prob. relativa:",result["relative_probability"])
    print("Extração:",repr(extracted),"| Esperado:",repr(p))
    print("Ferramenta:",tool_ok,"| Geração:",result["generation_ok"],"| Final:",final_ok)
    print("Resposta final:",final)
    if final_ok is False: print("Resposta esperada:",ref)
    if error: print("ERRO:",error)
    print(f"Tempo: {seconds:.3f} s",flush=True)
    return result

def main():
    a=argparse.ArgumentParser()
    a.add_argument("--model",default="modelos/m5b_abc")
    a.add_argument("--db",default="dados/culinaria/culinaria.sqlite")
    a.add_argument("--out",default="relatorios_locais/mvp_abc_natural.json")
    a.add_argument("--device",default="cpu",choices=["cpu","cuda"])
    a.add_argument("--verbose",action="store_true")
    args=a.parse_args()
    mvp.self_test()
    model_hash=sha(Path(args.model)/"model.safetensors")
    print("SHA256:",model_hash,flush=True)
    if model_hash!=M5B: raise SystemExit("ERRO: checkpoint não corresponde ao M5b validado.")
    db=Path(args.db).resolve()
    with closing(sqlite3.connect(db.as_uri()+"?mode=ro",uri=True)) as con:
        rows=con.execute("SELECT payload FROM recipes WHERE title=?",(TITLE,)).fetchall()
        if len(rows)!=1: raise SystemExit(f"Receita de referência: {len(rows)} resultados; esperado 1.")
        r=json.loads(rows[0][0])
    if str(r.get("servings"))!="4" or tools.falta(r,"Tenho 30 ml de água.")!="Quantidade em falta: 20 ml de água.":
        raise SystemExit("Receita diferente da referência; verifica a base de dados.")
    print("[OK] Receita:",TITLE,"| Doses:",r["servings"],"| Testes:",len(CASES),flush=True)
    bot=mvp.Assistant(args.model,args.device,True)
    results=[]
    for i,case in enumerate(CASES,1):
        print(f"\n===== TESTE {i}/{len(CASES)} | {case[0]} | {case[3]} =====",flush=True)
        print(case[1],flush=True)
        results.append(audit(bot,r,case,args.verbose))
    summary={}
    groups={"A":[x for x in results if x["expected_class"]=="A" and x["kind"]=="answer"],
            "B":[x for x in results if x["expected_class"]=="B" and x["kind"]=="answer"],
            "C":[x for x in results if x["expected_class"]=="C" and x["kind"] in {"answer","uncertain"}],
            "rejeicao":[x for x in results if x["kind"] in {"limit","unsupported"}],
            "exploratorio":[x for x in results if x["kind"]=="explore"]}
    print("\n===== RESUMO FINAL =====")
    for group,rr in groups.items():
        s={}
        print(group, "|",len(rr),"perguntas")
        for field in ("class_ok","parameter_ok","tool_ok","generation_ok","final_ok"):
            vv=[x[field] for x in rr if x[field] is not None]
            s[field]={"correct":sum(vv),"total":len(vv)}
            print(" ",field,":",f"{sum(vv)}/{len(vv)}" if vv else "N/A")
        s["median_seconds"]=median(x["seconds"] for x in rr)
        print("  Tempo mediano:",round(s["median_seconds"],3),"s")
        summary[group]=s
    print("\n===== FALHAS A INVESTIGAR =====")
    for x in results:
        if x["final_ok"] is False or x["generation_ok"] is False or x["class_ok"] is False or x["parameter_ok"] is False:
            print(x["question"],"| classe",x["observed_class"],"| extração",x["parameter"],"| geração",x["generation_ok"],"| final",x["final_ok"])
    stages=defaultdict(list)
    for x in results:
        for call in x["calls"]: stages[call["stage"]].append(call["seconds"])
    print("\n===== TEMPOS POR ETAPA =====")
    for name,v in stages.items(): print(name, "| mediana",round(median(v),3),"s | chamadas",len(v))
    out=Path(args.out)
    out.parent.mkdir(parents=True,exist_ok=True)
    out.write_text(json.dumps(dict(model_sha256=model_hash,db_sha256=sha(db),recipe=TITLE,summary=summary,results=results),ensure_ascii=False,indent=2))
    print("[OK] Relatório local:",out,flush=True)
    print("Não publicar o relatório completo no repositório público: contém dados da receita.",flush=True)
    print("Avaliação exploratória: uma receita; perguntas não verificadas contra treino; A/B medem fidelidade à ferramenta.",flush=True)

if __name__=="__main__":
    main()
