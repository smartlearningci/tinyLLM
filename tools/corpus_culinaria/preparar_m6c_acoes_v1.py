"""M6C: primeira semente sintética de ações estruturadas, sem texto de fontes.
Não treina nem altera M6B. Partições por fixtures e formulações; não é gold.
Ações são uma interface nova: o replay legado será mantido em tarefas separadas.
"""
import argparse,json,hashlib,random
from pathlib import Path
from collections import Counter

# Cada argumento é um identificador ou valor do contexto, não uma resposta factual.
SPECS={
"lista":(), "receita":(), "titulo":(),
"doses":("n",), "dobro_original":(), "metade_original":(), "dobro_atual":(), "metade_atual":(),
"quantidade":("i",), "disponibilidade":("i","q","u"), "substituir":("i",),
"etapa":("n",), "primeira":(), "seguinte":(), "anterior":(), "repetir":(), "etapas":(),
"tecnica":("t",), "tempo":("tipo",), "temperatura":(),
"esclarecer":("campo",), "fora":(), "indisponivel":()
}
UNITS={"g","kg","ml","l","unidade"}
TIMES={"preparacao","cozedura","total","todos"}
FIELDS={"intencao","ingrediente","quantidade","unidade","etapa","tecnica","doses"}
def action(a,**kw):return dict(a=a,**kw)
def compact(v):return json.dumps(v,ensure_ascii=False,separators=(",",":"))
def prompt(context,q):
    return "Tarefa: Escolher ação culinária.\nContexto: "+compact(context)+"\nPergunta: "+q+"\nAção:"
def valid(a,ctx):
    if not isinstance(a,dict) or a.get("a") not in SPECS:return False
    k=a["a"]
    if set(a)!={"a",*SPECS[k]}:return False
    if "i" in a and (type(a["i"]) is not int or a["i"] not in [x["id"] for x in ctx["ingredientes"]]):return False
    if "t" in a and (type(a["t"]) is not int or a["t"] not in [x["id"] for x in ctx["tecnicas"]]):return False
    if k=="doses" and (type(a["n"]) is not int or not 1<=a["n"]<=12):return False
    if k=="etapa" and (type(a["n"]) is not int or not 1<=a["n"]<=ctx["etapas"]):return False
    if k in {"seguinte","anterior","repetir"} and ctx["etapa"] is None:return False
    if k=="disponibilidade" and (type(a["q"]) is not int or a["q"]<0 or a["u"] not in UNITS):return False
    if k=="tempo" and a["tipo"] not in TIMES:return False
    if k=="esclarecer" and a["campo"] not in FIELDS:return False
    return True

# Fixtures artificiais: nomes e catálogos, sem instruções culinárias reais.
# Cada partição usa combinações diferentes. O mesmo gerador não é avaliação independente.
FIXTURES={
"train":[("Arroz","arroz","tomate"),("Sopa","cenoura","batata"),("Salada","pepino","alface"),
("Puré","batata-doce","leite"),("Massa","massa","courgette"),("Bolo","farinha","açúcar"),
("Legumes","brócolos","ervilhas"),("Peixe","pescada","limão"),("Frango","frango","cebola"),
("Tarte","maçã","canela"),("Omelete","ovos","espinafres"),("Creme","abóbora","natas")],
"validation":[("Cuscuz","cuscuz","pimento"),("Salada morna","grão","cenoura"),("Pão","farinha integral","sementes")],
"test":[("Quinoa","quinoa","cogumelos"),("Sobremesa","pera","iogurte"),("Lentilhas","lentilhas","alho-francês")]
}
# Formulações separadas por partição, com exemplos novos e casos de recuperação.
# Templates servem para gerar DADOS; não são utilizados para encaminhar perguntas em produção.
FORMS={
"train":{
"lista":["Diz os ingredientes todos.","Que ingrdientes leva isto?"],
"receita":["Mostra a receita completa.","Quero ver ingredientes e preparação."],
"titulo":["Qual é o nome do prato?","Que receita escolhi?"],
"doses":["Adapta a receita para {n} pessoas.","Vamos ser {n}, ajusta as quantidades."],
"dobro_original":["Duplica a receita original.","Quero o dobro das doses de origem."],
"metade_original":["Faz metade da receita inicial.","Reduz a receita original a metade."],
"dobro_atual":["Duplica as doses que temos agora.","Quero o dobro das quantidades atuais."],
"metade_atual":["Reduz para metade do que já ajustámos.","Corta as doses atuais a meio."],
"quantidade":["Quanto {ing} leva?","Que quantidade de {ing} é necessária?"],
"quantidade_ref":["E quanto desse ingrediente?","Quanto preciso dele?"],
"disponibilidade":["Tenho {q} g de {ing}, chega?","Só há {q} gramas de {ing}; falta mais?"],
"substituir":["Posso trocar {ing} por outra coisa?","Não quero usar {ing}, há alternativa?"],
"etapa":["Mostra a etapa {step}.","O que diz o passo número {step}?"],
"primeira":["Qual é o primeiro passo?","Por onde começo?"],
"seguinte":["Qual é o próximo passo?","Já fiz esta etapa, o que vem a seguir?"],
"anterior":["Volta ao passo anterior.","Mostra a etapa que veio antes desta."],
"repetir":["Repete este passo.","Não percebi a etapa atual, mostra outra vez."],
"etapas":["Mostra todos os passos.","Como preparo esta receita do princípio ao fim?"],
"tecnica":["Como faço {tec}?","Explica a técnica {tec}."],
"tempo":["Quanto tempo demora a receita no total?","Qual a duração total?"],
"temperatura":["Qual é a temperatura indicada?","A quantos graus devo cozinhar?"],
"esclarecer_ingrediente":["Quanto é que ponho?","Que quantidade preciso?"],
"esclarecer_quantidade":["Tenho {ing}, será suficiente?","O {ing} que tenho chega?"],
"esclarecer_etapa":["Qual o próximo passo?","E depois desta etapa?"],
"fora":["Como reparo uma impressora?","Qual é a capital da Noruega?"],
"indisponivel":["Compra os ingredientes por mim.","Encomenda a comida para minha casa."]},
"validation":{
"lista":["Podes enumerar a lista inteira de ingredientes?"],
"receita":["Quero consultar a receita na íntegra."],
"titulo":["Como se chama a receita ativa?"],
"doses":["Recalcula as quantidades para servir {n} pessoas."],
"dobro_original":["Faz duas vezes as doses de origem."],
"metade_original":["Usa só 50% da receita de partida."],
"dobro_atual":["Multiplica por dois as doses que estão definidas neste momento."],
"metade_atual":["Divide ao meio a quantidade de doses que temos agora."],
"quantidade":["Qual o peso de {ing} que a receita pede?"],
"quantidade_ref":["De quanto é que preciso desse mesmo ingrediente?"],
"disponibilidade":["Será suficiente ter {q} g de {ing}?"],
"substituir":["Que alternativa posso usar em lugar de {ing}?"],
"etapa":["Preciso de consultar a instrução número {step}."],
"primeira":["Diz-me a instrução inicial."],
"seguinte":["Terminei a etapa corrente; qual é a seguinte?"],
"anterior":["Recua uma etapa na preparação."],
"repetir":["Podes voltar a mostrar a instrução que está ativa?"],
"etapas":["Apresenta a sequência inteira da preparação."],
"tecnica":["Ensina-me a executar a técnica {tec}."],
"tempo":["Qual é o tempo total previsto para este prato?"],
"temperatura":["A receita indica alguma temperatura de confeção?"],
"esclarecer_ingrediente":["Que quantidade é necessária deste ingrediente?"],
"esclarecer_quantidade":["Tenho algum {ing}; é suficiente?"],
"esclarecer_etapa":["Diz-me o passo que se segue ao atual."],
"fora":["Como renovo a carta de condução?"],
"indisponivel":["Faz a compra no supermercado em meu nome."]},
"test":{
"lista":["O que tenho de reunir para a receita?"],
"receita":["Quero ver o prato com a lista e o modo de preparar."],
"titulo":["Lembra-me o nome do que estamos a cozinhar."],
"doses":["Afinal vão comer {n} pessoas; corrige as doses."],
"dobro_original":["Prepara duas receitas iguais à inicial."],
"metade_original":["Quero apenas meia receita de origem."],
"dobro_atual":["Passa para o dobro do que tínhamos acabado de definir."],
"metade_atual":["Ficamos com cinquenta por cento das doses já ajustadas."],
"quantidade":["De quanto {ing} vou necessitar?"],
"quantidade_ref":["E qual é a quantidade do ingrediente que acabámos de consultar?"],
"disponibilidade":["Com {q} g de {ing} consigo fazer o prato?"],
"substituir":["O que posso pôr em substituição de {ing}?"],
"etapa":["Lê-me a instrução {step} da preparação."],
"primeira":["Já reuni tudo. O que faço para iniciar a preparação?"],
"seguinte":["Acabei de fazer isto. O que faço depois?"],
"anterior":["Preciso de voltar à instrução imediatamente anterior."],
"repetir":["Diz novamente o que devo fazer nesta etapa."],
"etapas":["Quero ler a preparação toda de uma vez."],
"tecnica":["Podes mostrar como se faz {tec}?"],
"tempo":["Quantos minutos são necessários do início ao fim?"],
"temperatura":["Que temperatura devo usar segundo a receita?"],
"esclarecer_ingrediente":["Quanto tenho de acrescentar?"],
"esclarecer_quantidade":["Ainda tenho {ing} em casa. Dá para a receita?"],
"esclarecer_etapa":["O que vem depois do passo onde estou?"],
"fora":["Explica como configurar o router."],
"indisponivel":["Paga a encomenda dos produtos com o meu cartão."]}
}
def rows(split):
    rr=[]
    for j,(title,ing,other) in enumerate(FIXTURES[split]):
        # Vary catalog position; prevent the target always being first.
        iid=j%2;items=[None,None];items[iid]={"id":iid,"nome":ing};items[1-iid]={"id":1-iid,"nome":other}
        for task,forms in FORMS[split].items():
            for nform,form in enumerate(forms):
                n=3+j%7;q=80+20*j;step=2+j%3
                tec="cortar em cubos" if j%2==0 else "misturar"
                ctx={"receita":"Fixture "+title,"doses_originais":4,"doses_atuais":6,
                     "etapas":5,"etapa":2,"ingredientes":items,"foco":None,
                     "tecnicas":[{"id":0,"nome":tec}]}
                if task in ("primeira","esclarecer_etapa"):ctx["etapa"]=None
                if task=="quantidade_ref":ctx["foco"]=iid
                args={}
                if task=="doses":args={"n":n}
                elif task in ("quantidade","quantidade_ref","substituir"):args={"i":iid}
                elif task=="disponibilidade":args={"i":iid,"q":q,"u":"g"}
                elif task=="etapa":args={"n":step}
                elif task=="tecnica":args={"t":0}
                elif task=="tempo":args={"tipo":"total"}
                elif task.startswith("esclarecer_"):args={"campo":task.split("_",1)[1]}
                a="quantidade" if task=="quantidade_ref" else "esclarecer" if task.startswith("esclarecer_") else task
                out=action(a,**args)
                question=form.format(ing=ing,n=n,q=q,step=step,tec=tec)
                assert valid(out,ctx),(out,ctx)
                rr.append({"id":f"{split}-{j:02d}-{task}-{nform}","task":"action","question":question,
                    "group":f"m6c-{split}-{j:02d}","context":ctx,"prompt":prompt(ctx,question),
                    "completion":compact(out),"action":a,"origin":"synthetic_seed_v1"})
    return rr

def self_test():
    data={s:rows(s) for s in FIXTURES}
    for s,rr in data.items():
        assert len({r["prompt"] for r in rr})==len(rr)
        assert all(valid(json.loads(r["completion"]),r["context"]) for r in rr)
        assert set(r["action"] for r in rr)==set(SPECS)
    for s,t in (("train","validation"),("train","test"),("validation","test")):
        assert not {r["group"] for r in data[s]}&{r["group"] for r in data[t]}
        assert not {r["question"].casefold() for r in data[s]}&{r["question"].casefold() for r in data[t]}
    assert not valid(action("quantidade",i=999),data["train"][0]["context"])
    print("[OK] Contrato, ações, fixtures e separação exata de perguntas.")

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out",default="dados/culinaria/m6c_acoes_semente_v1")
    p.add_argument("--model",default="modelos/m6b_abc")
    p.add_argument("--self-test",action="store_true")
    a=p.parse_args();self_test()
    if a.self_test:return
    from transformers import AutoTokenizer
    model=Path(a.model)
    tok=AutoTokenizer.from_pretrained(model,local_files_only=True)
    assert len(tok)==8000 and tok.eos_token_id is not None
    sha=hashlib.sha256((model/"tokenizer.json").read_bytes()).hexdigest()
    assert sha=="e7da31235ce7a28f52d45797ed68fd453072b904ab6d755844f50fe9cdfb550b"
    data={s:rows(s) for s in FIXTURES}
    report={"status":"SYNTHETIC_SEED_NOT_TRAINING_READY","schema":1,"tokenizer_sha":sha,"splits":{}}
    root=Path(a.out)
    if root.exists():p.error("Pasta existente; escolher outro --out")
    # Validate all rows before creating outputs; no truncation.
    for s,rr in data.items():
        lengths=[]
        for r in rr:
            prefix=tok.encode(r["prompt"],add_special_tokens=False)
            full=tok.encode(r["prompt"]+" "+r["completion"],add_special_tokens=False)
            suffix=full[len(prefix):] if full[:len(prefix)]==prefix else tok.encode(" "+r["completion"],add_special_tokens=False)
            assert tok.decode(suffix,skip_special_tokens=True).strip()==r["completion"],r["id"]
            assert tok.eos_token_id not in suffix
            assert len(prefix)+128<=512 and len(suffix)+1<=128,r["id"]
            lengths.append(len(prefix)+len(suffix)+1)
        report["splits"][s]={"rows":len(rr),"max_tokens":max(lengths),"actions":dict(Counter(r["action"] for r in rr))}
    root.mkdir(parents=True)
    for s,rr in data.items():
        path=root/(s+".jsonl")
        with path.open("x",encoding="utf-8") as f:
            for r in rr:f.write(compact(r)+"\n")
        report["splits"][s]["sha256"]=hashlib.sha256(path.read_bytes()).hexdigest()
    (root/"manifest.json").write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(report,ensure_ascii=False,indent=2))
    print("Semente para expansão e revisão; sem replay legado, sem treino, sem avaliação independente.")
if __name__=="__main__":main()
