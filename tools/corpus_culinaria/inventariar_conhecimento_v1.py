#!/usr/bin/env python3
"""Inventário local da base culinária; exporta apenas metadados, nunca texto das receitas."""
import argparse, hashlib, json, sqlite3
from pathlib import Path
from collections import Counter, defaultdict

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--db",default="dados/culinaria/culinaria.sqlite")
    p.add_argument("--out",default="dados/culinaria/conhecimento_v1/inventario.json")
    a=p.parse_args()
    db=Path(a.db).resolve()
    if not db.is_file(): p.error("Base de dados inexistente")
    h=hashlib.sha256()
    with db.open("rb") as f:
        for chunk in iter(lambda:f.read(1024*1024),b""): h.update(chunk)
    report={"database_sha256":h.hexdigest(),"bytes":db.stat().st_size,"tables":{},"status":"INVENTORY_ONLY"}
    with sqlite3.connect(db.as_uri()+"?mode=ro",uri=True) as con:
        con.row_factory=sqlite3.Row
        for table in ("recipes","techniques","articles"):
            cols=[x[1] for x in con.execute(f"PRAGMA table_info({table})")]
            if not cols:
                report["tables"][table]={"missing":True};continue
            counts=Counter();fields=defaultdict(Counter);lists=defaultdict(Counter)
            statuses={c:Counter() for c in ("source","quality_status","safety_status","training_permission","training_eligible") if c in cols}
            combinations=Counter();eligible_fields=Counter();eligible_chars=0
            for row in con.execute(f"SELECT * FROM {table}"):
                counts["rows"]+=1
                for c,d in statuses.items(): d[str(row[c])]+=1
                combinations[tuple(str(row[c]) for c in statuses)]+=1
                try: payload=json.loads(row["payload"])
                except (ValueError,TypeError,KeyError,IndexError):
                    counts["invalid_payload"]+=1;continue
                if not isinstance(payload,dict):
                    counts["invalid_payload"]+=1;continue
                counts["valid_payload"]+=1
                for k,v in payload.items():
                    fields[k][type(v).__name__]+=1
                    if v is not None and v!="":
                        fields[k]["nonempty"]+=bool(v)
                    if isinstance(v,list):
                        lists[k]["items"]+=len(v)
                        for item in v:
                            lists[k]["type:"+type(item).__name__]+=1
                            if isinstance(item,dict):
                                for field in item: lists[k]["key:"+field]+=1
                    if isinstance(v,str): fields[k]["characters"]+=len(v)
                # Flag existente, não é uma confirmação independente de direitos.
                if "training_eligible" in cols and str(row["training_eligible"])=="1":
                    counts["marked_eligible"]+=1
                    for k,v in payload.items():
                        if isinstance(v,str): eligible_fields[k]+=len(v);eligible_chars+=len(v)
                        elif isinstance(v,list):
                            n=sum(len(x) for x in v if isinstance(x,str))
                            eligible_fields[k]+=n;eligible_chars+=n
                if table=="recipes":
                    servings=payload.get("servings")
                    if str(servings).isdigit() and int(servings)>0: counts["positive_integer_servings"]+=1
                    elif servings: counts["other_servings"]+=1
                    else: counts["missing_servings"]+=1
            report["tables"][table]={"columns":cols,"counts":dict(counts),"statuses":{k:dict(v) for k,v in statuses.items()},"status_combinations":[{"values":dict(zip(statuses,k)),"count":v} for k,v in combinations.items()],"payload_fields":{k:dict(v) for k,v in fields.items()},"list_fields":{k:dict(v) for k,v in lists.items()},"marked_eligible_string_characters":eligible_chars,"marked_eligible_field_characters":dict(eligible_fields)}
    out=Path(a.out);out.parent.mkdir(parents=True,exist_ok=True)
    tmp=out.with_suffix(".tmp");tmp.write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf-8");tmp.replace(out)
    print(json.dumps({k:v.get("counts",{}) for k,v in report["tables"].items()},ensure_ascii=False,indent=2))
    print("Inventário:",out)
    print("Nenhum conteúdo exportado para treino; permissões por confirmar.")

if __name__=="__main__": main()
