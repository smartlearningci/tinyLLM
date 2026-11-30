"""Build a reviewed recipe database without modifying source data."""
import argparse
import csv
import json
import re
import sqlite3
import unicodedata
from collections import Counter
from pathlib import Path

def key(s):
    return " ".join(unicodedata.normalize("NFC", s).casefold().split())

def build(folder):
    folder = Path(folder)
    corrections = {}
    with (folder / "correcoes.csv").open(encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            corrections[(row["url"], row["field"], key(row["original"]))] = row
    refs = {(r["url"], r["field"]): r for r in json.loads((folder / "referencias_receitas.json").read_text(encoding="utf-8"))}
    counts = Counter()
    used = set()
    issues = []
    output = folder / "receitas_validadas.sqlite"
    temp = folder / "receitas_validadas.tmp.sqlite"
    temp.unlink(missing_ok=True)
    with sqlite3.connect(temp) as db:
        db.execute("CREATE TABLE recipes (url TEXT PRIMARY KEY, title TEXT NOT NULL, normalized TEXT NOT NULL)")
        with (folder / "receitas_normalizadas.jsonl").open(encoding="utf-8") as f:
            for line in f:
                row = json.loads(line)
                url, recipe = row["url"], row["normalized"]
                section = None
                entries = []
                seen = {}
                def flag(field, issue, value):
                    counts[issue] += 1
                    issues.append(dict(url=url, title=recipe["title"], field=field, issue=issue, value=value))
                for i, entry in enumerate(recipe["ingredient_entries"]):
                    e = dict(entry)
                    field = f"ingredients[{i}]"
                    k = (url, field, key(e["original"]))
                    c = corrections.get(k)
                    e["source_index"] = i
                    if c:
                        used.add(k)
                        counts["manual_applied"] += 1
                        decision = c["decision"]
                        e["review_decision"] = decision
                        if decision == "exclude":
                            counts["excluded"] += 1
                            continue
                        if decision in {"corrected", "section", "equipment"}:
                            value = c["corrected"].strip()
                            if key(e["original"]) == key("unid. manjericão fresco") and key(c["note"]) == key("manjericão fresco a gosto"):
                                value = "manjericão fresco a gosto"
                            if not value:
                                raise ValueError(f"Empty correction: {url} {field}")
                            e["text"] = value
                            e["kind"] = {"corrected":"ingredient", "section":"section", "equipment":"equipment"}[decision]
                        elif decision not in {"valid","unknown"}:
                            raise ValueError(f"Unknown decision: {decision}")
                    e["text"] = unicodedata.normalize("NFC", e["text"])
                    e["text"] = re.sub(r"\b(dentes?) alho\b", r"\1 de alho", e["text"], flags=re.I)
                    e["text"] = re.sub(r"\b([2-9]|[1-9]\d+)\s+dente de alho\b", r"\1 dentes de alho", e["text"], flags=re.I)
                    if e["kind"] == "recipe_reference" and re.search(r"\breceita alentejana\b", e["text"], re.I) and re.search(r"\bempada\b", e["text"], re.I):
                        e["kind"] = "numeric"
                        counts["product_reference_fixed"] += 1
                    if e["kind"] == "section":
                        section = e["text"]
                    e["section"] = section
                    if e["kind"] == "recipe_reference":
                        e["reference"] = refs.get((url,field))
                        if not e["reference"] or e["reference"]["status"] != "candidate":
                            flag(field,"unresolved_reference",e["text"])
                    if e["kind"] == "duplicate_heading_candidate" and not c:
                        # Keep provenance; do not infer a section from a repeated unit.
                        raw = recipe["ingredient_entries"]
                        original = key(e["original"])
                        matches = []
                        for j in (i-1, i+1):
                            if 0 <= j < len(raw):
                                neighbor = key(raw[j]["original"])
                                if re.fullmatch(r"(?:\d+(?:[,.]\d+)?|[¼½¾⅓⅔])\s+" + re.escape(original), neighbor):
                                    matches.append(j)
                        if len(matches) == 1 and not (i > 0 and i+1 < len(raw) and key(raw[i-1]["original"]) == key(raw[i+1]["original"])):
                            j = matches[0]
                            other = raw[j]
                            decision = corrections.get((url, f"ingredients[{j}]", key(other["original"])), {}).get("decision")
                            if decision not in {"exclude","section","equipment","unknown","corrected"}:
                                e["kind"] = "extraction_artifact"
                                e["duplicate_of_source_index"] = j
                                counts["confirmed_heading_artifacts"] += 1
                    if e["kind"] == "unspecified":
                        e["quantity_status"] = "unspecified"
                        counts["unspecified_preserved"] += 1
                    if e["kind"] in {"duplicate_heading_candidate","uncertain","missing_numeric","quantity_at_end"} or e.get("review_decision") == "unknown":
                        flag(field,"needs_review",e["text"])
                    if e["kind"] not in {"section","equipment","duplicate_heading_candidate","extraction_artifact"}:
                        signature = (section,key(e["text"]))
                        if signature in seen:
                            flag(field,"possible_duplicate",f'{seen[signature]} / {field}: {e["text"]}')
                        seen[signature] = field
                    entries.append(e)
                recipe["ingredient_entries"] = entries
                recipe["ingredients"] = [e["text"] for e in entries if e["kind"] not in {"section","equipment","duplicate_heading_candidate","extraction_artifact"}]
                if not recipe["ingredients"] or not recipe["steps"]:
                    flag("recipe","missing_content","")
                db.execute("INSERT INTO recipes VALUES (?,?,?)",(url,recipe["title"],json.dumps(recipe,ensure_ascii=False)))
                counts["recipes"] += 1
        for k in corrections.keys() - used:
            counts["unmatched_corrections"] += 1
            issues.append(dict(url=k[0],title="",field=k[1],issue="unmatched_correction",value=k[2]))
        if db.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise RuntimeError("SQLite integrity check failed")
    if not counts["recipes"] or counts["unmatched_corrections"]:
        raise RuntimeError(f"Build stopped: {dict(counts)}; previous database unchanged")
    temp.replace(output)
    with (folder / "segunda_revisao.csv").open("w",encoding="utf-8-sig",newline="") as f:
        writer = csv.DictWriter(f,fieldnames=["url","title","field","issue","value"])
        writer.writeheader()
        writer.writerows(issues)
    report = dict(counts)
    report["unique_manual_corrections"] = len(corrections)
    report["database"] = str(output)
    (folder / "validacao.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
    print(json.dumps(report,ensure_ascii=False,indent=2))

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--folder",default="dados/culinaria/auditoria_v3")
    build(parser.parse_args().folder)
