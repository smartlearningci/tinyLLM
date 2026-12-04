#!/usr/bin/env python3
"""Exemplos sintéticos de verbalização C1, com resultados das tools reais."""
import argparse
import json
import random
from collections import Counter
from pathlib import Path
from tools_c1 import executar, formatar
from fractions import Fraction
from classificador_c0 import key

COUNTS={"train":200,"validation":40,"test":60}
INTENTS={"A":"INGREDIENTS","B":"SCALE_QUANTITIES","C":"MISSING_QUANTITY"}
# Receitas de referência sintéticas; não são receitas publicadas.
TEMPLATES={
"train":{
"A":["Quanto {name} leva a receita?","Que quantidade de {name} preciso?","Diz-me a quantidade de {name}.","Quanto {name} é necessário?"],
"B":["Adapta a receita para {people} pessoas.","Somos {people} ao jantar. Ajusta as doses.","Quero o dobro da receita.","Faz metade da receita."],
"C":["Tenho {have} de {name}. Chega?","Só tenho {have} de {name}. Quanto falta?","Com {have} de {name} consigo fazer a receita?"]},
"validation":{
"A":["Indica-me quanto {name} consta dos ingredientes.","Qual é a dose prevista de {name}?"],
"B":["Recalcula as quantidades para {people} pessoas.","Preciso de uma dose dupla.","Pretendo meia receita."],
"C":["Será suficiente dispor de {have} de {name}?","Restam-me {have} de {name}; preciso de mais?"]},
"test":{
"A":["Podes dizer-me quanto {name} está indicado?","Que quantidade devo usar de {name}?"],
"B":["Como ficam as quantidades para {people} pessoas?","Prepara duas doses completas.","Reduz a receita em cinquenta por cento."],
"C":["Para preparar isto, basta ter {have} de {name}?","A quantidade disponível é {have} de {name}; falta alguma?"]}}
# Medidas com nomes invariáveis, evitando o problema de singular/plural
# conhecido da tool C nesta primeira experiência.
INGREDIENTS={
"train":[("farinha","g"),("açúcar","g"),("manteiga","g"),("arroz","g"),("leite","ml"),("água","ml"),("azeite","ml"),("caldo","ml")],
"validation":[("cacau","g"),("mel","g"),("vinagre","ml"),("sumo de limão","ml")],
"test":[("chocolate","g"),("aveia","g"),("óleo","ml"),("sumo de laranja","ml")]}
def measure(n,u): return formatar(Fraction(n))+" "+u
def line(n,u,name): return measure(n,u)+" de "+name
def response_prompt(q,result):
    return "Tarefa: Responder em português de Portugal. Usa apenas os dados da ferramenta. Não inventes quantidades.\nPergunta: "+q+"\nDados da ferramenta:\n"+result+"\nResposta:"
def make(split,c,n,rng):
    rows=[]; seen=set()
    ingredients=INGREDIENTS[split]
    while len(rows)<n:
        if len(seen)>100000: raise RuntimeError("Pool insuficiente")
        selected=rng.sample(ingredients,3)
        amounts=[rng.choice([50,100,150,200,250,300,400,500,600,800]) for _ in selected]
        servings=rng.choice([2,4,6,8])
        recipe={"servings":servings,"ingredients":[line(a,u,name) for a,(name,u) in zip(amounts,selected)]}
        i=rng.randrange(3); name,u=selected[i]; need=amounts[i]
        t=rng.randrange(len(TEMPLATES[split][c]))
        template=TEMPLATES[split][c][t]
        param=None
        if c=="A":
            q=template.format(name=name)
            result=executar(INTENTS[c],recipe,q)
            answer="Precisas de "+line(need,u,name)+"."
            assert line(need,u,name) in result.splitlines()
        elif c=="B":
            if "{people}" in template:
                people=rng.choice([2,3,4,5,6,8,10,12,16])
                q=template.format(people=people)
                param=f"{people} pessoas"
                factor=Fraction(people,servings)
            else:
                q=template
                # Índices finais correspondem a dobro e metade em cada split.
                double=t==len(TEMPLATES[split][c])-2
                param="Dobro da receita" if double else "Metade da receita"
                factor=Fraction(2) if double else Fraction(1,2)
            result=executar(INTENTS[c],recipe,q,lambda a,b:param)
            expected=[line(a*factor,unit,ingredient) for a,(ingredient,unit) in zip(amounts,selected)]
            assert result.splitlines()==expected,(result,expected)
            answer="Vais precisar de:\n"+result
        else:
            have=rng.choice([25,50,75,100,125,150,200,250,300,400,500,750,1000])
            q=template.format(have=measure(have,u),name=name)
            param="Tenho "+line(have,u,name)+"."
            result=executar(INTENTS[c],recipe,q,lambda a,b:param)
            delta=need-have
            if delta>0:
                assert result=="Quantidade em falta: "+line(delta,u,name)+".",result
                answer="Faltam "+line(delta,u,name)+"."
            else:
                assert result=="A quantidade disponível é suficiente.",result
                answer="Tens "+name+" suficiente para a receita."
        prompt=response_prompt(q,result)
        k=key(prompt)
        if k in seen: continue
        seen.add(k)
        rows.append({"task":"answer_"+c,"question":q,"prompt":prompt,"completion":answer,
                     "group":f"answer_{c}_{split}_{t}","recipe":recipe,"parameters":param,"tool_result":result})
    return rows

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out",type=Path,default=Path("dados/culinaria/classificador_c0/dataset_respostas_v1"))
    p.add_argument("--seed",type=int,default=42)
    a=p.parse_args()
    rng=random.Random(a.seed); datasets={}; seen=set(); groups={}
    for split,n in COUNTS.items():
        rows=[r for c in "ABC" for r in make(split,c,n,rng)]
        rng.shuffle(rows)
        assert Counter(r["task"] for r in rows)=={"answer_"+c:n for c in "ABC"}
        for r in rows:
            k=key(r["prompt"])
            if k in seen or groups.setdefault(r["group"],split)!=split:
                raise ValueError("Duplicação de prompt ou grupo partilhado")
            seen.add(k)
        datasets[split]=rows
    a.out.mkdir(parents=True,exist_ok=True)
    stats={}
    for split,rows in datasets.items():
        dest=a.out/(split+".jsonl"); tmp=dest.with_suffix(".tmp")
        tmp.write_text("".join(json.dumps(r,ensure_ascii=False)+"\n" for r in rows),encoding="utf-8")
        tmp.replace(dest)
        stats[split]={"total":len(rows),"tasks":dict(Counter(r["task"] for r in rows))}
    (a.out/"manifest.json").write_text(json.dumps({"seed":a.seed,"splits":stats,"note":"Receitas sintéticas; resultados C1 verificados; não inclui medidas por unidade, erros ortográficos ou linguagem livre."},ensure_ascii=False,indent=2),encoding="utf-8")
    print(json.dumps(stats,ensure_ascii=False,indent=2))
    print("PRONTO:",a.out,"—",len(seen),"exemplos, zero chamadas Codex.")
if __name__=="__main__":
    main()
