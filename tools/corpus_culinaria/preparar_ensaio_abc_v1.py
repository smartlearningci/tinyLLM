#!/usr/bin/env python3
"""Export a balanced development benchmark without recipe text/tool output."""
import argparse,hashlib,json,random
from pathlib import Path
from collections import Counter,defaultdict
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def rows(p):return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x.strip()]
def main():
    p=argparse.ArgumentParser()
    p.add_argument("--root",default="dados/culinaria/particoes_abc_v1")
    p.add_argument("--out",default="dados/culinaria/ensaio_abc_v1")
    p.add_argument("--per-class",type=int,default=60)
    p.add_argument("--seed",type=int,default=42)
    a=p.parse_args();root=Path(a.root);out=Path(a.out)
    if a.per_class<1:p.error("per-class deve ser positivo")
    report=json.loads((root/"resumo.json").read_text())
    for name in ("validation_perguntas.jsonl","validation_contextos_local.jsonl"):
        if sha(root/name)!=report["output_sha256"][name]:raise ValueError("Hash divergente: "+name)
    qs=rows(root/"validation_perguntas.jsonl")
    cs=defaultdict(list)
    for c in rows(root/"validation_contextos_local.jsonl"):cs[c["question_id"]].append(c)
    rng=random.Random(a.seed);result=[]
    for label in "ABC":
        pool=[q for q in qs if q["label"]==label and cs[q["id"]]]
        rng.shuffle(pool)
        used=set();selected=[]
        for q in pool:
            options=[c for c in cs[q["id"]] if c["recipe_id"] not in used]
            if not options:continue
            c=rng.choice(options);used.add(c["recipe_id"])
            selected.append({"id":q["id"],"question":q["question"],"label":label,"recipe_id":c["recipe_id"],"parameter":c["parameter"],"case":c.get("case")})
            if len(selected)==a.per_class:break
        if len(selected)!=a.per_class:raise ValueError(f"{label}: apenas {len(selected)} receitas distintas")
        result.extend(selected)
    rng.shuffle(result);out.mkdir(parents=True,exist_ok=True)
    f=out/"benchmark_abc.jsonl";f.write_text("".join(json.dumps(x,ensure_ascii=False)+"\n" for x in result),encoding="utf-8")
    manifest={"status":"DEVELOPMENT_EVALUATION_ONLY","training_authorized":False,"seed":a.seed,"count":len(result),"classes":dict(Counter(x["label"] for x in result)),"sha256":sha(f),"source_partition_sha256":sha(root/"resumo.json"),"limitations":["Previously reviewed validation questions, not a fresh independent test","No source recipe text or tool results exported","External upload of minimal facts requires authorization"]}
    (out/"manifest_abc.json").write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+"\n")
    print(json.dumps(manifest,ensure_ascii=False,indent=2))
if __name__=="__main__":main()
