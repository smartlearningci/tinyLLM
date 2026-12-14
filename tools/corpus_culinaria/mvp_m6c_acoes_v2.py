#!/usr/bin/env python3
"""M6C V2: corrigir argumentos propostos sem repetir a pergunta.
Preserva o modelo e o executor V1. Não reclassifica linguagem nem aprende online.
A correção é uma escolha explícita do utilizador, só se a pedir.
"""
import argparse,json,sqlite3
from pathlib import Path
from contextlib import closing
from copy import deepcopy
import mvp_m6c_acoes_v1 as v1
from mvp_m6c_acoes_v1 import Bot,Catalog,DB_SHA,sha,ask_choice

SCALE={"doses","dobro_original","metade_original","dobro_atual","metade_atual"}
EDITABLE=SCALE|{"quantidade","disponibilidade","substituir","etapa","tecnica"}

class Session(v1.Session):
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        self._active_action=None
        self._repair_requested=False

    def confirm(self,label):
        self.show(label)
        editable=(self._active_action or {}).get("a") in EDITABLE
        hint="Confirma? [s/N/c para corrigir] " if editable else "Confirma? [s/N] "
        while True:
            value=self.read(hint).strip().casefold()
            if value in ("s","sim","1"):return True
            if value in ("","n","não","nao","0"):return False
            if editable and value=="c":
                self._repair_requested=True
                return False
            self.show("Responde s, n ou c." if editable else "Responde s ou n.")

    def cancelled(self):
        if self._repair_requested:return "cancelled"
        return self.say("Não alterei a sessão. Podes continuar ou reformular o pedido.","cancelled")

    def read_int(self,label,lo,hi):
        while True:
            value=self.read(label).strip()
            if not value:return None
            if value.isascii() and value.isdigit() and len(value)<=9:
                n=int(value)
                if lo<=n<=hi:return n
            self.show(f"Indica um número entre {lo} e {hi}, ou Enter para cancelar.")

    def repair(self,a):
        k=a["a"]
        if k in SCALE:
            n=self.read_int("Total de doses pretendido (1–12; Enter cancela): ",1,12)
            return None if n is None else {"a":"doses","n":n}
        if k=="etapa":
            n=self.read_int("Etapa pretendida (Enter cancela): ",1,len(self.recipe.get("steps") or []))
            return None if n is None else {"a":"etapa","n":n}
        if k=="tecnica":
            i=ask_choice("Qual é a técnica correta?",[(j,t["title"]) for j,t in enumerate(self.techniques)],self.read,self.show)
            return None if i is None else {"a":k,"t":i}
        if k in ("quantidade","disponibilidade","substituir"):
            i=ask_choice("Qual é o ingrediente correto?",[(x["id"],x["original"]) for x in self.ingredients],self.read,self.show)
            if i is None:return None
            if k!="disponibilidade":return {"a":k,"i":i}
            q=self.read_int("Quantidade disponível em número inteiro (Enter cancela): ",0,999999999)
            if q is None:return None
            units=["g","kg","ml","l","unidade"]
            u=ask_choice("Qual é a unidade?",[(x,x) for x in units],self.read,self.show)
            return None if u is None else {"a":k,"i":i,"q":q,"u":u}
        return None

    def execute(self,a):
        if isinstance(a,dict) and a.get("a")=="esclarecer" and v1.valid(a,self.context()):
            return self.say(v1.QUESTIONS[a["campo"]],"clarify")
        # No recursive execution. Every replacement passes the original validator
        # and requires a fresh confirmation. Cancellation leaves state unchanged.
        while True:
            self._active_action=a if isinstance(a,dict) else None
            self._repair_requested=False
            try:
                status=super().execute(a)
                requested=self._repair_requested
            finally:
                self._active_action=None
                self._repair_requested=False
            if status!="cancelled" or not requested:return status
            corrected=self.repair(a)
            if corrected is None:return self.cancelled()
            if not v1.valid(corrected,self.context()):
                return self.say("Não consegui validar a correção. Mantive a sessão.","clarify")
            if getattr(self.bot,"debug",False):
                self.show("[Correção explícita] "+json.dumps(corrected,ensure_ascii=False))
            a=corrected

def self_test():
    class Empty:
        f=[];d=[]
    r={"ingredients":["400 g de batata","2 ovos"],"servings":4,"steps":["Primeiro.","Segundo."]}
    original=deepcopy(r);out=[];answers=iter(["c","12","s","c","2","s","a","n","c","2","n"])
    s=Session(None,None,r,"Fixture",Empty(),read=lambda _:next(answers),show=out.append)
    assert s.execute({"a":"dobro_original"})=="ok" and s.current==12
    assert "1200 g de batata" in out[-1]
    assert s.execute({"a":"quantidade","i":0})=="ok" and s.focus==1 and "6 ovos" in out[-1]
    assert s.execute({"a":"doses","n":4})=="cancelled" and s.current==12
    assert s.execute({"a":"quantidade","i":0})=="cancelled" and s.focus==1
    assert s.execute({"a":"esclarecer","campo":"intencao"})=="clarify"
    assert out[-1]==v1.QUESTIONS["intencao"]
    s.read=lambda _:"s"
    assert s.execute({"a":"primeira"})=="ok" and s.step==1
    assert s.execute({"a":"seguinte"})=="ok" and s.step==2
    assert s.execute({"a":"substituir","i":0})=="unavailable"
    assert r==original
    print("[OK] Correção explícita, reconfirmação, cancelamento e estado (fixtures).")

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--model",default="modelos/m6c_abc");p.add_argument("--db",default="dados/culinaria/culinaria.sqlite")
    p.add_argument("--catalog",default=None);p.add_argument("--debug",action="store_true");p.add_argument("--self-test",action="store_true")
    a=p.parse_args()
    if a.self_test:self_test();return
    assert sha(a.db)==DB_SHA,"Base de dados diferente do piloto"
    bot=Bot(a.model,a.debug);cat=Catalog(a.db,a.catalog)
    print("M6C V2 — correção explícita de argumentos | fontes F/D revistas:",len(cat.f),len(cat.d))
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
                    elif q=="/ajuda":print("/estado /receita /ingredientes /titulo /seguinte /anterior /repetir /trocar /sair | c durante confirmação: corrigir proposta")
                    elif q in commands:s.execute(commands[q])
                    elif q:
                        try:s.handle(q)
                        except (ValueError,RuntimeError,KeyError,TypeError) as e:
                            if a.debug:print("[ERRO]",type(e).__name__,str(e))
                            print("Não consegui concluir o pedido. Podes reformular.")
        except (KeyboardInterrupt,EOFError):print("\nSessão terminada.")
if __name__=="__main__":main()
