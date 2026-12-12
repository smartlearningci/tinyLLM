"""Compilar revisões F/D para um catálogo lateral, sem escrever na BD original.
A aprovação é declarada pelo revisor; o código verifica identidade e integridade,
não certifica a verdade, segurança ou direitos. Sem alteração do treino.
"""
import argparse,csv,hashlib,json,sqlite3
from pathlib import Path
from contextlib import closing
from collections import Counter
import competencias_m6b_v1 as c

def digest(s):return hashlib.sha256(s.encode("utf-8")).hexdigest()
def dbhash(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def read_csv(p):
    with Path(p).open(encoding="utf-8-sig",newline="") as f:return list(csv.DictReader(f,delimiter=";"))
def approved(r):
    return all(r.get(k,"").strip().casefold()=="approved" for k in ("quality_review","safety_review","usage_permission_review"))
def source(con,table,url,sha):
    if table not in ("recipes","techniques","articles"):raise ValueError("Tabela de origem inválida")
    row=con.execute(f"SELECT title,payload FROM {table} WHERE url=?",(url,)).fetchone()
    if not row or digest(row[1])!=sha:raise ValueError("Fonte alterada ou inexistente: "+url)
    return row[0],json.loads(row[1])
def compile_reviews(con,frows,drows):
    f=[];d=[];seen=set()
    for r in frows:
        if not approved(r):continue
        url=r["url"];title,p=source(con,"techniques",url,r["payload_sha"])
        if url in seen:raise ValueError("Técnica duplicada: "+url)
        seen.add(url)
        steps=p.get("steps")
        if not isinstance(steps,list) or not steps or not all(isinstance(s,str) and s.strip() for s in steps):raise ValueError("Etapas inválidas: "+url)
        # Nunca importar etapas editadas do CSV: conservar a fonte verificada.
        f.append(dict(url=url,title=title,payload_sha=r["payload_sha"]))
    seen=set()
    for r in drows:
        if not approved(r):continue
        table=r["table"];url=r["url"];_,p=source(con,table,url,r["payload_sha"])
        field=r["field"]
        if field!=("paragraphs" if table=="articles" else "steps"):raise ValueError("Campo inválido")
        pos=int(r["position"]);items=p.get(field,[])
        if not 1<=pos<=len(items) or items[pos-1]!=r["evidence"]:raise ValueError("Evidência alterada: "+url)
        if r["scope"].strip().casefold()!="recipe":raise ValueError("D exige âmbito recipe, não equivalência universal")
        rid=r["recipe_id"];i=int(r["ingredient_id"]);text=r["alternative_text"].strip()
        if table=="recipes" and rid!=url:raise ValueError("Substituição de receita diferente")
        row=con.execute("SELECT payload FROM recipes WHERE url=?",(rid,)).fetchone()
        if not row or not text:raise ValueError("Receita ou alternativa em falta")
        recipe=json.loads(row[0]);items=[x for x in c.ingredient_catalog(recipe) if x["id"]==i and not x["pending"]]
        if len(items)!=1:raise ValueError("Ingrediente inexistente ou pendente")
        key=(rid,i,text,url)
        if key in seen:raise ValueError("Alternativa duplicada")
        seen.add(key)
        d.append(dict(recipe_id=rid,ingredient_id=i,text=text,source=url,source_table=table,
            payload_sha=r["payload_sha"],recipe_sha=digest(row[0]),field=field,position=pos,
            quality_status="approved",safety_status="approved",usage_permission="approved"))
    return f,d

class Catalog:
    def __init__(self,db,path):
        self.db=Path(db);self.f=[];self.d=[]
        if path is None:return
        data=json.loads(Path(path).read_text(encoding="utf-8"))
        if data.get("schema")!=1 or data.get("database_sha")!=dbhash(db):raise ValueError("Catálogo incompatível com a base de dados")
        self.f=data["techniques"];self.d=data["substitutions"]
    def technique(self,con,url):
        records=[x for x in self.f if x["url"]==url]
        if len(records)!=1:return c.result("unavailable",message="Ainda não tenho essa técnica validada.")
        title,p=source(con,"techniques",url,records[0]["payload_sha"])
        return c.result("ok",title=title,source=url,steps=p["steps"])
    def substitutions(self,con,recipe_id):
        row=con.execute("SELECT payload FROM recipes WHERE url=?",(recipe_id,)).fetchone()
        if not row:return []
        out=[]
        for r in self.d:
            if r["recipe_id"]!=recipe_id:continue
            if r["recipe_sha"]!=digest(row[0]) or r.get("usage_permission")!="approved":raise ValueError("Registo D incompatível")
            source(con,r["source_table"],r["source"],r["payload_sha"])
            out.append(r)
        return out

def self_test():
    with closing(sqlite3.connect(":memory:")) as con:
        for t in ("recipes","techniques","articles"):
            con.execute(f"CREATE TABLE {t}(url,title,payload)")
        recipe=json.dumps({"ingredients":["400 g de batata"],"steps":["Exemplo fictício."]})
        technique=json.dumps({"steps":["Etapa fictícia."]})
        article=json.dumps({"paragraphs":["Evidência fictícia."]})
        for t,u,p in [("recipes","r",recipe),("techniques","f",technique),("articles","a",article)]:
            con.execute(f"INSERT INTO {t} VALUES(?,?,?)",(u,u,p))
        ok=dict(quality_review="approved",safety_review="approved",usage_permission_review="approved")
        f=dict(url="f",payload_sha=digest(technique),**ok)
        d=dict(table="articles",url="a",payload_sha=digest(article),field="paragraphs",position="1",evidence="Evidência fictícia.",
            scope="recipe",recipe_id="r",ingredient_id="0",alternative_text="Alternativa fictícia.",**ok)
        a,b=compile_reviews(con,[f],[d]);assert len(a)==len(b)==1
        assert compile_reviews(con,[dict(f,safety_review="")],[dict(d,quality_review="")])==([],[])
        for bad in [dict(d,evidence="alterada"),dict(d,scope="global"),dict(d,ingredient_id="99")]:
            try:compile_reviews(con,[],[bad])
            except ValueError:pass
            else:raise AssertionError("Registo inválido aceite")
        cat=Catalog("unused",None);cat.f=a;cat.d=b
        assert cat.technique(con,"f")["steps"]==["Etapa fictícia."]
        assert len(cat.substitutions(con,"r"))==1
    print("[OK] Importação lateral F/D: revisão, identidade e integridade (fixtures).")

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--db",default="dados/culinaria/culinaria.sqlite")
    p.add_argument("--review",default="relatorios_locais/fontes_fd_v1")
    p.add_argument("--out",default="relatorios_locais/fontes_fd_v1/catalogo_aprovado.json")
    p.add_argument("--self-test",action="store_true")
    a=p.parse_args()
    if a.self_test:self_test();return
    root=Path(a.review);db=Path(a.db).resolve();out=Path(a.out)
    if out.exists():p.error("Catálogo existente; escolher outro --out")
    sha=dbhash(db)
    if json.loads((root/"resumo.json").read_text())["database_sha"]!=sha:p.error("BD diferente da preparação")
    with closing(sqlite3.connect(db.as_uri()+"?mode=ro",uri=True)) as con:
        f,d=compile_reviews(con,read_csv(root/"tecnicas_revisao.csv"),read_csv(root/"substituicoes_candidatas.csv"))
    data=dict(schema=1,database_sha=sha,status="REVIEW_DECLARED",techniques=f,substitutions=d)
    out.parent.mkdir(parents=True,exist_ok=True)
    with out.open("x",encoding="utf-8") as file:json.dump(data,file,ensure_ascii=False,indent=2)
    print(json.dumps({"F":len(f),"D":len(d),"path":str(out),"status":"REVIEW_DECLARED"},ensure_ascii=False,indent=2))
if __name__=="__main__":main()
