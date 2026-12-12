"""M6B V3: integrar fontes F/D revistas, mantendo V2 e pesos intactos.
Comandos explícitos para consultar receita/título e recuperar pedidos.
Sem novas regras de classificação, sem afirmar extração autónoma F/D.
"""
import argparse,json,sqlite3
from pathlib import Path
from contextlib import closing
import mvp_m6b_completo_v2 as v2
import mvp_m6b_completo_v1 as previous
import competencias_m6b_v1 as c
import tools_c1 as tools
from fontes_fd_aprovadas_v1 import Catalog

class Session(v2.Session):
    def __init__(self,*args,catalog,title="",**kwargs):
        super().__init__(*args,**kwargs)
        self.catalog=catalog;self.title=title
    def confirm(self,label):
        # Input de confirmação explícito, não regra de interpretação culinária.
        self.show(label)
        return self.read("Sim ou não? [s/N] ").strip().casefold() in ("s","sim","1")
    def full_recipe(self):
        self.show(self.title)
        self.show("Ingredientes (doses originais):")
        self.show(tools.ingredientes(self.recipe))
        self.show("Preparação:")
        first=c.step(self.recipe,1)
        if previous.show_result(first,self.show):
            for i in range(1,first["total"]+1):self.show(f"{i}. {c.step(self.recipe,i)['text']}")
    def handle(self,q,route=None):
        self.last_question=q
        if route is None:
            try:route,prob=self.bot.classify(q)
            except (ValueError,RuntimeError) as e:
                if self.bot.debug:self.show(str(e))
                self.show("Não consegui interpretar o pedido. Podes reformular.");return "clarify"
            if self.bot.debug:self.show(f"[M6B] {route} | {prob:.2%} (relativo)")
        if route=="F":
            records=[(r["url"],r["title"]) for r in self.catalog.f]
            if not records:
                self.show("Ainda não tenho técnicas validadas. Podes consultar a preparação com /receita.")
                return "unavailable"
            url=self.choose("Que técnica pretendes consultar?",records)
            if url is None:return "cancelled"
            x=self.catalog.technique(self.con,url)
            if previous.show_result(x,self.show):
                self.show(x["title"])
                for i,s in enumerate(x["steps"],1):self.show(f"{i}. {s}")
                self.show("Fonte: "+x["source"])
            return x["status"]
        if route=="D":
            records=self.catalog.substitutions(self.con,self.recipe.get("verified_recipe_id",""))
            if not records:
                self.show("Não tenho substituições confirmadas para esta receita. Posso mostrar os ingredientes originais.")
                return "unavailable"
            ids={r["ingredient_id"] for r in records}
            i=self.choose("Para qual destes ingredientes queres consultar alternativas?",
                [(x["id"],x["original"]) for x in c.ingredient_catalog(self.recipe) if x["id"] in ids])
            if i is None:return "cancelled"
            x=c.substitution(self.recipe,i,records)
            if previous.show_result(x,self.show):
                for a in x["alternatives"]:self.show(a["text"]+" — "+a["source"])
            return x["status"]
        return super().handle(q,route)

def self_test():
    class Fake:
        debug=False
        selected_route=None
        def classify(self,q):return "F",1.
    class FakeCatalog:
        f=[{"url":"f","title":"Técnica fictícia"}]
        def technique(self,con,url):return {"status":"ok","title":"Técnica fictícia","steps":["Passo fictício."],"source":url}
        def substitutions(self,con,rid):return [{"recipe_id":rid,"ingredient_id":0,"quality_status":"approved","safety_status":"approved","text":"Alternativa fictícia","source":"a"}]
    out=[];answers=iter(["1","1","sim","não"])
    r=dict(verified_recipe_id="r",ingredients=["400 g de batata"],steps=["Primeira etapa."])
    s=Session(Fake(),None,r,catalog=FakeCatalog(),title="Receita fictícia",read=lambda _:next(answers),show=out.append)
    assert s.handle("Técnica")=="ok" and out[-1]=="Fonte: f"
    assert s.handle("Alternativa","D")=="ok" and out[-1]=="Alternativa fictícia — a"
    assert s.confirm("Confirma?") and not s.confirm("Confirma?")
    s.full_recipe();assert out[-1]=="1. Primeira etapa."
    print("[OK] Integração F/D e comandos de recuperação (fixtures).")

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--self-test",action="store_true")
    p.add_argument("--debug",action="store_true")
    p.add_argument("--direct",action="store_true",help="Apresentar hipótese L/E sem confirmação (experimental)")
    p.add_argument("--model",default="modelos/m6b_abc")
    p.add_argument("--db",default="dados/culinaria/culinaria.sqlite")
    p.add_argument("--catalog",default=None,help="Catálogo local F/D revisto")
    a=p.parse_args()
    if a.self_test:self_test();return
    import mvp_abc_m6b_regressao_v1 as v1
    a.benchmark=False
    v1.preflight(a)
    class Bot(v1.Assistant):
        selected_route=None
        def classify(self,q):
            if self.selected_route is not None:return self.selected_route,0.
            return super().classify(q)
    catalog=Catalog(a.db,a.catalog)
    bot=Bot(a.model,"cpu",a.debug)
    print("MVP V3 — catálogo F/D revisto e recuperação de consulta.")
    print("Modo:", "direto experimental" if a.direct else "confirmar proposta antes de apresentar")
    print(f"ABC congelado; B não persiste. Técnicas disponíveis: {len(catalog.f)}; substituições: {len(catalog.d)}.")
    print("/receita /titulo /tecnicas /substituicoes /corrigir /ajuda")
    with closing(sqlite3.connect(Path(a.db).resolve().as_uri()+"?mode=ro",uri=True)) as con:
        try:
            while True:
                q=input("\nPesquisar receita (ou sair): ").strip()
                if q.casefold() in ("sair","/sair"):return
                if not q:continue
                rows=con.execute("SELECT url,title,payload FROM recipes WHERE instr(lower(title),lower(?))>0 ORDER BY title LIMIT 30",(q,)).fetchall()
                selected=previous.ask_choice("Escolhe a receita:",[(i,title) for i,(_,title,_) in enumerate(rows)])
                if selected is None:continue
                url,title,payload=rows[selected];recipe=json.loads(payload)
                recipe["verified_recipe_id"]=url
                s=Session(bot,con,recipe,direct=a.direct,catalog=catalog,title=title)
                print(title,"| Doses originais:",recipe.get("servings"))
                while True:
                    q=input("\nTu: ").strip()
                    if q.casefold() in ("sair","/sair"):return
                    if q.casefold() in ("trocar","/trocar"):break
                    if q=="/receita":s.full_recipe()
                    elif q=="/titulo":print(s.title)
                    elif q=="/tecnicas":s.handle(q,"F")
                    elif q=="/substituicoes":s.handle(q,"D")
                    elif q=="/corrigir":s.correct()
                    elif q=="/seguinte":s.navigate(1)
                    elif q=="/anterior":s.navigate(-1)
                    elif q=="/repetir":s.navigate(0)
                    elif q=="/ajuda":print("/receita /titulo /tecnicas /substituicoes /corrigir /seguinte /anterior /repetir /trocar /sair")
                    elif q:s.handle(q)
        except (EOFError,KeyboardInterrupt):print("\nSessão terminada.")

if __name__=="__main__":main()
