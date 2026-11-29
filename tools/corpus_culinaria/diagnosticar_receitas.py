"""Read-only contextual audit; never deletes ingredients."""
import argparse
import csv
import json
import sqlite3
from collections import defaultdict, Counter
from pathlib import Path

def run(folder):
    folder = Path(folder)
    warnings = defaultdict(list)
    with (folder / "segunda_revisao.csv").open(encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            warnings[row["url"]].append(row)
    counts = Counter()
    output = folder / "diagnostico_receitas.jsonl"
    dbpath = folder / "receitas_validadas.sqlite"
    with sqlite3.connect(dbpath.resolve().as_uri()+"?mode=ro", uri=True) as db, output.open("w",encoding="utf-8") as out:
        with (folder / "receitas_normalizadas.jsonl").open(encoding="utf-8") as source:
            for line in source:
                record = json.loads(line)
                url = record["url"]
                if url not in warnings:
                    continue
                result = db.execute("SELECT normalized FROM recipes WHERE url=?", (url,)).fetchone()
                if not result:
                    counts["missing_recipe"] += 1
                    continue
                recipe = json.loads(result[0])
                original = record["original"]
                entries = recipe["ingredient_entries"]
                groups = defaultdict(list)
                for e in entries:
                    if e["kind"] not in {"section","equipment","duplicate_heading_candidate"}:
                        groups[(e.get("section")," ".join(e["text"].casefold().split()))].append(e["source_index"])
                duplicates = []
                for (section,value), positions in groups.items():
                    if len(positions) > 1:
                        adjacent = any(b-a==1 for a,b in zip(positions,positions[1:]))
                        duplicates.append(dict(section=section,value=value,positions=positions,adjacent=adjacent))
                        counts["duplicate_groups"] += 1
                        counts["adjacent_groups"] += int(adjacent)
                out.write(json.dumps(dict(url=url,title=recipe["title"],warnings=warnings[url],original_ingredients=original["ingredients"],corrected_entries=entries,duplicate_groups=duplicates,steps=recipe["steps"]),ensure_ascii=False)+"\n")
                counts["recipes_examined"] += 1
    print(json.dumps(dict(counts),ensure_ascii=False,indent=2))
    print(output)

if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--folder",default="dados/culinaria/auditoria_v3")
    run(p.parse_args().folder)
