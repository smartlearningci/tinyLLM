"""M6B V4: estado explícito da sessão, sem novo treino nem regras linguísticas.
ABC original preservado; B valida na receita original e confirma total de doses.
Dobro/metade nesta versão referem-se à receita original, não à escala acumulada.
C primeiro usa o contrato original; só depois compara na vista ajustada.
L usa fator exato; F/D permanecem dependentes de fontes revistas.
"""
import argparse,json,sqlite3
from pathlib import Path
from contextlib import closing
from copy import deepcopy
from fractions import Fraction
from collections import Counter
import mvp_m6b_completo_v3 as v3
import mvp_m6b_completo_v1 as previous
import competencias_m6b_v1 as c
import ingredientes_normalizados as ix
import tools_c1 as tools
from fontes_fd_aprovadas_v1 import Catalog

def original_servings(recipe):
    value=recipe.get("servings")
    return int(value) if str(value).isdigit() and int(value)>0 else None

def target_servings(recipe,param):
    base=original_servings(recipe)
    if base is None:return None
    if param=="Dobro da receita":n=Fraction(base*2)
    elif param=="Metade da receita":n=Fraction(base,2)
    elif isinstance(param,str):
        parts=param.split()
        if len(parts)!=2 or not parts[0].isdigit() or parts[1] not in ("pessoa","pessoas"):return None
        n=Fraction(int(parts[0]))
    else:return None
    return n if 1<=n<=12 else None

def scaled_view(recipe,factor):
    """Preserve entries and source order. Never use unscaled pending lines as quantities."""
    if factor==1:return deepcopy(recipe)
    r=deepcopy(recipe)
    entries=r.get("ingredient_entries") or [{"text":t,"kind":"ingredient"} for t in r.get("ingredients",[])]
    for e in entries:
        if e.get("kind") in {"section","equipment","extraction_artifact","duplicate_heading_candidate"}:continue
        if tools.pendente(e):continue
        original=e["text"]
        try:t=tools.ajustar_linha(original,factor)
        except (ValueError,ZeroDivisionError):t=None
        if t is None:e["c1_quantity_review"]="pending"
        else:e["text"]=t
    r["ingredient_entries"]=entries
    r["ingredients"]=[e["text"] for e in entries if e.get("kind") not in {"section","equipment","extraction_artifact","duplicate_heading_candidate"}]
    return r

class State:
    def __init__(self,recipe):
        self.base=original_servings(recipe)
        self.current=Fraction(self.base) if self.base else None
        self.parameter=None
        self.ingredient_id=None
    @property
    def factor(self):return self.current/self.base if self.base else Fraction(1)
    def commit(self,recipe,param):
        n=target_servings(recipe,param)
        if n is None:return False
        self.current=n;self.parameter=param
        return True
    def label(self):
        return tools.formatar(self.current) if self.current is not None else "não indicado"

class Session(v3.Session):
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        self.state=State(self.recipe)
    def show_state(self):
        self.show(self.title)
        self.show("Doses atuais: "+self.state.label())
        self.show("Etapa atual: "+str(self.step_index if self.step_index is not None else "ainda não iniciada"))
        if self.state.ingredient_id is not None:
            rows=[x for x in c.ingredient_catalog(self.recipe) if x["id"]==self.state.ingredient_id]
            if rows:self.show("Último ingrediente consultado: "+rows[0]["name"])
    def current_list(self):
        if self.state.parameter is None or self.state.factor==1:return tools.ingredientes(self.recipe)
        return tools.escala(self.recipe,self.state.parameter)
    def full_recipe(self):
        self.show(self.title+" | Doses: "+self.state.label())
        self.show(self.current_list())
        self.show("Preparação (texto da receita original; tempos não ajustados):")
        first=c.step(self.recipe,1)
        if previous.show_result(first,self.show):
            for i in range(1,first["total"]+1):self.show(f"{i}. {c.step(self.recipe,i)['text']}")
    def trace(self,q,route,confirm_b=None):
        debug=self.bot.debug
        self.bot.selected_route=route;self.bot.debug=False
        try:return self.bot.evaluate(q,self.recipe,confirm_b=confirm_b)
        finally:self.bot.selected_route=None;self.bot.debug=debug
    def handle(self,q,route=None):
        self.last_question=q
        if route is None:
            try:route,prob=self.bot.classify(q)
            except (ValueError,RuntimeError) as e:
                if self.bot.debug:self.show(str(e))
                self.show("Não consegui interpretar o pedido. Podes reformular.");return "clarify"
            if self.bot.debug:self.show(f"[M6B] {route} | {prob:.2%} (relativo)")
        r=self.recipe
        if route=="A":
            self.show("Ingredientes para "+self.state.label()+" doses:\n"+self.current_list())
            return "list"
        if route=="B":
            def confirm(p):
                target=target_servings(r,p)
                if target is None:return False
                return self.confirm("Ajustar para "+tools.formatar(target)+" doses no total?")
            t=self.trace(q,"B",confirm)
            self.show(t["response"])
            if t["action"]=="adjust" and not t.get("error"):
                # Do not silently commit a partial or failed calculation.
                p=t.get("parameter");preview=tools.escala(r,p)
                if preview.startswith(("Ajuste parcial","Não foi possível","Não existe","Não existem","O número")):
                    self.show("Mantive as doses anteriores: "+self.state.label()+".")
                    return "partial"
                if self.state.commit(r,p):self.show("Doses atuais: "+self.state.label()+".")
            elif t["action"]=="clarify":self.show("Podes reformular ou usar /corrigir.")
            return t["action"]
        if route=="C":
            t=self.trace(q,"C")
            if t["action"]=="calculate" and self.state.factor!=1:
                import mvp_abc_integrado_v3 as abc
                # Original validation must have succeeded; never use scaling to
                # make a formerly rejected ingredient/measurement acceptable.
                response=abc.lack(scaled_view(r,self.state.factor),t["parameter"])
                self.show("Para "+self.state.label()+" doses: "+response)
                return "clarify" if response==abc.NO else "calculate"
            self.show(t["response"])
            if t["action"]=="clarify":self.show("Podes indicar a quantidade, a unidade e o ingrediente?")
            return t["action"]
        if route=="L":
            catalog=c.ingredient_catalog(r);counts=Counter(x["name"] for x in catalog)
            repeated={x["id"] for x in catalog if counts[x["name"]]>1}
            opts=[(x["id"],x["name"] if x["id"] not in repeated else x["original"]+f" (entrada {x['id']+1})") for x in catalog]
            fallback=[(x["id"],x["original"]) for x in catalog]
            i=self.select_parameter("L",q,opts,fallback_options=fallback,force_confirm_ids=repeated)
            if i is None:return "cancelled"
            x=c.quantity(r,i,self.state.factor)
            if previous.show_result(x,self.show):
                self.state.ingredient_id=i
                self.show("Para "+self.state.label()+" doses: "+x["text"])
            return x["status"]
        return super().handle(q,route)

def self_test():
    class Fake:
        debug=False;selected_route=None
        def classify(self,q):return "B",1.
        def evaluate(self,q,r,confirm_b=None):
            p="Dobro da receita"
            if confirm_b and not confirm_b(p):return {"action":"cancelled","response":"Não ajustei a receita."}
            return {"action":"adjust","parameter":p,"response":tools.escala(r,p),"error":None}
    recipe={"ingredients":["400 g de batata","2 ovos"],"servings":4,"steps":["Primeiro.","Segundo."]}
    original=deepcopy(recipe)
    assert target_servings(recipe,"Dobro da receita")==8
    assert target_servings(recipe,"Metade da receita")==2
    assert target_servings(recipe,"13 pessoas") is None
    st=State(recipe);assert st.factor==1
    assert st.commit(recipe,"Dobro da receita") and st.factor==2
    assert st.commit(recipe,"Dobro da receita") and st.factor==2
    assert st.commit(recipe,"6 pessoas") and st.factor==Fraction(3,2)
    assert scaled_view(recipe,st.factor)["ingredients"]==["600 g de batata","3 ovos"]
    assert recipe==original
    out=[];answers=iter(["sim","não"])
    s=Session(Fake(),None,recipe,catalog=Catalog("unused",None),title="Fixture",
              direct=True,predictor=lambda *a:(0,[]),read=lambda _:next(answers),show=out.append)
    assert s.handle("Ajustar","B")=="adjust" and s.state.current==8
    assert s.handle("Ingredientes","A")=="list" and "800 g de batata" in out[-1]
    assert s.handle("Batata","L")=="ok" and "800 g de batata" in out[-1] and s.state.ingredient_id==0
    assert s.handle("Ajustar novamente","B")=="cancelled" and s.state.current==8
    assert recipe==original
    new=Session(Fake(),None,recipe,catalog=Catalog("unused",None))
    assert new.state.current==4 and new.step_index is None and new.state.ingredient_id is None
    import mvp_abc_integrado_v3 as abc
    assert abc.lack(scaled_view(recipe,Fraction(2)),"Tenho 500 g de batata.")=="Não. Precisas de mais 300 g de batata."
    assert abc.lack(scaled_view(recipe,Fraction(2)),"Tenho 3 ovos.")=="Não. Precisas de mais 1 ovo."
    print("[OK] Estado, ajuste não acumulado, consulta individual, comparação e reinício (fixtures).")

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
    print("MVP V4 — estado da sessão e recuperação de diálogo.")
    print("Modo:", "direto experimental" if a.direct else "confirmar proposta antes de apresentar")
    print(f"Ajustes confirmados persistem na sessão. Técnicas disponíveis: {len(catalog.f)}; substituições: {len(catalog.d)}.")
    print("/estado /receita /titulo /corrigir /ajuda")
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
                    if q=="/estado":s.show_state()
                    elif q=="/receita":s.full_recipe()
                    elif q=="/titulo":print(s.title)
                    elif q=="/tecnicas":s.handle(q,"F")
                    elif q=="/substituicoes":s.handle(q,"D")
                    elif q=="/corrigir":s.correct()
                    elif q=="/seguinte":s.navigate(1)
                    elif q=="/anterior":s.navigate(-1)
                    elif q=="/repetir":s.navigate(0)
                    elif q=="/ajuda":print("/estado /receita /titulo /tecnicas /substituicoes /corrigir /seguinte /anterior /repetir /trocar /sair")
                    elif q:s.handle(q)
        except (EOFError,KeyboardInterrupt):print("\nSessão terminada.")

if __name__=="__main__":main()
