import json
import sqlite3
import re
from collections import Counter
from pathlib import Path
from html import unescape

folder = Path("dados/culinaria/tecnicas_v1")
source = Path("dados/culinaria/pingodoce.sqlite")
existing = {json.loads(line)["url"] for line in (folder/"tecnicas.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()}
counts = Counter()
pending = []

def nodes(x):
    if isinstance(x, list):
        for v in x:
            yield from nodes(v)
    elif isinstance(x, dict):
        yield x
        yield from nodes(x.get("@graph", []))

with sqlite3.connect(source.resolve().as_uri()+"?mode=ro", uri=True) as db, (folder/"artigos.jsonl").open("w", encoding="utf-8") as out:
    for url, raw in db.execute("SELECT url,raw FROM pages WHERE kind='technique' ORDER BY url"):
        counts["pages"] += 1
        if url in existing:
            counts["structured"] += 1
            continue
        try:
            articles = [n for n in nodes(json.loads(raw)) if "Article" in ([n.get("@type")] if isinstance(n.get("@type"),str) else (n.get("@type") or []))]
            if len(articles) != 1:
                raise ValueError("missing or ambiguous article")
            n = articles[0]
            original = n.get("articleBody") or ""
            body = unescape(original).replace("\r\n","\n").replace("\r","\n")
            body = "\n".join(line.strip() for line in body.splitlines())
            body = re.sub(r"\n{3,}", "\n\n", body).strip()
            title = n.get("headline") or ""
            if not title.strip() or not body:
                raise ValueError("empty article body or title")
            record = dict(url=url,title=title,description=n.get("description"),keywords=n.get("keywords"),body=body,original_body=original,word_count=len(body.split()),status="review",source_type="Article")
            out.write(json.dumps(record,ensure_ascii=False)+"\n")
            counts["articles_recovered"] += 1
            counts["article_words"] += record["word_count"]
        except (ValueError,TypeError,AttributeError) as exc:
            pending.append(dict(url=url,reason=str(exc)))
            counts["pending"] += 1
(folder/"artigos_pendentes.json").write_text(json.dumps(pending,ensure_ascii=False,indent=2),encoding="utf-8")
(folder/"relatorio_artigos.json").write_text(json.dumps(dict(counts),ensure_ascii=False,indent=2),encoding="utf-8")
print(json.dumps(dict(counts),ensure_ascii=False,indent=2))
