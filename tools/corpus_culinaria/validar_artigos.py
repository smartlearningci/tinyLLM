import json
import re
import hashlib
import unicodedata
from pathlib import Path
from collections import Counter

folder = Path("dados/culinaria/tecnicas_v1")
counts = Counter()
seen = {}
review = []
patterns = {
    "food_safety": r"descongel|congel|conserv|esteriliz|pasteuriz|ferment|temperatura ambiente|carne crua|peixe cru|ovos? crus?|micro-ondas|validade|reaquecer|frigorífico|bactéri|intoxica|cozedura|cozer|assar|fritar",
    "promotional": r"pingo doce|aproveite|descubra|saiba mais|veja (?:o|os|a|as|também)|experimente|não se vai arrepender",
    "video_dependency": r"(?:veja|mostramos|assista|aprenda).{0,70}v[ií]deo",
    "nonculinary": r"descalcific|detergente|decoraç|pintar ovos|artesanato",
    "markup": r"<[^>]+>|&[a-z]+;",
}
records = [json.loads(line) for line in (folder/"artigos.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]
urls = set()
with (folder/"artigos_validados.jsonl").open("w",encoding="utf-8") as out:
    for r in records:
        counts["articles"] += 1
        if r["url"] in urls:
            raise ValueError("Duplicate URL: "+r["url"])
        urls.add(r["url"])
        body = r["body"]
        paragraphs = [p.strip() for p in re.split(r"\n+",body) if p.strip()]
        flags = []
        normalized = unicodedata.normalize("NFC"," ".join(body.casefold().split()))
        digest = hashlib.sha256(normalized.encode()).hexdigest()
        if digest in seen:
            flags.append({"reason":"exact_duplicate","duplicate_of":seen[digest]})
        else:
            seen[digest] = r["url"]
        if len(body.split()) < 50:
            flags.append({"reason":"short_article"})
        for i,p in enumerate([r["title"]]+paragraphs):
            for reason,pattern in patterns.items():
                if re.search(pattern,p,re.I):
                    flags.append({"reason":reason,"paragraph_index":i-1,"text":p})
        r["paragraphs"] = paragraphs
        r["quality_flags"] = flags
        r["status"] = "review" if flags else "screened"
        r["safety_review_required"] = True
        r["training_permission"] = "unverified"
        r["training_eligible"] = False
        counts[r["status"]] += 1
        counts["words"] += len(body.split())
        for reason in {f["reason"] for f in flags}:
            counts["articles_flag_"+reason] += 1
        if flags:
            review.append({"url":r["url"],"title":r["title"],"flags":flags})
        out.write(json.dumps(r,ensure_ascii=False)+"\n")
(folder/"revisao_artigos.json").write_text(json.dumps(review,ensure_ascii=False,indent=2),encoding="utf-8")
(folder/"relatorio_validacao_artigos.json").write_text(json.dumps(dict(counts),ensure_ascii=False,indent=2),encoding="utf-8")
print(json.dumps(dict(counts),ensure_ascii=False,indent=2))
