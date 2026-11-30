import json,re
from pathlib import Path
from collections import Counter
folder=Path("dados/culinaria/tecnicas_v1")
counts=Counter()
issues=[]
missing={"orégãos 1","amêndoas 50","mirtilos 250","amoras 250","salsa ou coentros 1/2","unid. farinha para salpicar a massa","c. de sobremesa sal","500 g arroz para","75 g farinha de","100 unid. natas para culinária","140 unid. farinha com fermento","1 g leite","100 unid. tomate seco"}
equipment={"1 garfo","2 taças","palito no bolo","papel"}
with (folder/"tecnicas_validadas.jsonl").open("w",encoding="utf-8") as out:
    for line in (folder/"tecnicas_classificadas.jsonl").read_text(encoding="utf-8").splitlines():
        r=json.loads(line)
        counts["techniques"]+=1
        flags=[]
        seen=set()
        section=""
        for i,m in enumerate(r["materials"]):
            k=m["text"].casefold().strip().rstrip(":")
            old=m["kind"]
            m["classification_v1"]=old
            if k in equipment:
                m["kind"]="equipment"
            elif k=="para 8 pessoas":
                m["kind"]="heading"
            elif k=="cápsulas de café" and "descalcificar" in r["url"]:
                m["kind"]="nonfood_material"
            elif old in {"ingredient_candidate","unclassified"}:
                m["kind"]="ingredient"
            if m["kind"]=="heading":
                section=k
            m["section"]=section
            if m["kind"]=="ingredient":
                m["quantity_status"]="flexible" if re.search(r"q\\.?b\\.?|a gosto",k) else "as_source"
                if k in missing:
                    m["quantity_status"]="review"
                    flags.append(dict(index=i,reason="quantity_or_text_uncertain",text=m["text"]))
                if (section,k) in seen:
                    flags.append(dict(index=i,reason="possible_duplicate",text=m["text"]))
                seen.add((section,k))
            if m["kind"] in {"empty","nonfood_material"}:
                flags.append(dict(index=i,reason=m["kind"],text=m["text"]))
            counts[m["kind"]]+=1
        r["quality_flags"]=flags
        r["status"]="review" if flags else "classified"
        r["safety_review_required"]=True
        counts[r["status"]]+=1
        for f in flags:
            issues.append(dict(url=r["url"],title=r["title"],**f))
            counts["flag_"+f["reason"]]+=1
        out.write(json.dumps(r,ensure_ascii=False)+"\n")
(folder/"revisao_final_tecnicas.json").write_text(json.dumps(issues,ensure_ascii=False,indent=2),encoding="utf-8")
(folder/"relatorio_validacao_tecnicas.json").write_text(json.dumps(dict(counts),ensure_ascii=False,indent=2),encoding="utf-8")
print(json.dumps(dict(counts),ensure_ascii=False,indent=2))
