"""Auditoria conservadora de receitas. Não altera a base original."""
import argparse
import csv
import json
import re
import sqlite3
from collections import Counter
from pathlib import Path

def audit(db, out):
    out.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(Path(db).resolve().as_uri() + "?mode=ro", uri=True)
    rows = conn.execute("SELECT url, normalized FROM pages WHERE kind='recipe' AND status='accepted' ORDER BY url").fetchall()
    conn.close()
    counts = Counter()
    quantity_types = Counter()
    titles = Counter()
    recipes = []
    issues = []
    def flag(url, field, code, original):
        counts[code] += 1
        issues.append(dict(url=url, field=field, issue=code, original=original, correction="", decision=""))
    for url, raw in rows:
        r = json.loads(raw)
        titles[r["title"].strip().casefold()] += 1
        recipes.append((url, r))
    def title_key(value):
        return " ".join(re.findall(r"\w+", value.casefold()))
    title_index = {}
    for url, recipe in recipes:
        title_index.setdefault(title_key(recipe["title"]), []).append(url)
    references = []
    with (out / "receitas_normalizadas.jsonl").open("w", encoding="utf-8") as f:
        for url, r in recipes:
            cleaned = dict(r)
            cleaned["ingredients"] = []
            cleaned["ingredient_entries"] = []
            section = None
            for i, original in enumerate(r["ingredients"]):
                s = " ".join(original.split())
                s = re.sub(r"^1\s+q\.b\.\s+(.+)$", r"\1 q.b.", s, flags=re.I)
                s = re.sub(r"\bc\. de sopa\b", "colher de sopa", s)
                s = re.sub(r"\bc\. de chá\b", "colher de chá", s)
                s = re.sub(r"^\(±\)\s*", "±", s)
                if s.casefold() == "to taste black pepper":
                    s = "Pimenta preta a gosto"
                elif s.casefold() == "for the dressing":
                    s = "Para o molho"
                heading = re.sub(r"^(?:emb\.|unid\.|g|kg|ml|dl|folha|cálice|colher de (?:sopa|chá|café)|c\. de (?:sopa|chá|café|sobremesa))\s+(?=Para\s|CAMADA DE MORANGO$)", "", s, flags=re.I)
                def signature(value):
                    value = " ".join(value.casefold().split())
                    value = re.sub(r"\bq\.b\.", "quanto baste", value)
                    return value
                current = signature(original)
                neighbors = [signature(r["ingredients"][j]) for j in (i-1,i+1) if 0<=j<len(r["ingredients"])]
                unit = r"(?:g|kg|ml|dl|cl|l|unid\.|emb\.|c\. de (?:chá|sopa|café|sobremesa))"
                duplicate_heading = bool(re.match(unit+r"\s+", current)) and any(re.fullmatch(r"(?:\d+(?:[,.]\d+)?|[¼½¾⅓⅔])\s+"+re.escape(current), neighbor) for neighbor in neighbors)
                flexible_prefix = re.fullmatch(r"quanto baste\s+(.+)", current)
                if flexible_prefix:
                    ingredient = flexible_prefix[1]
                    duplicate_heading = duplicate_heading or any(neighbor in {"1 quanto baste "+ingredient, ingredient+" quanto baste"} for neighbor in neighbors)
                reference = re.search(r"\breceita\s+(?:de\s+|do\s+|da\s+)?(.+?)(?:\s+(?:±\s*)?\d+(?:[,.]\d+)?\s*(?:c\. de (?:sopa|chá|café)|g|ml|dl))?$", original, re.I)
                if reference:
                    target = reference[1].strip()
                    candidates = [u for u in title_index.get(title_key(target), []) if u != url]
                    kind = "recipe_reference"
                    references.append(dict(url=url, field=f"ingredients[{i}]", original=original, target=target, candidates=candidates, status="candidate" if len(candidates)==1 else "unresolved"))
                elif duplicate_heading:
                    kind = "duplicate_heading_candidate"
                    flag(url, f"ingredients[{i}]", "duplicate_heading_candidate", original)
                elif re.match(r"^(?:Para\s+|Ingredientes para\s+|Sugestão de toppings\s+\d)", heading, re.I) or heading.rstrip(":").casefold() in {"recheio", "base", "massa", "molho", "merengue", "recheio e decoração", "carnes para o caldo", "batido verde", "batido rosa", "camada de morango", "creme de canela", "creme de queijo", "massa das bolachas", "recheio cinnamon roll", "glacê de amêndoa", "mousse de chocolate preto", "tiborna de atum", "tiborna de bacalhau", "cobertura de chocolate", "glacé de açúcar", "massa de batata", "molho de caramelo", "vinagrete de lima com mostarda"}:
                    section = heading.rstrip(":")
                    kind = "section"
                    s = section
                elif re.fullmatch(r"(?:fio de cozinha|cordel para atar|formas de metal para cannoli|paus de madeira|utensílios de cozinha|pauzinho de espetada 8 unid\.)", s, re.I):
                    kind = "equipment"
                elif re.search(r"\b(?:a gosto|quanto baste)\b|q\.b\.", s, re.I):
                    kind = "flexible"
                elif re.match(r"^(?:[±~≈]\s*\d|cerca de\s+\d|aproximadamente\s+\d|(?:uma|um|\d+)\s+(?:pitada|punhado|fio|gota)s?\b)", s, re.I):
                    kind = "approximate"
                elif re.match(r"^(?:\d|[¼½¾⅓⅔])", s):
                    kind = "numeric"
                elif re.search(r"\s(?:±\s*)?\d+(?:[,.]\d+)?\s*(?:kg|g|ml|dl|cl|L|fatias?|conchas?|c\.\s*(?:de\s*)?(?:sopa|chá|sobremesa)|colher(?:es)? de (?:sopa|chá|sobremesa))\.?$", s, re.I):
                    kind = "quantity_at_end"
                    # Preserve explicit evidence, including conflicting leading units.
                    flag(url, f"ingredients[{i}]", "quantity_position_review", original)
                elif re.match(r"^(?:g|kg|ml|cl|dl|l|unid\.|emb\.|dentes?|folhas?|c\.\s*de\s*(?:café|chá|sopa)|colher(?:es)?\s+de\s+(?:sopa|chá|café))\s+", s, re.I):
                    kind = "missing_numeric"
                    flag(url, f"ingredients[{i}]", "quantity_uncertain", original)
                elif re.fullmatch(r"(?:sal(?: fino| grosso)?|pimenta(?: preta| branca)?|azeite|óleo|açúcar|água)", s, re.I):
                    kind = "unspecified"
                elif re.fullmatch(r"(?:cebola|cenoura|manteiga|fermento em pó|leite condensado|sumo e raspa de lima|natas|vinagre|óleo de coco|pimenta preta de moinho|pimenta rosa|hortelã|açúcar mascavado|vinho branco|sementes de sésamo|chocolate preto|aipo|morango|coco ralado Pingo Doce|castanhas congeladas|legumes salteados|fruta à escolha \(ex: uvas, maçã, romã\))", s, re.I):
                    kind = "unspecified"
                else:
                    kind = "uncertain"
                    flag(url, f"ingredients[{i}]", "quantity_uncertain", original)
                def spoon(m):
                    number, unit = m.groups()
                    return number + (" colheres de " if int(number)>1 else " colher de ") + unit
                s = re.sub(r"(?<![\d,./])(\d+)\s+(?:c\. de|colher de)\s+(chá|sopa|café|sobremesa)", spoon, s)
                s = re.sub(r"\bc\. de (chá|sopa|café|sobremesa)\b", r"colher de \1", s)
                s = re.sub(r"\b(\d+)\s+unid\.", lambda m: m[1]+(" unidades" if int(m[1])>1 else " unidade"), s)
                s = s.replace("q.b.", "quanto baste")
                quantity_types[kind] += 1
                cleaned["ingredient_entries"].append(dict(text=s, kind=kind, section=section, original=original))
                cleaned["ingredients"].append(s)
            operations = []
            for i, step in enumerate(r["steps"]):
                durations = re.findall(r"\b\d+(?:\s*(?:a|–|-)\s*\d+)?\s*(?:minutos?|horas?)\b", step, re.I)
                temperatures = re.findall(r"\b\d+\s*[°º]\s*C\b", step, re.I)
                if durations or temperatures:
                    operations.append(dict(step=i+1, durations=durations, temperatures=temperatures, evidence=step))
            cleaned["time_evidence"] = operations
            for field in ("servings", "prep_minutes", "cook_minutes", "total_minutes"):
                if r.get(field) in (None, "", 0):
                    flag(url, field, "missing_"+field, "")
            p,c,t = (r.get(k) for k in ("prep_minutes","cook_minutes","total_minutes"))
            if all(isinstance(v,(int,float)) and v>0 for v in (p,c,t)) and p+c!=t:
                flag(url,"times","time_inconsistent",json.dumps([p,c,t]))
            if titles[r["title"].strip().casefold()] > 1:
                flag(url,"title","duplicate_title",r["title"])
            f.write(json.dumps(dict(url=url, original=r, normalized=cleaned), ensure_ascii=False)+"\n")
    with (out / "revisao.csv").open("w", encoding="utf-8-sig", newline="") as f:
        writer=csv.DictWriter(f, fieldnames=["url","field","issue","original","correction","decision"])
        writer.writeheader()
        writer.writerows(issues)
    (out/"referencias_receitas.json").write_text(json.dumps(references,ensure_ascii=False,indent=2),encoding="utf-8")
    history = out / "correcoes.sqlite"
    reviewed = set()
    if history.exists():
        with sqlite3.connect(history.resolve().as_uri()+"?mode=ro", uri=True) as h:
            reviewed = set(h.execute("SELECT url,field,original FROM history"))
    ingredient_issues = [i for i in issues if i["issue"] in {"quantity_uncertain","quantity_position_review","duplicate_heading_candidate"}]
    pending = sum((i["url"],i["field"],i["original"]) not in reviewed for i in ingredient_issues)
    report=dict(recipe_references=len(references), reference_unique_candidates=sum(r["status"]=="candidate" for r in references), ingredient_review_total=len(ingredient_issues), ingredient_review_pending=pending, recipes=len(rows), quantity_types=dict(quantity_types), issues=dict(counts), recipes_with_issues=len({i["url"] for i in issues}))
    (out/"relatorio.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
    print(json.dumps(report,ensure_ascii=False,indent=2))

if __name__ == "__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--db",default="dados/culinaria/pingodoce.sqlite")
    p.add_argument("--out",default="dados/culinaria/auditoria_v3")
    a=p.parse_args()
    audit(a.db,Path(a.out))
