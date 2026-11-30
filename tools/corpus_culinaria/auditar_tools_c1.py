"""Diagnóstico de cobertura, sem modificar a base de dados nem gerar dados de treino."""
import json
import sqlite3
from pathlib import Path
from collections import Counter
from contextlib import closing
from tools_c1 import ingredientes, escala, falta, quantidade, ajustar_linha
import re

root=Path("dados/culinaria")
counts=Counter()
issues=[]
formats=Counter()
causas=Counter()
receitas_por_causa=Counter()
with closing(sqlite3.connect((root/"culinaria.sqlite").resolve().as_uri()+"?mode=ro",uri=True)) as db:
    for url,title,payload in db.execute("SELECT url,title,payload FROM recipes"):
        r=json.loads(payload)
        counts["recipes"]+=1
        if r.get("ingredients") and ingredientes(r).strip():
            counts["ingredients_available"]+=1
        servings=str(r.get("servings",""))
        if servings.isdigit() and int(servings)>0:
            counts["servings_positive_integer"]+=1
        result=escala(r,"Dobro da receita")
        # A successful scale contains the same number of lines as the ingredient context.
        # Explicit failure messages must never count as successful.
        failed=result.startswith(("Não ","Existem ","O número "))
        counts["scale_rejected" if failed else "scale_returned"]+=1
        if failed:
            detalhes=[]
            for e in r.get("ingredient_entries") or [{"text":t,"kind":"ingredient"} for t in r.get("ingredients",[])]:
                t=e["text"]
                k=e["kind"]
                if k in {"equipment","extraction_artifact","section"}:
                    continue
                if k in {"duplicate_heading_candidate","uncertain","missing_numeric","quantity_at_end","unspecified","recipe_reference"} or e.get("review_decision")=="unknown":
                    motivo="classificacao_"+k if e.get("review_decision")!="unknown" else "revisao_desconhecida"
                else:
                    try:
                        if ajustar_linha(t,2) is not None:
                            continue
                        if re.search(r"\(\s*\d",t):
                            motivo="quantidade_parenteses"
                        elif re.search(r"\+\s*\d",t):
                            motivo="quantidade_composta"
                        elif quantidade(t):
                            motivo="unidade_ou_formato_nao_suportado"
                        else:
                            motivo="quantidade_nao_interpretada"
                    except (ValueError,ZeroDivisionError):
                        motivo="quantidade_invalida"
                causas[motivo]+=1
                detalhes.append({"ingrediente":t,"kind":k,"motivo":motivo,"source_index":e.get("source_index")})
            for motivo in {d["motivo"] for d in detalhes}:
                receitas_por_causa[motivo]+=1
            issues.append({"url":url,"title":title,"scale_result":result,"ingredients":r.get("ingredients",[]),"rejeicoes":detalhes})
        for t in r.get("ingredients",[]):
            counts["ingredient_entries"]+=1
            q=quantidade(t)
            if q is None:
                counts["not_parsed"]+=1
                formats[t]+=1
                continue
            counts["parsed"]+=1
            # Synthetic extraction: test only the arithmetic/lookup path.
            result=falta(r,"Tenho 0 "+q[1]+".")
            counts["missing_tests"]+=1
            counts["missing_returned" if result.startswith("Quantidade em falta:") else "missing_rejected"]+=1
report=dict(counts)
report["causas_rejeicao"]=dict(causas)
report["receitas_por_causa"]=dict(receitas_por_causa)
report["unparsed_examples"]=formats.most_common(100)
report["note"]="Cobertura sintática, não validação semântica; extração SLM simulada."
(root/"relatorio_tools_c1.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
(root/"revisao_tools_c1.json").write_text(json.dumps(issues,ensure_ascii=False,indent=2),encoding="utf-8")
print(json.dumps(dict(counts),ensure_ascii=False,indent=2))
