#!/usr/bin/env python3
"""Preparar e empacotar a experiência multitarefa C0/C1, sem Codex."""
import argparse
from collections import Counter
from fractions import Fraction
import hashlib
import json
from pathlib import Path
import random
import zipfile
from classificador_c0 import CLASSES, key, prompt, load_data
from tools_c1 import executar, formatar
from gerar_dataset_respostas import response_prompt

SPLITS=("train","validation","test")
SPECS={"train":(100,200,200),"validation":(10,40,40),"test":(20,60,60)}
INTENTS={"A":"INGREDIENTS","B":"SCALE_QUANTITIES","C":"MISSING_QUANTITY"}
COUNT_ING={"train":[("ovo","ovos","m"),("cebola","cebolas","f"),("limão","limões","m")],
           "validation":[("gema","gemas","f"),("ovo","ovos","m")],
           "test":[("clara","claras","f"),("cebola","cebolas","f"),("ovo","ovos","m")]}
# As receitas são sintéticas. Para C, a ferramenta ainda exige correspondência
# exata do nome; usamos quantidades disponíveis >=2 e nomes no plural.
TEMPLATES={
"train":{
 "count":["De quantos {name} necessito?","Indica o número de {name} da receita.","{howmany} {name} são necessários para esta preparação?"],
 "list":["Mostra todos os ingredientes.","Dá-me a lista dos ingredientes da receita.","O que tenho de usar para preparar isto?"],
 "scale":["Ajusta os ingredientes para {p} pessoas.","Calcula as doses para {p} pessoas.","Faz uma quantidade dupla.","Reduz a receita para metade."],
 "missing":["Tenho {a} {name}. Chegam para esta preparação?","Com {a} {name}, quanto é que falta?","Só disponho de {a} {name}. Preciso de mais?"]},
"validation":{
 "count":["Diz-me o número de {name} indicado.","{howmany} {name} estão previstos?"],
 "list":["Podes listar o que preciso?","Que ingredientes tenho de preparar?"],
 "scale":["Quero servir {p} pessoas, acerta as quantidades.","Calcula uma dose dupla da receita.","Ajusta tudo para meia dose."],
 "missing":["É suficiente usar os {a} {name} que tenho?","Se tiver {a} {name}, preciso de comprar mais?"]},
"test":{
 "count":["Qual é o número previsto de {name}?","{howmany} {name} devo pôr segundo a lista?"],
 "list":["Enumera os ingredientes necessários.","Que produtos constam da lista de ingredientes?"],
 "scale":["Que doses uso se formos {p} a comer?","Prepara o equivalente ao dobro da dose.","Quero usar cinquenta por cento da receita."],
 "missing":["Será que os meus {a} {name} chegam?","Tenho à disposição {a} {name}; falta-me algum?"]}}
# Ajuste de género sem depender do modelo.
def count_question(template,name,gender):
    q=template.format(name=name,howmany="Quantas" if gender=="f" else "Quantos")
    if gender=="f":
        q=q.replace("são necessários","são necessárias").replace("estão previstos","estão previstas")
    # Evitar a construção "De quantos cebolas".
    return q.replace("De quantos","De quantas") if gender=="f" else q

def line(n,u,name):
    return formatar(Fraction(n))+" "+u+" de "+name

def supplement(split,c,n,rng):
    ts=TEMPLATES[split]; rows=[]; seen=set()
    for attempt in range(10000):
        if len(rows)>=n: break
        singular,name,gender=rng.choice(COUNT_ING[split])
        # Para dobro/metade e escalas, escolher contagens que não gerem
        # nomes plurais associados a uma quantidade de apenas uma unidade.
        servings=rng.choice([2,4])
        required=servings*rng.choice([2,3,4]) if c=="B" else rng.randint(2,12)
        flour=rng.choice([100,150,200,250,300,400])
        milk=rng.choice([100,200,250,300,400,500])
        recipe={"servings":servings,"ingredients":[f"{required} {name}",line(flour,"g","farinha"),line(milk,"ml","leite")]}
        params=None
        if c=="A":
            kind="count" if len(rows)%2==0 else "list"
            template=rng.choice(ts[kind])
            q=count_question(template,name,gender) if kind=="count" else template
            result=executar(INTENTS[c],recipe,q)
            assert result.splitlines()==recipe["ingredients"],result
            answer=f"Precisas de {required} {name}." if kind=="count" else "Vais precisar de:\n"+result
        elif c=="B":
            kind="scale"
            i=rng.randrange(len(ts[kind])); template=ts[kind][i]
            if "{p}" in template:
                people=rng.choice([2,3,4,5,6,8,10,12])
                q=template.format(p=people); params=f"{people} pessoas"; factor=Fraction(people,servings)
            else:
                q=template
                double=i==len(ts[kind])-2
                params="Dobro da receita" if double else "Metade da receita"
                factor=Fraction(2) if double else Fraction(1,2)
            result=executar(INTENTS[c],recipe,q,lambda a,b:params)
            expected=[f"{formatar(required*factor)} {name}",line(flour*factor,"g","farinha"),line(milk*factor,"ml","leite")]
            assert result.splitlines()==expected,(result,expected)
            answer="Vais precisar de:\n"+result
        else:
            kind="missing"
            available=rng.randint(2,14)
            q=rng.choice(ts[kind]).format(a=available,name=name)
            if gender=="f": q=q.replace("os meus","as minhas").replace("falta-me algum","falta-me alguma")
            params=f"Tenho {available} {name}."
            result=executar(INTENTS[c],recipe,q,lambda a,b:params)
            delta=required-available
            if delta>0:
                assert result==f"Quantidade em falta: {delta} {name}.",result
                answer=f"Falta 1 {singular}." if delta==1 else f"Faltam {delta} {name}."
            else:
                assert result=="A quantidade disponível é suficiente.",result
                answer=f"Tens {name} suficientes para a receita."
        p=response_prompt(q,result)
        k=key(p)
        if k in seen: continue
        seen.add(k)
        rows.append({"task":"answer_"+c,"question":q,"prompt":p,"completion":answer,
                     "group":f"supplement_{split}_{c}_{kind}","recipe":recipe,"parameters":params,
                     "tool_result":result,"source":"synthetic_count_and_list"})
    if len(rows)!=n: raise ValueError(f"Suplemento insuficiente: {split}/{c}")
    return rows

def read_rows(root,split):
    return [json.loads(x) for x in (root/(split+".jsonl")).read_text(encoding="utf-8").splitlines() if x.strip()]

def validate_counts(rows,expected):
    found=Counter(r["task"] for r in rows)
    if found!=expected: raise ValueError(f"Contagens inesperadas: {found} != {expected}")

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",type=Path,default=Path("dados/culinaria/classificador_c0"))
    p.add_argument("--output",type=Path,default=Path.home()/"c0_multitarefa_kaggle.zip")
    p.add_argument("--seed",type=int,default=42)
    a=p.parse_args()
    rng=random.Random(a.seed)
    base=a.root
    classification=load_data(base/"dataset_stage2",{"train":100,"validation":10,"test":20})
    # As partições C0 mantêm-se intactas: o teste já conhecido é diagnóstico.
    owner={}
    for s,rows in classification.items():
        expected=SPECS[s][0]
        if Counter(r["label"] for r in rows)!=dict.fromkeys(CLASSES,expected):
            raise ValueError("Classificação desequilibrada")
        for r in rows: owner[key(r["question"])]=s
    data={s:[{"task":"classify","question":r["question"],"prompt":prompt(r["question"]),
              "completion":r["label"],"group":"classify_"+r["group"]} for r in classification[s]] for s in SPLITS}
    dropped=Counter()
    # Teste > validação > treino para as novas tarefas, sem alterar C0.
    # Excluir perguntas exatamente iguais que pertençam a outra partição.
    for s in ("test","validation","train"):
        _,ne,na=SPECS[s]
        erows=read_rows(base/"dataset_extracao_v1",s)
        arows=read_rows(base/"dataset_respostas_v1",s)
        validate_counts(erows,{"extract_B":ne,"extract_C":ne})
        validate_counts(arows,{"answer_A":na,"answer_B":na,"answer_C":na})
        replacement={"train":60,"validation":12,"test":18}[s]
        mixed=[]
        for c in "ABC":
            old=[r for r in arows if r["task"]=="answer_"+c]
            rng.shuffle(old)
            mixed.extend(old[:na-replacement])
            mixed.extend(supplement(s,c,replacement,rng))
        for r in erows+mixed:
            k=key(r["question"])
            if k in owner and owner[k]!=s:
                dropped[s+"/"+r["task"]]+=1
                continue
            owner[k]=s
            data[s].append(r)
    seen=set(); groups={}; stats={}
    out=base/"dataset_multitarefa_v1"
    out.mkdir(parents=True,exist_ok=True)
    for s,rows in data.items():
        rng.shuffle(rows)
        counts=Counter(r["task"] for r in rows)
        for t in ("classify","extract_B","extract_C","answer_A","answer_B","answer_C"):
            if not counts[t]: raise ValueError(f"Partição {s} sem {t}")
        for r in rows:
            k=key(r["prompt"])
            if k in seen or groups.setdefault(r["group"],s)!=s:
                raise ValueError("Prompt duplicado ou família partilhada: "+r["prompt"])
            seen.add(k)
            if not r["completion"].strip(): raise ValueError("Resposta vazia")
        target=out/(s+".jsonl")
        tmp=target.with_suffix(".tmp")
        tmp.write_text("".join(json.dumps(r,ensure_ascii=False)+"\n" for r in rows),encoding="utf-8")
        tmp.replace(target)
        stats[s]={"total":len(rows),"tasks":dict(counts),"sha256":hashlib.sha256(target.read_bytes()).hexdigest()}
    manifest={"seed":a.seed,"splits":stats,"dropped_cross_split_exact_questions":dict(dropped),
              "note":"C0 Stage2 preservado. Parte das respostas substituída por contagens/listas. C0 teste já observado; dados sintéticos e sem garantia de independência semântica."}
    (out/"manifest.json").write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding="utf-8")
    a.output.parent.mkdir(parents=True,exist_ok=True)
    tmp=a.output.with_suffix(".tmp")
    here=Path(__file__).parent
    with zipfile.ZipFile(tmp,"w",compression=zipfile.ZIP_DEFLATED) as z:
        for name in ("classificador_c0.py","tools_c1.py","treinar_multitarefa_c0.py"):
            z.write(here/name,name)
        for name in ("train.jsonl","validation.jsonl","test.jsonl","manifest.json"):
            z.write(out/name,"dataset_multitarefa_v1/"+name)
    with zipfile.ZipFile(tmp) as z:
        if z.testzip() is not None: raise ValueError("ZIP corrompido")
    tmp.replace(a.output)
    print(json.dumps(manifest,ensure_ascii=False,indent=2))
    print("PRONTO:",a.output.resolve())
if __name__=="__main__":
    main()
