"""Preparar revisão local das fontes F (técnicas) e D (substituições).
Não modifica SQLite, não aprova automaticamente, não exporta para treino.
Pesquisa textual apenas nas FONTES, nunca na pergunta de um utilizador.
Os candidatos D são evidência para revisão, não alternativas confirmadas.
"""
import argparse,csv,hashlib,json,re,sqlite3
from pathlib import Path
from collections import Counter
from contextlib import closing

# Sinalizadores de descoberta documental, não regras de intenção.
PATTERN=re.compile(r"\b(?:substitu\w*|alternativ[ao]s?|em vez de|no lugar de|trocar|troque|pode usar|poderá usar|pode utilizar)\b",re.I)
def sha_text(s):return hashlib.sha256(s.encode("utf-8")).hexdigest()
def write_csv(path,fields,rows):
    with path.open("x",encoding="utf-8-sig",newline="") as f:
        w=csv.DictWriter(f,fieldnames=fields,delimiter=";")
        w.writeheader();w.writerows(rows)

def collect(con):
    techniques=[];candidates=[];counts=Counter()
    for table in ("techniques","articles","recipes"):
        for url,title,quality,safety,permission,raw in con.execute(
            f"SELECT url,title,quality_status,safety_status,training_permission,payload FROM {table} ORDER BY url"):
            counts[table]+=1
            r=json.loads(raw);digest=sha_text(raw)
            if table=="techniques":
                steps=r.get("steps",[])
                techniques.append(dict(url=url,title=title,payload_sha=digest,quality_current=quality,
                    safety_current=safety,training_permission_current=permission,
                    steps=json.dumps(steps,ensure_ascii=False),materials=json.dumps(r.get("materials",[]),ensure_ascii=False),
                    flags=json.dumps(r.get("quality_flags",[]),ensure_ascii=False),
                    quality_review="",safety_review="",usage_permission_review="",notes=""))
            fields=("paragraphs",) if table=="articles" else ("steps",)
            for field in fields:
                for i,s in enumerate(r.get(field,[]) or []):
                    if not isinstance(s,str) or not PATTERN.search(s):continue
                    candidates.append(dict(table=table,url=url,title=title,payload_sha=digest,field=field,
                        position=i+1,evidence=s,recipe_id=url if table=="recipes" else "",
                        ingredient_id="",alternative_text="",scope="",quality_review="",safety_review="",
                        usage_permission_review="",notes=""))
                    counts["D_candidates_"+table]+=1
    counts["F_review_rows"]=len(techniques)
    counts["D_candidate_rows"]=len(candidates)
    return techniques,candidates,dict(counts)

def self_test():
    with closing(sqlite3.connect(":memory:")) as con:
        for t in ("techniques","articles","recipes"):
            con.execute(f"CREATE TABLE {t}(url,title,quality_status,safety_status,training_permission,payload)")
        for t,items in (
            ("techniques",{"steps":["Misturar os ingredientes."]}),
            ("articles",{"paragraphs":["Exemplo fictício: em vez de X, usar Y."]}),
            ("recipes",{"steps":["Exemplo fictício: substituir X por Y.","Misturar."]})):
            con.execute(f"INSERT INTO {t} VALUES(?,?,?,?,?,?)",(t,"Fixture","review","pending","unverified",json.dumps(items)))
        f,d,n=collect(con)
        assert len(f)==1 and len(d)==2
        assert all(not x["quality_review"] and not x["safety_review"] for x in f+d)
        assert d[0]["recipe_id"]=="" and d[1]["recipe_id"]=="recipes"
        assert n["D_candidate_rows"]==2
    print("[OK] Descoberta de fontes e revisão pendente (fixtures).")

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--db",default="dados/culinaria/culinaria.sqlite")
    p.add_argument("--out",default="relatorios_locais/fontes_fd_v1")
    p.add_argument("--self-test",action="store_true")
    a=p.parse_args()
    if a.self_test:self_test();return
    db=Path(a.db).resolve()
    root=Path(a.out);root.mkdir(parents=True,exist_ok=True)
    names=("tecnicas_revisao.csv","substituicoes_candidatas.csv","resumo.json","titulos_tecnicas.txt")
    if any((root/name).exists() for name in names):p.error("Pasta já contém revisão; usar outro --out para preservar resultados.")
    with closing(sqlite3.connect(db.as_uri()+"?mode=ro",uri=True)) as con:
        f,d,n=collect(con)
    fields_f=["url","title","payload_sha","quality_current","safety_current","training_permission_current","steps","materials","flags","quality_review","safety_review","usage_permission_review","notes"]
    fields_d=["table","url","title","payload_sha","field","position","evidence","recipe_id","ingredient_id","alternative_text","scope","quality_review","safety_review","usage_permission_review","notes"]
    write_csv(root/names[0],fields_f,f);write_csv(root/names[1],fields_d,d)
    (root/names[3]).write_text("\n".join(f"{i}. {r['title']}" for i,r in enumerate(f,1))+"\n",encoding="utf-8")
    n.update(status="PENDING_REVIEW",database_sha=hashlib.sha256(db.read_bytes()).hexdigest(),
             approved_automatically=0,notes="Pesquisa documental não exaustiva; candidatos podem não ser substituições reais.")
    (root/names[2]).write_text(json.dumps(n,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(n,ensure_ascii=False,indent=2))
    print("Revisão local:",root)
if __name__=="__main__":main()
