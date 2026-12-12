"""MVP de cobertura M6B, experimental, sem reclassificação por palavras-chave.
ABC reutiliza o motor V3 congelado. Novos argumentos via escolhas explícitas.
Não há treino novo nem promessa de extração autónoma L/E/G/H/F/D.
F/D consultam somente fontes aprovadas. Sem gravação automática de conversas.
"""
import argparse,json,sqlite3
from pathlib import Path
from contextlib import closing
from fractions import Fraction
import competencias_m6b_v1 as c
import tools_c1 as tools

LABELS={
"A":"Lista de ingredientes","B":"Ajustar doses","C":"Verificar quantidade disponível",
"D":"Substituição de ingrediente","E":"Etapas da receita","F":"Técnicas culinárias",
"G":"Tempos","H":"Temperaturas","I":"Fora do âmbito","J":"Pedido não suportado",
"K":"Pedido a esclarecer","L":"Quantidade individual"}
RECOVERY=[(k,LABELS[k]) for k in "ABCLEGHFD"]

def ask_choice(question,options,read=input,show=print):
    """Protocolo explícito de interface, não classificação de linguagem."""
    if not options:
        show("Não tenho opções confirmadas.");return None
    show(question)
    for i,(_,label) in enumerate(options,1):show(f"  {i}. {label}")
    show("  0. Cancelar / voltar à conversa")
    while True:
        value=read("> ").strip()
        try:n=int(value)
        except ValueError:
            show("Escolhe um número ou 0 para voltar.");continue
        if n==0:return None
        if 1<=n<=len(options):return options[n-1][0]
        show("Escolhe um número da lista.")

def show_result(r,show=print):
    if r["status"]!="ok":show(r["message"]);return False
    return True

class Session:
    def __init__(self,bot,con,recipe,substitutions=(),read=input,show=print):
        self.bot=bot;self.con=con;self.recipe=recipe
        self.substitutions=substitutions;self.read=read;self.show=show
        self.step_index=None
        self.last_question=None
    def choose(self,q,options):return ask_choice(q,options,self.read,self.show)
    def confirm(self,label):return self.choose(label,[(True,"Sim"),(False,"Não")]) is True
    def ingredient(self,question):
        return self.choose(question,[(x["id"],x["original"]) for x in c.ingredient_catalog(self.recipe)])
    def handle(self,q,route=None):
        self.last_question=q
        if route is None:
            route,score=self.bot.classify(q)
            if self.bot.debug:self.show(f"[M6B] {route} | {score:.2%} (relativo)")
        r=self.recipe
        if route in "ABC":
            # Use only the model's route or the user's explicit correction.
            # Existing ABC extraction and checks remain unchanged.
            self.bot.selected_route=route
            try:
                trace=self.bot.evaluate(q,r,confirm_b=lambda p:self.confirm(f"Confirmas o ajuste: {p}?"))
            finally:self.bot.selected_route=None
            self.show(trace["response"])
            if trace["action"]=="adjust":
                self.show("Este ajuste é apenas uma consulta. As doses originais mantêm-se nas perguntas seguintes.")
            if trace["action"]=="clarify":
                self.show("Podes reformular a pergunta ou usar /corrigir.")
            return trace["action"]
        if route=="L":
            i=self.ingredient("Qual é o ingrediente cuja quantidade queres consultar?")
            if i is None:return "cancelled"
            x=c.quantity(r,i)
            if show_result(x,self.show):self.show(x["text"])
            return x["status"]
        if route=="E":
            first=c.step(r,1)
            if not show_result(first,self.show):return first["status"]
            options=[(i,f"Etapa {i}") for i in range(1,first["total"]+1)]
            i=self.choose("Que etapa pretendes consultar?",[("all","Todas as etapas")]+options)
            if i is None:return "cancelled"
            if i=="all":
                for n in range(1,first["total"]+1):
                    self.show(f"{n}. {c.step(r,n)['text']}")
            else:
                self.step_index=i
                self.show(f"Etapa {i}/{first['total']}: {c.step(r,i)['text']}")
                self.show("Usa /seguinte, /anterior ou /repetir para navegar.")
            return "ok"
        if route=="G":
            x=c.times(r)
            labels={"prep":"Preparação","cook":"Cozedura","total":"Total"}
            if show_result(x,self.show):
                for k,v in x["minutes"].items():self.show(f"{labels[k]}: {v} min")
                for k in x["missing"]:self.show(f"{labels[k]}: não indicado")
            return x["status"]
        if route=="H":
            x=c.temperatures(r)
            if show_result(x,self.show):
                for e in x["evidence"]:self.show(f"Etapa {e['step']}: {e['text']}")
            return x["status"]
        if route=="F":
            records=self.con.execute("SELECT url,title FROM techniques WHERE quality_status='approved' AND safety_status='approved' ORDER BY title").fetchall()
            if not records:
                self.show("Ainda não tenho técnicas validadas. Posso mostrar as etapas da receita selecionada.")
                return "unavailable"
            u=self.choose("Que técnica pretendes consultar?",records)
            if u is None:return "cancelled"
            x=c.technique(self.con,u)
            if show_result(x,self.show):
                self.show(x["title"])
                for i,s in enumerate(x["steps"],1):self.show(f"{i}. {s}")
                self.show("Fonte: "+x["source"])
            return x["status"]
        if route=="D":
            if not self.substitutions:
                self.show("Ainda não tenho substituições confirmadas. Posso consultar os ingredientes da receita.")
                return "unavailable"
            i=self.ingredient("Que ingrediente pretendes substituir?")
            if i is None:return "cancelled"
            x=c.substitution(r,i,self.substitutions)
            if show_result(x,self.show):
                for item in x["alternatives"]:self.show(item["text"]+" — "+item["source"])
            return x["status"]
        if route=="I":self.show("Posso ajudar-te com receitas e preparação de alimentos.")
        elif route=="J":self.show("Ainda não consigo executar esse pedido. Podes pedir informações sobre a receita.")
        else:self.show("Não percebi bem o pedido. Podes reformular ou usar /corrigir para escolher o que pretendes.")
        return "clarify" if route=="K" else "unavailable"
    def navigate(self,delta):
        if self.step_index is None:
            self.show("Escolhe primeiro uma etapa da receita.");return
        n=self.step_index+delta
        x=c.step(self.recipe,n)
        if x["status"]=="ok":
            self.step_index=n;self.show(f"Etapa {n}/{x['total']}: {x['text']}")
        else:self.show("Não existe outra etapa nessa direção." if x["status"]=="clarify" else x["message"])
    def correct(self):
        route=self.choose("O que querias pedir?",RECOVERY)
        if route is None:return
        # Preserve the original wording, not the selection label.
        q=self.last_question
        if not q:q=self.read("Escreve o teu pedido: ").strip()
        if q:self.handle(q,route)

def self_test():
    class Fake:
        debug=False
        selected_route=None
        def classify(self,q):return ("L",1.)
        def evaluate(self,q,r,confirm_b=None):return {"action":"list","response":"Lista fictícia"}
    out=[];answers=iter(["1","2","0"])
    recipe={"ingredients":["400 g de batata","2 ovos"],"steps":["Primeiro.","Segundo."],"prep_minutes":10}
    with closing(sqlite3.connect(":memory:")) as con:
        con.execute("CREATE TABLE techniques(url,title,quality_status,safety_status,payload)")
        s=Session(Fake(),con,recipe,read=lambda _:next(answers),show=out.append)
        assert s.handle("Pergunta fictícia")=="ok" and out[-1]=="400 g de batata"
        s.navigate(1);assert s.step_index is None
        assert s.handle("Etapa","E")=="ok" and s.step_index==1
        s.navigate(1);assert s.step_index==2
        s.navigate(1);assert s.step_index==2
        assert s.handle("Tempo","G")=="ok"
        assert s.handle("Temperatura","H")=="unavailable"
        assert s.handle("Técnica","F")=="unavailable"
        assert s.handle("Troca","D")=="unavailable"
        assert s.handle("?","K")=="clarify"
        assert s.handle("Ingredientes","A")=="list" and s.bot.selected_route is None
        s.correct() # cancel selection
    print("[OK] Sessão e recuperação: contratos sintéticos; não inferência real.")

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--self-test",action="store_true")
    p.add_argument("--debug",action="store_true")
    p.add_argument("--model",default="modelos/m6b_abc")
    p.add_argument("--db",default="dados/culinaria/culinaria.sqlite")
    a=p.parse_args()
    if a.self_test:self_test();return
    import mvp_abc_m6b_regressao_v1 as v1
    a.benchmark=False
    v1.preflight(a)
    class Bot(v1.Assistant):
        selected_route=None
        def classify(self,q):
            if self.selected_route is not None:
                # The explicit menu selection is not model confidence.
                return self.selected_route,0.
            return super().classify(q)
    bot=Bot(a.model,"cpu",a.debug)
    print("MVP experimental — M6B sem reclassificação contextual. /corrigir permite escolher a intenção.")
    print("L/E usam opções explícitas; G/H consultam fontes; F/D dependem de conhecimento aprovado.")
    print("Os ajustes B não persistem; ainda não há extração autónoma de todos os argumentos.")
    with closing(sqlite3.connect(Path(a.db).resolve().as_uri()+"?mode=ro",uri=True)) as con:
        try:
            while True:
                q=input("\nPesquisar receita (ou /sair): ").strip()
                if q=="/sair":return
                if not q:continue
                rows=con.execute("SELECT url,title,payload FROM recipes WHERE instr(lower(title),lower(?))>0 ORDER BY title LIMIT 30",(q,)).fetchall()
                selected=ask_choice("Escolhe a receita:",[(i,title) for i,(_,title,_) in enumerate(rows)])
                if selected is None:continue
                url,title,payload=rows[selected];recipe=json.loads(payload)
                recipe["verified_recipe_id"]=url
                s=Session(bot,con,recipe)
                print(title,"| Doses originais:",recipe.get("servings"))
                while True:
                    q=input("\nTu: ").strip()
                    if q=="/sair":return
                    if q=="/trocar":break
                    if q=="/corrigir":s.correct()
                    elif q=="/seguinte":s.navigate(1)
                    elif q=="/anterior":s.navigate(-1)
                    elif q=="/repetir":s.navigate(0)
                    elif q=="/ajuda":print("/corrigir /seguinte /anterior /repetir /trocar /sair")
                    elif q:s.handle(q)
        except (EOFError,KeyboardInterrupt):print("\nSessão terminada.")

if __name__=="__main__":main()
