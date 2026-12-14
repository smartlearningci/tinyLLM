#!/usr/bin/env python3
"""M6C experimental: JSON learned actions -> validated tools -> local session.
No linguistic routing rules, no automatic reclassification, no fabricated F/D.
Confirm extracted arguments and dose changes; rejection returns to conversation.
"""
import argparse,json,hashlib,sqlite3
from pathlib import Path
from fractions import Fraction
from copy import deepcopy
from contextlib import closing
import preparar_m6c_acoes_v1 as contract
import competencias_m6b_v1 as c
import tools_c1 as tools
import ingredientes_normalizados as ix
import experimentar_c_massivo_v3 as c3
from fontes_fd_aprovadas_v1 import Catalog
from mvp_m6b_completo_v1 import ask_choice
from mvp_m6b_completo_v4 import scaled_view, original_servings

MODEL_SHA="9ab651749dcd452b676d77e7ce7a28da0cb72642a4aef2bd469f7359b9d2adee"
TOKEN_SHA="e7da31235ce7a28f52d45797ed68fd453072b904ab6d755844f50fe9cdfb550b"
DB_SHA="d17a5b52d2fe306bac992b1b156532954775e7694df8cfe56d118d2377c03dde"
QUESTIONS={"intencao":"Podes reformular o que pretendes fazer?",
"ingrediente":"A que ingrediente te referes?","quantidade":"Que quantidade tens disponível?",
"unidade":"Em que unidade estás a medir?","etapa":"A que etapa te referes?",
"tecnica":"Que técnica pretendes consultar?","doses":"Para quantas pessoas?"}
def sha(p):
    h=hashlib.sha256()
    with Path(p).open("rb") as f:
        for b in iter(lambda:f.read(1024*1024),b""):h.update(b)
    return h.hexdigest()
def parse(s):
    def unique(pairs):
        d={}
        for k,v in pairs:
            if k in d:raise ValueError("Chave repetida")
            d[k]=v
        return d
    def bad(s):raise ValueError(s)
    try:return json.loads(s,object_pairs_hook=unique,parse_constant=bad)
    except (ValueError,TypeError):return None
def valid(a,ctx):
    try:
        return isinstance(a,dict) and isinstance(a.get("a"),str) and contract.valid(a,ctx)
    except (TypeError,ValueError,KeyError):return False
def json_number(v):
    if v is None:return None
    return int(v) if v.denominator==1 else float(v)
def scaled_list(recipe,factor):
    if factor==1:return tools.ingredientes(recipe)
    # Exact rational factor, from original data. No double rounding.
    proxy={**recipe,"servings":factor.denominator}
    return tools.escala(proxy,str(factor.numerator)+" pessoas")
def comparison(recipe,factor,i,q,u):
    original=ix.index_recipe(recipe)
    hits=[x for x in original if x["index"]==i]
    if len(hits)!=1:return None
    x=hits[0];name=x["name"]
    # Preserve the selected local entry, don't silently sum duplicate aliases.
    if not name or x["pending"] or sum(name in e["aliases"] for e in original)!=1:return None
    if u=="unidade":
        if x["unit"] is not None:return None
        p=f"Tenho {q} {name}."
    else:p=f"Tenho {q} {u} de {name}."
    if c3.falta(recipe,p) in (c3.REFUSAL,c3.AMBIGUOUS):return None
    view=scaled_view(recipe,factor)
    # Scaled view preserves original entry indices. Verify selected alias again.
    matches=[e for e in ix.index_recipe(view) if name in e["aliases"]]
    if len(matches)!=1 or matches[0]["index"]!=i or matches[0]["pending"]:return None
    answer=c3.falta(view,p)
    if answer in (c3.REFUSAL,c3.AMBIGUOUS):return None
    return answer

class Bot:
    def __init__(self,path,debug=False):
        import torch
        from transformers import AutoTokenizer,AutoModelForCausalLM
        self.torch=torch;self.debug=debug
        root=Path(path)
        assert sha(root/"model.safetensors")==MODEL_SHA,"Pesos M6C diferentes"
        assert sha(root/"tokenizer.json")==TOKEN_SHA,"Tokenizer diferente"
        self.tok=AutoTokenizer.from_pretrained(root,local_files_only=True)
        self.model=AutoModelForCausalLM.from_pretrained(root,local_files_only=True).to("cpu").eval()
        assert len(self.tok)==8000 and sum(p.numel() for p in self.model.parameters())==51294720
        print("[OK] M6C verificado | 51 294 720 parâmetros | CPU")
    def predict(self,ctx,q):
        p=contract.prompt(ctx,q)
        ids=self.tok.encode(p,add_special_tokens=False)
        if len(ids)+128>512:return None,"contexto_longo"
        x=self.torch.tensor([ids])
        eos=self.tok.eos_token_id
        with self.torch.inference_mode():
            g=self.model.generate(input_ids=x,attention_mask=self.torch.ones_like(x),max_new_tokens=128,
                do_sample=False,pad_token_id=eos,eos_token_id=eos,use_cache=True)
        out=g[0,len(ids):].tolist()
        ended=eos in out
        text=self.tok.decode(out[:out.index(eos)] if ended else out,skip_special_tokens=True).strip()
        if self.debug:print("[M6C]",text,"| EOS:",ended,"| contexto:",len(ids))
        return (parse(text),text) if ended else (None,"sem_eos")

class Session:
    def __init__(self,bot,con,recipe,title,catalog,read=input,show=print):
        self.bot=bot;self.con=con;self.recipe=recipe;self.title=title;self.catalog=catalog
        self.read=read;self.show=show
        self.base=original_servings(recipe)
        self.current=Fraction(self.base) if self.base else None
        self.step=None;self.focus=None
        self.ingredients=c.ingredient_catalog(recipe)
        self.techniques=list(catalog.f)
    @property
    def factor(self):return self.current/self.base if self.base else Fraction(1)
    def dose_label(self):return tools.formatar(self.current) if self.current is not None else "não indicado"
    def context(self):
        # Same key order and neutral title as action training.
        return {"receita":"Receita selecionada","doses_originais":self.base,
            "doses_atuais":json_number(self.current),"etapas":len(self.recipe.get("steps") or []),
            "etapa":self.step,"ingredientes":[{"id":x["id"],"nome":x["name"]} for x in self.ingredients],
            "foco":self.focus,"tecnicas":[{"id":i,"nome":x["title"]} for i,x in enumerate(self.techniques)]}
    def say(self,text,status="ok"):self.show(text);return status
    def confirm(self,label):
        self.show(label)
        return self.read("Confirma? [s/N] ").strip().casefold() in ("s","sim","1")
    def cancelled(self):
        return self.say("Não alterei a sessão. Podes fazer novamente o pedido com mais detalhe.","cancelled")
    def state(self):
        self.show(self.title+" | Doses atuais: "+self.dose_label())
        self.show("Etapa atual: "+str(self.step if self.step is not None else "não iniciada"))
        item=next((x for x in self.ingredients if x["id"]==self.focus),None)
        if item:self.show("Ingrediente em foco: "+item["name"])
    def show_list(self):
        return self.say("Ingredientes | doses: "+self.dose_label()+"\n"+scaled_list(self.recipe,self.factor))
    def show_steps(self):
        first=c.step(self.recipe,1)
        if first["status"]!="ok":return self.say(first["message"],first["status"])
        self.show("Preparação original (tempos e temperaturas não recalculados):")
        for i in range(1,first["total"]+1):self.show(f"{i}. {c.step(self.recipe,i)['text']}")
        return "ok"
    def handle(self,q):
        a,raw=self.bot.predict(self.context(),q)
        if not valid(a,self.context()):
            if raw=="contexto_longo":return self.say("O contexto é demasiado longo para o modelo. Podes usar /receita ou /ingredientes.","clarify")
            return self.say("Não consegui interpretar o pedido com segurança. Podes reformular?","clarify")
        return self.execute(a)
    def execute(self,a):
        if not valid(a,self.context()):return self.say("Falta informação para executar esse pedido.","clarify")
        k=a["a"];r=self.recipe
        if k=="lista":return self.show_list()
        if k=="titulo":return self.say(self.title)
        if k=="receita":
            self.show(self.title);self.show_list();return self.show_steps()
        if k in ("doses","dobro_original","metade_original","dobro_atual","metade_atual"):
            if self.base is None:return self.say("Não tenho as doses originais confirmadas.","unavailable")
            if k=="doses":target=Fraction(a["n"])
            else:
                origin=Fraction(self.base) if k.endswith("_original") else self.current
                target=origin*(2 if k.startswith("dobro") else Fraction(1,2))
            if not 1<=target<=12:return self.say("Nesta versão só consigo ajustar entre 1 e 12 doses.","limit")
            if not self.confirm("Ajustar de "+self.dose_label()+" para "+tools.formatar(target)+" doses?"):return self.cancelled()
            text=scaled_list(r,target/self.base)
            if text.startswith(("Ajuste parcial","Não foi possível","Não existe","Não existem","O número")):
                self.show(text);return self.say("Mantive as doses anteriores: "+self.dose_label()+".","partial")
            self.current=target
            return self.show_list()
        if k in ("quantidade","disponibilidade","substituir"):
            i=a["i"];item=next(x for x in self.ingredients if x["id"]==i)
            if k=="disponibilidade":
                unit="unidades" if a["u"]=="unidade" else a["u"]
                label=f"Confirmas que tens {a['q']} {unit} de {item['name']}? (entrada: {item['original']})"
            else:label=("Consultar quantidade de " if k=="quantidade" else "Consultar substituição de ")+item["original"]+"?"
            if not self.confirm(label):return self.cancelled()
            if k=="quantidade":
                x=c.quantity(r,i,self.factor)
                if x["status"]!="ok":return self.say(x["message"],x["status"])
                self.focus=i
                return self.say("Para "+self.dose_label()+" doses: "+x["text"])
            if k=="disponibilidade":
                answer=comparison(r,self.factor,i,a["q"],a["u"])
                if answer is None:return self.say("Não tenho uma quantidade comparável confirmada para esse ingrediente.","unavailable")
                self.focus=i
                return self.say("Para "+self.dose_label()+" doses: "+answer)
            records=self.catalog.substitutions(self.con,r.get("verified_recipe_id","")) if self.catalog.d else []
            x=c.substitution(r,i,records)
            if x["status"]!="ok":return self.say(x["message"],x["status"])
            self.focus=i
            for alt in x["alternatives"]:self.show(alt["text"]+" — "+alt["source"])
            return "ok"
        if k=="etapas":return self.show_steps()
        if k in ("etapa","primeira","seguinte","anterior","repetir"):
            if k=="etapa":
                n=a["n"]
                if not self.confirm(f"Consultar etapa {n}?"):return self.cancelled()
            elif k=="primeira":n=1
            else:n=self.step+{"seguinte":1,"anterior":-1,"repetir":0}[k]
            x=c.step(r,n)
            if x["status"]!="ok":return self.say("Não há outra etapa nessa direção." if x["status"]=="clarify" else x["message"],x["status"])
            self.step=n;return self.say(f"Etapa {n}/{x['total']}: {x['text']}")
        if k=="tempo":
            x=c.times(r,{"preparacao":"prep","cozedura":"cook","total":"total","todos":"all"}[a["tipo"]])
            if x["status"]!="ok":return self.say(x["message"],x["status"])
            labels={"prep":"Preparação","cook":"Cozedura","total":"Total"}
            for t,v in x["minutes"].items():self.show(f"{labels[t]}: {v} min")
            for t in x["missing"]:self.show(labels[t]+": não indicado")
            return "ok"
        if k=="temperatura":
            x=c.temperatures(r)
            if x["status"]!="ok":return self.say(x["message"],x["status"])
            for e in x["evidence"]:self.show(f"Etapa {e['step']}: {e['text']}")
            return "ok"
        if k=="tecnica":
            item=self.techniques[a["t"]]
            if not self.confirm("Consultar técnica "+item["title"]+"?"):return self.cancelled()
            x=self.catalog.technique(self.con,item["url"])
            if x["status"]!="ok":return self.say(x["message"],x["status"])
            self.show(x["title"])
            for n,s in enumerate(x["steps"],1):self.show(f"{n}. {s}")
            return self.say("Fonte: "+x["source"])
        if k=="esclarecer":return self.say(QUESTIONS[a["campo"]]+" Podes reformular o pedido completo.","clarify")
        if k=="fora":return self.say("Posso ajudar-te com a preparação da receita.","unavailable")
        return self.say("Ainda não consigo executar esse pedido. Podes consultar a receita e os ingredientes.","unavailable")

def self_test():
    class FakeCatalog:
        f=[{"title":"Técnica de teste","url":"f"}];d=[]
        def technique(self,con,url):return {"status":"ok","title":"Técnica de teste","steps":["Passo fictício."],"source":"f"}
    r=dict(ingredients=["400 g de batata","2 ovos"],servings=4,steps=["Etapa fictícia a 180 °C.","Segunda etapa."],
        prep_minutes=10,cook_minutes=20,total_minutes=30,verified_recipe_id="fixture")
    original=deepcopy(r);out=[];answers=["s"]*20
    s=Session(None,None,r,"Fixture",FakeCatalog(),read=lambda _:answers.pop(0),show=out.append)
    assert s.execute({"a":"lista"})=="ok"
    assert s.execute({"a":"receita"})=="ok"
    assert s.execute({"a":"titulo"})=="ok"
    assert s.execute({"a":"doses","n":6})=="ok" and s.current==6
    assert s.execute({"a":"dobro_atual"})=="ok" and s.current==12
    assert s.execute({"a":"dobro_atual"})=="limit" and s.current==12
    assert s.execute({"a":"metade_atual"})=="ok" and s.current==6
    assert s.execute({"a":"dobro_original"})=="ok" and s.current==8
    assert s.execute({"a":"metade_original"})=="ok" and s.current==2
    assert s.execute({"a":"quantidade","i":0})=="ok" and s.focus==0 and "200 g de batata" in out[-1]
    assert s.execute({"a":"disponibilidade","i":0,"q":100,"u":"g"})=="ok" and "100 g" in out[-1]
    assert s.execute({"a":"substituir","i":0})=="unavailable"
    assert s.execute({"a":"seguinte"})=="clarify"
    assert s.execute({"a":"primeira"})=="ok" and s.step==1
    assert s.execute({"a":"seguinte"})=="ok" and s.step==2
    assert s.execute({"a":"repetir"})=="ok" and s.step==2
    assert s.execute({"a":"anterior"})=="ok" and s.step==1
    assert s.execute({"a":"etapa","n":2})=="ok" and s.step==2
    assert s.execute({"a":"etapas"})=="ok"
    assert s.execute({"a":"tempo","tipo":"todos"})=="ok"
    assert s.execute({"a":"temperatura"})=="ok"
    assert s.execute({"a":"tecnica","t":0})=="ok"
    assert s.execute({"a":"esclarecer","campo":"ingrediente"})=="clarify"
    assert s.execute({"a":"fora"})=="unavailable"
    assert s.execute({"a":"indisponivel"})=="unavailable"
    assert s.execute({"a":"quantidade","i":99})=="clarify"
    s.read=lambda _:"n";assert s.execute({"a":"doses","n":4})=="cancelled" and s.current==2
    assert r==original and parse('{"a":"lista","a":"receita"}') is None
    print("[OK] 23 ações, limites, estado e cancelamento (fixtures; não inferência)")
def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--model",default="modelos/m6c_abc");p.add_argument("--db",default="dados/culinaria/culinaria.sqlite")
    p.add_argument("--catalog",default=None);p.add_argument("--debug",action="store_true");p.add_argument("--self-test",action="store_true")
    a=p.parse_args()
    if a.self_test:self_test();return
    assert sha(a.db)==DB_SHA,"Base de dados diferente do piloto"
    bot=Bot(a.model,a.debug);cat=Catalog(a.db,a.catalog)
    print("M6C — ações estruturadas | confirmações de argumentos | fontes F/D revistas:",len(cat.f),len(cat.d))
    commands={"/receita":{"a":"receita"},"/ingredientes":{"a":"lista"},"/titulo":{"a":"titulo"},
        "/seguinte":{"a":"seguinte"},"/anterior":{"a":"anterior"},"/repetir":{"a":"repetir"}}
    with closing(sqlite3.connect(Path(a.db).resolve().as_uri()+"?mode=ro",uri=True)) as con:
        try:
            while True:
                q=input("\nPesquisar receita (ou sair): ").strip()
                if q.casefold() in ("sair","/sair"):return
                if not q:continue
                rows=con.execute("SELECT url,title,payload FROM recipes WHERE instr(lower(title),lower(?))>0 ORDER BY title LIMIT 30",(q,)).fetchall()
                i=ask_choice("Escolhe a receita:",[(j,t) for j,(_,t,_) in enumerate(rows)])
                if i is None:continue
                url,title,payload=rows[i];r=json.loads(payload);r["verified_recipe_id"]=url
                s=Session(bot,con,r,title,cat);s.state()
                while True:
                    q=input("\nTu: ").strip()
                    if q.casefold() in ("sair","/sair"):return
                    if q.casefold() in ("trocar","/trocar"):break
                    if q=="/estado":s.state()
                    elif q=="/ajuda":print("/estado /receita /ingredientes /titulo /seguinte /anterior /repetir /trocar /sair")
                    elif q in commands:s.execute(commands[q])
                    elif q:
                        try:s.handle(q)
                        except (ValueError,RuntimeError,KeyError,TypeError) as e:
                            if a.debug:print("[ERRO]",type(e).__name__,str(e))
                            print("Não consegui concluir o pedido. Podes reformular.")
        except (KeyboardInterrupt,EOFError):print("\nSessão terminada.")
if __name__=="__main__":main()
