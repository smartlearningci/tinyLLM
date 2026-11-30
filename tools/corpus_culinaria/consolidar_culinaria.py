import json
import sqlite3
from pathlib import Path
from collections import Counter

root = Path("dados/culinaria")
audit = root / "auditoria_v3"
tech = root / "tecnicas_v1"
target = root / "culinaria.sqlite"
temp = root / "culinaria.sqlite.tmp"
if temp.exists():
    temp.unlink()
counts = Counter()
expected = {"recipes":4348,"techniques":151,"articles":76}
seen = set()

def insert(db, table, url, title, payload, status):
    if not url or not title or url in seen:
        raise ValueError("Missing identity or duplicate URL: "+str(url))
    seen.add(url)
    db.execute(f"INSERT INTO {table} (url,title,source,quality_status,safety_status,training_permission,training_eligible,payload) VALUES (?,?,?,?,?,?,?,?)",
        (url,title,"Pingo Doce",status,"pending","unverified",0,json.dumps(payload,ensure_ascii=False)))
    counts[table]+=1
    counts[table+"_status_"+status]+=1

try:
    with sqlite3.connect(temp) as db:
        for table in expected:
            db.execute(f"""CREATE TABLE {table} (
                url TEXT PRIMARY KEY, title TEXT NOT NULL, source TEXT NOT NULL,
                quality_status TEXT NOT NULL, safety_status TEXT NOT NULL,
                training_permission TEXT NOT NULL,
                training_eligible INTEGER NOT NULL DEFAULT 0 CHECK (
                    training_eligible IN (0,1) AND
                    (training_eligible=0 OR (quality_status='approved' AND safety_status='approved' AND training_permission='verified'))
                ), payload TEXT NOT NULL)""")
        db.execute("CREATE TABLE metadata (key TEXT PRIMARY KEY,value TEXT NOT NULL)")
        with sqlite3.connect((audit/"receitas_validadas.sqlite").resolve().as_uri()+"?mode=ro",uri=True) as src:
            if src.execute("PRAGMA integrity_check").fetchone()[0]!="ok":
                raise ValueError("Recipe source integrity failure")
            for url,title,raw in src.execute("SELECT url,title,normalized FROM recipes ORDER BY url"):
                insert(db,"recipes",url,title,json.loads(raw),"structurally_validated")
        for table,name in [("techniques","tecnicas_validadas.jsonl"),("articles","artigos_validados.jsonl")]:
            with (tech/name).open(encoding="utf-8") as f:
                for line in f:
                    if line.strip():
                        r=json.loads(line)
                        insert(db,table,r["url"],r["title"],r,r.get("status","review"))
        for table,n in expected.items():
            if counts[table]!=n:
                raise ValueError(f"{table}: expected {n}, found {counts[table]}")
        db.execute("CREATE VIEW training_ready AS "+" UNION ALL ".join(f"SELECT '{t}' AS kind,url,title,payload FROM {t} WHERE training_eligible=1 AND quality_status='approved' AND safety_status='approved' AND training_permission='verified'" for t in expected))
        counts["training_eligible"]=db.execute("SELECT COUNT(*) FROM training_ready").fetchone()[0]
        counts["total"]=len(seen)
        counts["integrity_ok"]=int(db.execute("PRAGMA integrity_check").fetchone()[0]=="ok")
        if not counts["integrity_ok"] or counts["training_eligible"]:
            raise ValueError("Integrity or training gate failure")
        db.execute("INSERT INTO metadata VALUES (?,?)",("schema_version","1"))
        db.execute("INSERT INTO metadata VALUES (?,?)",("report",json.dumps(dict(counts))))
    temp.replace(target)
except Exception:
    temp.unlink(missing_ok=True)
    raise
(root/"relatorio_consolidacao.json").write_text(json.dumps(dict(counts),ensure_ascii=False,indent=2),encoding="utf-8")
print(json.dumps(dict(counts),ensure_ascii=False,indent=2))
print("Database:",target)
