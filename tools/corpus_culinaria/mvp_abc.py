"""MVP ABC local. Apenas receitas selecionadas; não altera a base de dados."""
import argparse
import json
import re
import sqlite3
import time
from pathlib import Path
from fractions import Fraction
from contextlib import closing
import tools_c1 as tools
import ingredientes_normalizados as ingredient_index

MAX_PEOPLE = 12  # limite doméstico provisório
REFUSE = "Nesta versão só posso ajustar receitas para 1 a 12 pessoas."

NUM_WORDS = {"zero":0,"um":1,"uma":1,"dois":2,"duas":2,"três":3,"tres":3,"quatro":4,"cinco":5,"seis":6,"sete":7,"oito":8,"nove":9,"dez":10,"onze":11,"doze":12,"treze":13,"catorze":14,"quatorze":14,"quinze":15,"dezasseis":16,"dezassete":17,"dezoito":18,"dezanove":19,"vinte":20,"trinta":30,"quarenta":40,"cinquenta":50,"sessenta":60,"setenta":70,"oitenta":80,"noventa":90,"cem":100,"cento":100,"mil":1000}
UNITS = {"grama":"g","gramas":"g","quilograma":"kg","quilogramas":"kg","quilo":"kg","quilos":"kg","mililitro":"ml","mililitros":"ml","litro":"l","litros":"l"}
def normalizar_pedido(question):
    q=question.casefold()
    # Converter apenas um numeral simples junto de unidade explícita.
    words=r"\b(?:"+"|".join(NUM_WORDS)+r")\b"
    pattern=r"\b("+"|".join(NUM_WORDS)+r")\s+(?=(?:pessoas?|"+ "|".join(UNITS)+r"|kg|g|ml|l|ovos?)\b)"
    if len(re.findall(words,q))==1 and not re.search(r"\d|[-−+]\s*\w",q):
        q=re.sub(pattern,lambda m:str(NUM_WORDS[m[1]])+" ",q)
    q=re.sub(r"(?<=\d)\s+("+"|".join(UNITS)+r")\b",lambda m:" "+UNITS[m[1]],q)
    return q

def guard_b(question, parameter, recipe):
    q = normalizar_pedido(question)
    numbers = re.findall(r"\d+", q)
    if numbers and (len(numbers) != 1 or re.search(r"[-−+]\s*\d|\d[.,/]\d", q)):
        return "Confirma um único número inteiro de pessoas."
    if numbers and not 1 <= int(numbers[0]) <= MAX_PEOPLE:
        return REFUSE
    m = re.fullmatch(r"(\d+) pessoa(?:s)?", parameter)
    if m:
        if not numbers or int(numbers[0]) != int(m[1]):
            return "Confirma o número de pessoas em algarismos."
        if not re.fullmatch(r"[1-9]\d*", str(recipe.get("servings", ""))):
            return "Não foi possível confirmar as doses originais."
        if not 1 <= int(m[1]) <= MAX_PEOPLE:
            return REFUSE
        return None
    if parameter not in {"Dobro da receita", "Metade da receita"} or numbers:
        return "Confirma se pretendes o dobro, a metade ou um número de pessoas."
    double = bool(re.search(r"\b(dobro|dobrar|dobra|duplicar|duplica)\b", q))
    half = bool(re.search(r"\b(metade|meia receita)\b", q))
    if double == half or (parameter == "Dobro da receita") != double:
        return "Confirma se pretendes o dobro ou a metade."
    servings = str(recipe.get("servings", ""))
    if not re.fullmatch(r"[1-9]\d*", servings):
        return "Não foi possível confirmar as doses originais."
    target = int(servings) * (2 if double else Fraction(1,2))
    if not 1 <= target <= MAX_PEOPLE:
        return REFUSE
    return None

def guard_c(question, parameter):
    # Não aceitar uma quantidade numérica diferente da pergunta.
    q = tools.normalizar(normalizar_pedido(question))
    p = re.fullmatch(r"Tenho ("+tools.NUM+r") (.+)\.", tools.normalizar(parameter))
    if not p:
        return "Confirma a quantidade e o ingrediente."
    nums = re.findall(tools.NUM, q)
    try:
        if len(nums) != 1 or tools.numero(nums[0]) != tools.numero(p[1]):
            return "Confirma a quantidade disponível em algarismos."
        if re.search(r"[-−+]\s*\d", q):
            return "Confirma uma quantidade não negativa."
    except (ValueError, ZeroDivisionError):
        return "Confirma uma quantidade válida."
    # Nome e unidade devem estar literalmente presentes. Sem inferir equivalências.
    tail = p[2].casefold()
    if tail not in q:
        return "Confirma o ingrediente e a unidade indicados."
    return None

def self_test():
    r={"servings":4}
    cases=[
        ("122 pessoas não se transforma em 12", guard_b("Para 122 pessoas?", "12 pessoas",r)==REFUSE),
        ("112 pessoas recusadas",guard_b("Para 112 pessoas?", "112 pessoas",r)==REFUSE),
        ("12 pessoas aceites",guard_b("Para 12 pessoas?", "12 pessoas",r) is None),
        ("6 pessoas não se transforma em 8",guard_b("Para 6 pessoas?", "8 pessoas",r) is not None),
        ("dobro aceite",guard_b("Quero o dobro", "Dobro da receita",r) is None),
        ("metade aceite",guard_b("Quero metade", "Metade da receita",r) is None),
        ("dobro acima do limite",guard_b("Quero o dobro","Dobro da receita",{"servings":8})==REFUSE),
        ("seis pessoas",guard_b("Afinal somos seis pessoas.","6 pessoas",r) is None),
        ("dobra",guard_b("Dobra as quantidades.","Dobro da receita",r) is None),
        ("vinte mililitros",guard_c("Tenho vinte mililitros de água.","Tenho 20 ml de água.") is None),
        ("número composto recusado",guard_b("Cento e doze pessoas","12 pessoas",r) is not None),
        ("quantidade C fiel",guard_c("Tenho 2 ovos. Chegam?","Tenho 2 ovos.") is None),
        ("quantidade C alterada",guard_c("Tenho 20 ovos.","Tenho 2 ovos.") is not None),
        ("ingrediente C alterado",guard_c("Tenho 2 ovos.","Tenho 2 cebolas.") is not None),
    ]
    for name,ok in cases:
        print(("[OK] " if ok else "[FALHOU] ")+name,flush=True)
    print(f"Testes de controlo: {sum(ok for _,ok in cases)}/{len(cases)}",flush=True)
    if not all(ok for _,ok in cases):
        raise SystemExit(1)

class Assistant:
    def __init__(self,path,device,debug):
        import torch
        from transformers import AutoTokenizer,AutoModelForCausalLM
        self.torch=torch
        self.device=device
        self.debug=debug
        self.tok=AutoTokenizer.from_pretrained(path,local_files_only=True)
        self.model=AutoModelForCausalLM.from_pretrained(path,local_files_only=True).to(device).eval()
        assert len(self.tok)==8000
        assert sum(p.numel() for p in self.model.parameters())==51294720
        self.classes=list("ABCDEFGHIJK")
        self.ids=[]
        prefix="Tarefa: Classificar intenção.\nPergunta: Teste\nClasse:"
        base=self.tok.encode(prefix,add_special_tokens=False)
        for c in self.classes:
            t=self.tok.encode(prefix+" "+c,add_special_tokens=False)
            assert t[:-1]==base and len(t)==len(base)+1
            self.ids.append(t[-1])
        assert len(set(self.ids))==11
        print("[OK] Modelo carregado: 51 294 720 parâmetros | vocabulário 8000 |",device,flush=True)

    def inputs(self,prompt):
        x=self.tok(prompt,return_tensors="pt",add_special_tokens=False).input_ids.to(self.device)
        if x.shape[1]>=512:
            raise ValueError("Contexto excedido.")
        return x

    def classify(self,q):
        x=self.inputs("Tarefa: Classificar intenção.\nPergunta: "+q+"\nClasse:")
        with self.torch.inference_mode():
            logits=self.model(input_ids=x).logits[0,-1,self.ids]
            probs=logits.float().softmax(-1)
            i=probs.argmax().item()
        return self.classes[i],probs[i].item()

    def generate(self,prompt):
        x=self.inputs(prompt)
        with self.torch.inference_mode():
            out=self.model.generate(input_ids=x,attention_mask=self.torch.ones_like(x),max_new_tokens=min(128,512-x.shape[1]),do_sample=False,pad_token_id=self.tok.eos_token_id,eos_token_id=self.tok.eos_token_id)
        ids=out[0,x.shape[1]:].tolist()
        if self.tok.eos_token_id not in ids:
            raise ValueError("Geração incompleta (sem EOS).")
        return self.tok.decode(ids[:ids.index(self.tok.eos_token_id)],skip_special_tokens=True).strip()

    def ask(self,q,r):
        start=time.perf_counter()
        try:
            if not q.strip():
                return "Escreve uma pergunta."
            c,p=self.classify(q)
            print(f"[1] Classe {c} | probabilidade relativa {p:.2%}",flush=True)
            if c not in "ABC":
                return "Esta funcionalidade ainda não está disponível."
            if c=="A":
                print("[2] Extração dispensada",flush=True)
                result=tools.ingredientes(r)
                expected="Vais precisar de:\n"+result
            elif c=="B":
                param=self.generate("Tarefa: Extrair ajuste de quantidades.\nPergunta: "+q+"\nParâmetro:")
                print("[2] Parâmetro:",param,flush=True)
                error=guard_b(q,param,r)
                if error:
                    print("[CONTROLO] Pedido recusado:",error,flush=True)
                    return error
                result=tools.escala(r,param)
                expected="As quantidades ajustadas são:\n"+result
                if result.startswith(("Ajuste parcial","Não foi possível","Não existe","Não existem","O número")):
                    print("[3] Python:",result,flush=True)
                    return result
            else:
                param=self.generate("Tarefa: Extrair quantidade disponível e ingrediente.\nPergunta: "+q+"\nParâmetro:")
                print("[2] Parâmetro:",param,flush=True)
                if re.fullmatch(r"Tenho "+tools.NUM+r" (?:kg|mg|g|ml|dl|cl|l)\s+.+\.",tools.normalizar(param),re.I):
                    canonical=ingredient_index.resolve_mass_volume(normalizar_pedido(q),param,r)
                    if canonical is None:
                        print("[CONTROLO] Sem correspondência única e fundamentada para quantidade/unidade/ingrediente.",flush=True)
                        return "Não foi possível confirmar uma quantidade comparável para esse ingrediente."
                    print("[2b] Ingrediente resolvido na receita:",canonical,flush=True)
                    param=canonical
                else:
                    error=guard_c(q,param)
                    if error:
                        print("[CONTROLO] Pedido recusado:",error,flush=True)
                        return error
                result=tools.falta(r,param)
                if result=="A quantidade disponível é suficiente.":
                    expected="Sim. A quantidade que tens é suficiente."
                elif result.startswith("Quantidade em falta: "):
                    shortage=result.removeprefix("Quantidade em falta: ").removesuffix(".")
                    if shortage=="1 ovos": shortage="1 ovo"
                    expected="Não. Precisas de mais "+shortage+"."
                else:
                    print("[3] Python:",result,flush=True)
                    return result
            print("[3] Python:\n"+result,flush=True)
            if c in "AB":
                print("[4] Python: apresentação direta, sem geração redundante.",flush=True)
                return expected
            try:
                answer=self.generate("Tarefa: Responder com base no resultado da ferramenta.\nPergunta: "+q+"\nResultado da ferramenta:\n"+result+"\nResposta:")
                print("[4] LLM:",answer,flush=True)
                if " ".join(answer.split())==" ".join(expected.split()):
                    print("[OK] Fidelidade textual verificada",flush=True)
                    return answer
                print("[CONTROLO] Resposta diferente da referência; apresentar resultado determinístico.",flush=True)
            except ValueError as exc:
                print("[CONTROLO]",exc,"| apresentar resultado determinístico.",flush=True)
            return expected
        except ValueError as exc:
            print("[CONTROLO]",exc,flush=True)
            return "Não foi possível interpretar o pedido com segurança."
        finally:
            print(f"[TEMPO] {time.perf_counter()-start:.3f} s",flush=True)

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--model")
    parser.add_argument("--db",default="dados/culinaria/culinaria.sqlite")
    parser.add_argument("--device",default="cpu",choices=["cpu","cuda"])
    parser.add_argument("--self-test",action="store_true")
    args=parser.parse_args()
    self_test()
    ingredient_index.self_test()
    if args.self_test: return
    if not args.model: parser.error("--model é obrigatório")
    db=Path(args.db).resolve()
    print("[CONTROLO] Modelo:",args.model,"| Base de dados:",db,flush=True)
    with closing(sqlite3.connect(db.as_uri()+"?mode=ro",uri=True)) as conn:
        print("[OK] Receitas:",conn.execute("SELECT COUNT(*) FROM recipes").fetchone()[0],flush=True)
        bot=Assistant(args.model,args.device,True)
        while True:
            term=input("\nPesquisar receita (ou sair): ").strip()
            if term.casefold()=="sair": break
            rows=conn.execute("SELECT url,title,payload FROM recipes WHERE instr(lower(title),lower(?))>0 ORDER BY title LIMIT 30",(term,)).fetchall()
            if not rows:
                print("Sem resultados."); continue
            for i,(_,title,_) in enumerate(rows,1): print(i,title)
            try:
                i=int(input("Número da receita: "))
                if not 1<=i<=len(rows): raise ValueError()
            except ValueError:
                print("Seleção inválida."); continue
            _,title,payload=rows[i-1]
            r=json.loads(payload)
            print("[OK] Receita:",title,"| Doses:",r.get("servings"),flush=True)
            while True:
                q=input("\nTu (trocar / sair): ").strip()
                if q.casefold()=="sair": return
                if q.casefold()=="trocar": break
                print("Assistente:",bot.ask(q,r),flush=True)

if __name__=="__main__":
    main()
