#!/usr/bin/env python3
"""Read-only diagnostic of C eligibility; exports only aggregate counts."""
import argparse,sqlite3,json,re
from pathlib import Path
from collections import Counter
from contextlib import closing
from fractions import Fraction
import tools_c1 as c
from gerar_perguntas_reais_piloto_v2 import scenarios
def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--db",default="dados/culinaria/culinaria.sqlite")
    p.add_argument("--out",default="dados/culinaria/diagnostico_c_v1.json")
    a=p.parse_args()
    counts=Counter();kinds=Counter();units=Counter();outcomes=Counter();by_kind=Counter()
    with closing(sqlite3.connect(Path(a.db).resolve().as_uri()+"?mode=ro",uri=True)) as con:
        for (raw,) in con.execute("SELECT payload FROM recipes"):
            r=json.loads(raw);counts["recipes"]+=1
            if any(s["label"]=="C" for s in scenarios(r)):counts["current_eligible_recipes"]+=1
            supported=False
            for e in r.get("ingredient_entries",[]):
                counts["entries"]+=1
                kind=str(e.get("kind","missing"));kinds[kind]+=1
                if c.pendente(e):
                    counts["pending_entries"]+=1;continue
                if kind in {"section","equipment","extraction_artifact"}:continue
                t=e.get("text","")
                q=c.quantidade(t)
                if not q:
                    counts["quantity_parse_failed"]+=1;continue
                counts["quantity_parsed"]+=1;by_kind[kind]+=1
                n,rest=q
                m=re.fullmatch(r"(kg|g|mg|l|dl|cl|ml)\s+(?:de\s+)?(.+)",rest,re.I)
                egg=re.fullmatch(r"(?:unidades?\s+|unid\.\s+)?ovos?",rest,re.I)
                if m:
                    unit=m[1].lower();suffix=unit+" de "+m[2].strip()
                elif egg:
                    unit="ovos";suffix=rest
                else:
                    counts["other_unit_or_name"]+=1;continue
                units[unit]+=1
                if n<=0:continue
                param="Tenho "+c.formatar(n)+" "+suffix+"."
                result=c.falta(r,param)
                if result=="A quantidade disponível é suficiente.":
                    outcomes["sufficient"]+=1
                    small=n/2
                    if egg and n.denominator==1:
                        if n<2:continue
                        small=Fraction(max(1,int(n)//2))
                    missing=c.falta(r,"Tenho "+c.formatar(small)+" "+suffix+".")
                    if missing.startswith("Quantidade em falta:"):
                        counts["validated_pairs"]+=1;supported=True
                    else:outcomes["missing_case_rejected"]+=1
                elif result.startswith("Não foi possível"):outcomes["comparison_rejected"]+=1
                elif result.startswith("É necessário esclarecer"):outcomes["ambiguous"]+=1
                else:outcomes["other"]+=1
            if supported:counts["expanded_eligible_recipes"]+=1
    report={"status":"DIAGNOSTIC_ONLY","training_authorized":False,"counts":dict(counts),"entry_kinds":dict(kinds),"parsed_by_kind":dict(by_kind),"candidate_units":dict(units),"tool_outcomes":dict(outcomes),"limitations":["Uses existing tool as comparison oracle, not independent arithmetic validation","No source text exported","Expanded candidates not yet approved"]}
    dest=Path(a.out);dest.parent.mkdir(parents=True,exist_ok=True)
    dest.write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n")
    print(json.dumps(report,ensure_ascii=False,indent=2))
if __name__=="__main__":main()
