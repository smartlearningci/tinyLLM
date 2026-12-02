import json
import re
from collections import Counter
from pathlib import Path
from tools_c1 import ajustar_linha, normalizar, receita

base=Path("dados/culinaria")
rows=json.loads((base/"propostas_codex_c1.json").read_text())
counts=Counter()
out=[]
seen=set()
for row in rows:
    r=receita(row["url"],str(base/"culinaria.sqlite"))
    entries={e["source_index"]:e for e in r["ingredient_entries"]}
    for c in row["correcoes"]:
        key=(row["url"],c["source_index"])
        if key in seen: raise ValueError(f"Duplicado: {key}")
        seen.add(key)
        e=entries[c["source_index"]]
        a=c["original"]
        b=c["corrected"]
        if a not in (e.get("text"),e.get("original")):
            reason="verificar_origem"
        elif c["decision"]!="corrected":
            reason=c["decision"]
        elif re.findall(r"\d+(?:[.,/]\d+)?",normalizar(a))!=re.findall(r"\d+(?:[.,/]\d+)?",normalizar(b)):
            reason="numeros_alterados"
        elif re.search(r"ambígu|plausível|não permite|não está sustent|não é possível|não esclarece|inferência|não indica|não há evidência",c["note"],re.I):
            reason="incerteza"
        elif ajustar_linha(b,2) is None:
            reason="formato_pendente"
        else:
            reason="candidato"
        counts[reason]+=1
        out.append({"url":row["url"],**c,"triagem":reason})
(base/"triagem_c1.json").write_text(json.dumps(out,ensure_ascii=False,indent=2))
print(json.dumps(dict(counts),ensure_ascii=False,indent=2))
print("Total:",len(out))
print("Nenhuma alteração aplicada à base de dados.")
