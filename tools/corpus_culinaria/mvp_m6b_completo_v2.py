"""M6B completo V2: ensaio de seleção de argumentos com o próprio modelo.
Não altera V1, V3, checkpoints, dados ou classificação A-L.
L/E: escolha condicionada a opções reais + abstenção, prompt few-shot novo.
As probabilidades de opções NÃO são calibradas. Por defeito confirmar.
--direct: apresentação imediata experimental, apenas consultas L/E.
Sem treino de extração L/E ainda; avaliar antes de decidir próximo treino.
"""
import argparse,json,sqlite3,string
from pathlib import Path
from contextlib import closing
import competencias_m6b_v1 as c
import mvp_m6b_completo_v1 as previous

DEMO={
"L":"""Tarefa: Escolher o ingrediente pedido.
Opções:
A. arroz
B. tomate
C. Não sei / nenhuma opção
Pergunta: Quanto tomate leva?
Resposta: B

Tarefa: Escolher o ingrediente pedido.
Opções:
A. arroz
B. tomate
C. Não sei / nenhuma opção
Pergunta: Quantas maçãs leva?
Resposta: C

""",
"E":"""Tarefa: Escolher a etapa pedida.
Etapa atual: 1 de 3
Opções:
A. Etapa 1 (atual)
B. Etapa 2 (seguinte)
C. Etapa 3
D. Todas as etapas
E. Não sei / nenhuma opção
Pergunta: Qual é o próximo passo?
Resposta: B

Tarefa: Escolher a etapa pedida.
Etapa atual: nenhuma
Opções:
A. Etapa 1
B. Etapa 2
C. Etapa 3
D. Todas as etapas
E. Não sei / nenhuma opção
Pergunta: Mostra a primeira etapa.
Resposta: A

"""}
def proposal_prompt(route,q,options,context=""):
    if route not in DEMO or not 1<=len(options)<=25:return None,[]
    pairs=list(options)+[(None,"Não sei / nenhuma opção")]
    labels=list(string.ascii_uppercase[:len(pairs)])
    task="Escolher o ingrediente pedido." if route=="L" else "Escolher a etapa pedida."
    prompt=DEMO[route]+"Tarefa: "+task+"\n"+(context+"\n" if context else "")+"Opções:\n"
    prompt+="\n".join(f"{letter}. {label}" for letter,(_,label) in zip(labels,pairs))
    prompt+="\nPergunta: "+q+"\nResposta:"
    return prompt,list(zip(labels,pairs))

def predict(bot,route,q,options,context=""):
    """Read model logits for single-token choice labels, never regex on q."""
    prompt,pairs=proposal_prompt(route,q,options,context)
    if prompt is None:return None,[]
    base=bot.tok.encode(prompt,add_special_tokens=False)
    if len(base)>=512:return None,[]
    ids=[]
    for letter,_ in pairs:
        tokens=bot.tok.encode(prompt+" "+letter,add_special_tokens=False)
        if tokens[:-1]!=base or len(tokens)!=len(base)+1:return None,[]
        ids.append(tokens[-1])
    if len(set(ids))!=len(ids):return None,[]
    with bot.torch.inference_mode():
        x=bot.inputs(prompt)
        logits=bot.model(input_ids=x).logits[0,-1].float()
        rel=logits[ids].softmax(-1).tolist()
        absolute=logits.softmax(-1)[ids].tolist()
    ranked=sorted([dict(id=value,label=label,relative=rel[i],absolute=absolute[i]) for i,(_, (value,label)) in enumerate(pairs)],key=lambda r:r["relative"],reverse=True)
    return ranked[0]["id"],ranked

def confirmation(read,show):
    # Explicit UI input, not semantic interpretation of a natural question.
    value=read("Confirmas? [s/N] ").strip().casefold()
    return value in {"s","sim"}

class Session(previous.Session):
    def __init__(self,*args,direct=False,predictor=predict,**kwargs):
        super().__init__(*args,**kwargs)
        self.direct=direct
        self.predictor=predictor
    def select_parameter(self,route,q,options,context="",fallback_options=None,force_confirm_ids=()):
        try:chosen,ranking=self.predictor(self.bot,route,q,options,context)
        except (ValueError,RuntimeError) as e:
            chosen,ranking=None,[]
            if self.bot.debug:self.show("[Argumento indisponível] "+str(e))
        if self.bot.debug:
            self.show("[Argumentos M6B] "+json.dumps(ranking[:3],ensure_ascii=False))
        # Never accept a generated value that is not in the live catalog.
        valid={value:label for value,label in options}
        if chosen is not None and chosen in valid:
            self.show("Interpretei o pedido como: "+valid[chosen]+".")
            if (self.direct and chosen not in force_confirm_ids) or confirmation(self.read,self.show):return chosen
        return self.choose("Qual destas opções pretendias?",fallback_options if fallback_options is not None else options)
    def handle(self,q,route=None):
        self.last_question=q
        if route is None:
            try:route,score=self.bot.classify(q)
            except (ValueError,RuntimeError) as exc:
                if self.bot.debug:self.show("[Classificação indisponível] "+str(exc))
                self.show("Não consegui interpretar o pedido. Podes reformular ou usar /corrigir.")
                return "clarify"
            if self.bot.debug:self.show(f"[M6B] {route} | {score:.2%} (relativo)")
        r=self.recipe
        if route=="L":
            catalog=c.ingredient_catalog(r)
            opts=[(x["id"],x["name"]) for x in catalog]
            # Do not let the model choose arbitrarily between identical names.
            # Ambiguous entries remain explicit choices with original text.
            repeated=set()
            if len({label for _,label in opts})!=len(opts):
                # Disambiguate only the repeated names, preserving source wording.
                from collections import Counter
                counts=Counter(label for _,label in opts)
                repeated={x["id"] for x in catalog if counts[x["name"]]>1}
                opts=[(x["id"],x["name"] if counts[x["name"]]==1 else x["original"]+f" (entrada {x['id']+1})") for x in catalog]
            fallback=[(x["id"],x["original"]) for x in catalog]
            if not opts:
                self.show("Não tenho ingredientes confirmados.");return "unavailable"
            i=self.select_parameter("L",q,opts,fallback_options=fallback,force_confirm_ids=repeated)
            if i is None:return "cancelled"
            x=c.quantity(r,i)
            if previous.show_result(x,self.show):self.show(x["text"])
            return x["status"]
        if route=="E":
            first=c.step(r,1)
            if not previous.show_result(first,self.show):return first["status"]
            total=first["total"];current=self.step_index
            opts=[]
            for n in range(1,total+1):
                suffix=""
                if current is not None:
                    if n==current:suffix=" (atual)"
                    elif n==current+1:suffix=" (seguinte)"
                    elif n==current-1:suffix=" (anterior)"
                opts.append((n,f"Etapa {n}"+suffix))
            opts.append(("all","Todas as etapas"))
            state=f"Etapa atual: {current} de {total}" if current is not None else "Etapa atual: nenhuma"
            i=self.select_parameter("E",q,opts,state)
            if i is None:return "cancelled"
            if i=="all":
                for n in range(1,total+1):self.show(f"{n}. {c.step(r,n)['text']}")
            else:
                x=c.step(r,i)
                if previous.show_result(x,self.show):
                    self.step_index=i
                    self.show(f"Etapa {i}/{total}: {x['text']}")
                else:return x["status"]
            return "ok"
        # ABC trace formerly printed 0% for an explicit dispatch; suppress
        # only that debug line via temporary debug flag. Keep real class score above.
        if route in ("A","B","C"):
            debug=self.bot.debug
            try:
                self.bot.debug=False
                return super().handle(q,route)
            finally:self.bot.debug=debug
        action=super().handle(q,route)
        if route in ("I","J"):self.show("Se interpretei mal o pedido, podes reformular ou usar /corrigir.")
        return action

def self_test():
    class Fake:
        debug=False
        selected_route=None
        def classify(self,q):return ("L",1.)
        def evaluate(self,q,r,confirm_b=None):return {"action":"list","response":"Lista fictícia"}
    out=[]
    recipe={"ingredients":["400 g de batata","2 ovos"],"steps":["Primeiro.","Segundo."],"prep_minutes":10}
    with closing(sqlite3.connect(":memory:")) as con:
        con.execute("CREATE TABLE techniques(url,title,quality_status,safety_status,payload)")
        answers=iter(["s","n","2","s","0"])
        s=Session(Fake(),con,recipe,read=lambda _:next(answers),show=out.append,predictor=lambda *a:(0,[]))
        assert s.handle("Pergunta fictícia")=="ok" and out[-1]=="400 g de batata"
        s.predictor=lambda *a:(1,[])
        # Rejected prediction, explicit menu chooses etapa 2 (not shifted by all).
        assert s.handle("Etapa","E")=="ok" and s.step_index==2
        s.predictor=lambda *a:(1,[])
        assert s.handle("Etapa","E")=="ok" and s.step_index==1
        s.predictor=lambda *a:(None,[])
        assert s.handle("Incerto","E")=="cancelled" and s.step_index==1
        assert s.handle("Ingredientes","A")=="list" and s.bot.selected_route is None
        assert s.handle("Tempo","G")=="ok"
        assert s.handle("Pedido","J")=="unavailable"
        assert "reformular" in out[-1]
    prompt,pairs=proposal_prompt("E","Qual é o seguinte?",[(1,"Etapa 1"),(2,"Etapa 2")],"Etapa atual: 1 de 2")
    assert pairs[-1][1][0] is None and "Etapa atual: 1 de 2" in prompt
    assert proposal_prompt("L","Teste",[(i,str(i)) for i in range(26)])==(None,[])
    print("[OK] Testes de seleção, confirmação e recuperação com modelo simulado; inferência real por avaliar.")

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--self-test",action="store_true")
    p.add_argument("--debug",action="store_true")
    p.add_argument("--direct",action="store_true",help="Apresentar hipótese L/E sem confirmação (experimental)")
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
            if self.selected_route is not None:return self.selected_route,0.
            return super().classify(q)
    bot=Bot(a.model,"cpu",a.debug)
    print("MVP V2 — propostas L/E pelo modelo, sem reclassificação contextual.")
    print("Modo:", "direto experimental" if a.direct else "confirmar proposta antes de apresentar")
    print("ABC congelado; B não persiste. F/D ainda sem fontes aprovadas. /corrigir para recuperar.")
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
                s=Session(bot,con,recipe,direct=a.direct)
                print(title,"| Doses originais:",recipe.get("servings"))
                while True:
                    q=input("\nTu: ").strip()
                    if q.casefold() in ("sair","/sair"):return
                    if q.casefold() in ("trocar","/trocar"):break
                    if q=="/corrigir":s.correct()
                    elif q=="/seguinte":s.navigate(1)
                    elif q=="/anterior":s.navigate(-1)
                    elif q=="/repetir":s.navigate(0)
                    elif q=="/ajuda":print("/corrigir /seguinte /anterior /repetir /trocar /sair")
                    elif q:s.handle(q)
        except (EOFError,KeyboardInterrupt):print("\nSessão terminada.")

if __name__=="__main__":main()
