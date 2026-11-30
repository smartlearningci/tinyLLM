import json
import csv
import sqlite3
from collections import Counter
from pathlib import Path

folder = Path("dados/culinaria/auditoria_v3")
counts = Counter()
issues = []
excluded = {}
with (folder / "correcoes.csv").open(encoding="utf-8-sig") as f:
    for row in csv.DictReader(f):
        excluded[(row["url"],row["field"],row["original"])] = row["decision"]
with sqlite3.connect((folder / "receitas_validadas.sqlite").resolve().as_uri()+"?mode=ro",uri=True) as db:
    urls = {r[0] for r in db.execute("SELECT url FROM recipes")}
    counts["sqlite_integrity_ok"] = int(db.execute("PRAGMA integrity_check").fetchone()[0]=="ok")
    for line in (folder / "receitas_normalizadas.jsonl").open(encoding="utf-8"):
        row = json.loads(line)
        url = row["url"]
        def flag(reason, index=None):
            issues.append(dict(url=url,reason=reason,index=index))
        if url not in urls:
            flag("missing_recipe")
            continue
        urls.remove(url)
        counts["recipes_checked"] += 1
        recipe = json.loads(db.execute("SELECT normalized FROM recipes WHERE url=?",(url,)).fetchone()[0])
        entries = recipe["ingredient_entries"]
        indexed = {e["source_index"]:e for e in entries}
        if len(indexed)!=len(entries):
            flag("duplicate_source_index")
        for i, original in enumerate(row["original"]["ingredients"]):
            counts["original_entries"] += 1
            if i not in indexed:
                if excluded.get((url,f"ingredients[{i}]",original))=="exclude":
                    counts["manual_exclusions"] += 1
                else:
                    flag("unaccounted_ingredient",i)
                continue
            e = indexed[i]
            counts["preserved_"+e["kind"]] += 1
            if e["original"] != original:
                flag("original_mismatch",i)
            if e["kind"]=="extraction_artifact":
                j=e.get("duplicate_of_source_index")
                if j not in indexed or indexed[j]["kind"] in {"section","equipment","extraction_artifact","duplicate_heading_candidate"}:
                    flag("artifact_without_retained_neighbor",i)
        if any(i<0 or i>=len(row["original"]["ingredients"]) for i in indexed):
            flag("unexpected_source_index")
        if recipe["steps"] != row["original"]["steps"]:
            flag("steps_changed")
        expected=[e["text"] for e in entries if e["kind"] not in {"section","equipment","duplicate_heading_candidate","extraction_artifact"}]
        if recipe["ingredients"]!=expected:
            flag("ingredient_list_mismatch")
    for url in urls:
        issues.append(dict(url=url,reason="unexpected_recipe"))
counts["integrity_issues"]=len(issues)
report=dict(counts)
report["issues"]=issues
(folder/"integridade.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
print(json.dumps(report,ensure_ascii=False,indent=2))
