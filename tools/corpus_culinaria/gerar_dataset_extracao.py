#!/usr/bin/env python3
"""Dataset determinístico para extração B/C, sem Codex nem receitas externas."""
import argparse
from collections import Counter
import json
from pathlib import Path
import random
import re
from fractions import Fraction
from classificador_c0 import key
from tools_c1 import NUM, normalizar, numero

COUNTS={"train":200,"validation":40,"test":60}
SEED=42
WORDS={1:"um",2:"dois",3:"três",4:"quatro",5:"cinco",6:"seis",7:"sete",8:"oito",9:"nove",10:"dez",11:"onze",12:"doze",13:"treze",14:"catorze",15:"quinze",16:"dezasseis",17:"dezassete",18:"dezoito",19:"dezanove",20:"vinte"}
# Cada estrutura linguística pertence a uma só partição.
PEOPLE={
"train":[
"Adapta a receita para {p}.","Quero cozinhar para {p}.","Faz as contas para {p}.",
"E para {p}?","Recalcula os ingredientes para {p}.","Somos {n} ao jantar, ajusta a receita.",
"Preciso de doses para {p}.","Muda as quantidades para {p}.",
"Vão jantar {p}; adapta a receita.","Quero preparar esta receita para {p}.",
"Para {p}, quanto levo de cada ingrediente?","Põe as quantidades para {p}."],
"validation":[
"Consegues dimensionar a receita para {p}?","Vamos ser {n} à mesa. Acerta as doses.",
"Calcula-me as porções para {p}.","Aumenta ou reduz a receita de modo a servir {p}."],
"test":[
"Somos {n} a comer. Que quantidades devo usar?",
"Faz-me uma versão que dê para {p}.","A receita tem de chegar para {p}; ajusta-a.",
"Como ficam as doses se convidar {p}?","Reparte as quantidades da receita para {p}.",
"Queria que rendesse o suficiente para {p}."]
}
# Pedidos curtos de dobro/metade: combinações de formas e modificadores.
FACTORS={
"train":{
2:["Duplica as quantidades","Faz o dobro da receita","Quero duas vezes a receita","Prepara o dobro da dose","Multiplica as doses por dois"],
0:["Reduz tudo a metade","Quero meia receita","Faz metade da dose","Divide as quantidades por dois","Corta as quantidades para metade"]},
"validation":{
2:["Preciso de duplicar a dose","Ajusta a receita para o dobro","Usa duas doses completas"],
0:["Pretendo apenas metade da dose","Recalcula para meia receita","Quero reduzir as doses em cinquenta por cento"]},
"test":{
2:["Faz uma dose dupla","Quero o dobro de cada ingrediente","Calcula o equivalente a duas receitas completas","Passa tudo para o dobro"],
0:["Só quero fazer metade do que está previsto","Calcula a meia dose","Queria ficar com cinquenta por cento das quantidades","Faz apenas uma das duas metades da receita"]}
}
MODIFIERS={
"train":["."," por favor."," para o jantar."," e ajusta os ingredientes."," sff."],
"validation":[", se faz favor."," desta vez."," para hoje."],
"test":[" para o almoço de amanhã."," que é o que me dá jeito."," para esta refeição."]
}
C_TEMPLATES={
"train":[
"Só tenho {a}. Chega?","Tenho {a}. Quanto falta?","Chegam {a}?",
"Restam-me {a}. São suficientes?","Com {a} consigo fazer a receita?",
"Tenho apenas {a}. Preciso de mais?","Dá para esta receita com {a}?",
"Encontrei {a} na despensa. É suficiente?","Só há {a} em casa. Chega?",
"A quantidade que tenho é {a}. Quanto falta para a receita?"],
"validation":[
"Consigo fazer o prato usando apenas {a}?","O que tenho disponível é {a}; preciso de comprar mais?",
"Será que me basta ter {a}?","Tendo {a}, que quantidade ainda me falta?"],
"test":[
"Para esta receita, é suficiente dispor de {a}?","Só me sobraram {a}; chega para o que é pedido?",
"Se eu tiver {a}, ainda preciso de mais?","Na cozinha tenho {a}; quanto falta para completar?",
"Posso contar com {a} ou é preciso mais?","O meu stock é de {a}. É suficiente?"]
}
# Ingredientes de famílias parcialmente distintas, para medir generalização lexical.
COUNT_ING={
"train":[("ovo","ovos","m"),("limão","limões","m"),("cebola","cebolas","f"),("dente de alho","dentes de alho","m"),("gema","gemas","f"),("banana","bananas","f")],
"validation":[("clara","claras","f"),("tomate","tomates","m"),("ovo","ovos","m")],
"test":[("batata","batatas","f"),("laranja","laranjas","f"),("maçã","maçãs","f"),("ovo","ovos","m")]}
MASS_ING={
"train":["farinha","açúcar","manteiga","arroz","chocolate","aveia"],
"validation":["amêndoas","farinha","cacau"],
"test":["massa","queijo","açúcar","lentilhas","farinha"]}
VOL_ING={
"train":["leite","água","azeite","caldo","natas"],
"validation":["vinagre","leite","sumo de limão"],
"test":["sumo de laranja","caldo de legumes","leite","óleo"]}
# forma falada, número canónico, unidade canónica
MASS=[("50 g","50","g"),("cem gramas","100","g"),("150 gramas","150","g"),
("duzentos gramas","200","g"),("250g","250","g"),("meio quilo","0,5","kg"),
("1/2 kg","0,5","kg"),("0,25 kg","0,25","kg"),("um quilo","1","kg"),
("um quilo e meio","1,5","kg"),("750 g","750","g"),("300 gramas","300","g")]
VOLUME=[("50 ml","50","ml"),("cem mililitros","100","ml"),("250ml","250","ml"),
("meio litro","0,5","l"),("1/2 l","0,5","l"),("0,75 l","0,75","l"),
("um litro","1","l"),("um litro e meio","1,5","l"),
("200 ml","200","ml"),("quinhentos mililitros","500","ml"),("300 ml","300","ml"),("2 l","2","l")]

def number_word(n,gender):
    return {1:"uma",2:"duas"}.get(n,WORDS[n]) if gender=="f" else WORDS[n]

def row(task,q,target,family,subtype):
    heading="Extrair parâmetros de ajuste" if task=="B" else "Extrair quantidade disponível"
    return {"task":"extract_"+task,"question":q,"prompt":"Tarefa: "+heading+".\nPergunta: "+q+"\nParâmetros:",
            "completion":target,"group":task+"_"+family,"subtype":subtype}

def balanced_take(pool,n,rng):
    # Alternar famílias: não selecionar apenas uma estrutura de frase.
    bins={}
    for r in pool: bins.setdefault(r["group"],[]).append(r)
    for rs in bins.values(): rng.shuffle(rs)
    groups=list(bins); rng.shuffle(groups)
    out=[]; seen=set()
    while len(out)<n:
        added=False
        for g in groups:
            while bins[g]:
                r=bins[g].pop(); k=key(r["question"])
                if k in seen: continue
                seen.add(k); out.append(r); added=True; break
            if len(out)==n: break
        if not added: raise ValueError(f"Pool insuficiente: {len(out)}/{n}")
    return out

def make_b(split,n,rng):
    pool=[]
    for i,template in enumerate(PEOPLE[split]):
        for value in range(2,21):
            for digits in (False,True):
                p=(str(value) if digits else number_word(value,"f"))+" pessoas"
                num=str(value) if digits else WORDS[value]
                pool.append(row("B",template.format(p=p,n=num),f"{value} pessoas",f"{split}_pessoas_{i}","pessoas"))
    each=20 if split=="train" else 8 if split=="validation" else 12
    out=balanced_take(pool,n-2*each,rng)
    for factor,subtype,target in [(2,"dobro","Dobro da receita"),(0,"metade","Metade da receita")]:
        pool=[row("B",t+s,target,f"{split}_{subtype}_{i}",subtype) for i,t in enumerate(FACTORS[split][factor]) for s in MODIFIERS[split]]
        out.extend(balanced_take(pool,each,rng))
    return out

def make_c(split,n,rng):
    amounts={"unidade":[],"massa":[],"volume":[]}
    for singular,plural,gender in COUNT_ING[split]:
        for v in range(1,11):
            ingredient=singular if v==1 else plural
            for repr_ in (str(v),number_word(v,gender)):
                amounts["unidade"].append((repr_+" "+ingredient,str(v)+" "+ingredient))
    for subtype,forms,ingredients in [("massa",MASS,MASS_ING[split]),("volume",VOLUME,VOL_ING[split])]:
        for spoken,canonical,unit in forms:
            for ing in ingredients:
                amounts[subtype].append((spoken+" de "+ing,canonical+" "+unit+" de "+ing))
    out=[]
    for i,(subtype,items) in enumerate(amounts.items()):
        pool=[]
        for j,t in enumerate(C_TEMPLATES[split]):
            for spoken,canonical in items:
                pool.append(row("C",t.format(a=spoken),"Tenho "+canonical+".",f"{split}_{subtype}_{j}",subtype))
        count=n//3+(i<n%3)
        out.extend(balanced_take(pool,count,rng))
    return out

def validate(data):
    seen=set(); groups={}
    for split,rows in data.items():
        assert Counter(r["task"] for r in rows)=={"extract_B":COUNTS[split],"extract_C":COUNTS[split]}
        for r in rows:
            k=key(r["question"])
            if k in seen or groups.setdefault(r["group"],split)!=split:
                raise ValueError("Duplicado ou família partilhada: "+r["question"])
            seen.add(k)
            target=r["completion"]
            if r["task"]=="extract_B":
                if target not in {"Dobro da receita","Metade da receita"} and not re.fullmatch(r"[1-9]\d* pessoas",target):
                    raise ValueError(target)
            else:
                m=re.fullmatch(r"Tenho ("+NUM+r") (.+)\.",normalizar(target))
                if not m or numero(m[1])<0: raise ValueError(target)
            if not r["prompt"].endswith("\nParâmetros:"): raise ValueError("Prompt inválido")
    return len(seen)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out",type=Path,default=Path("dados/culinaria/classificador_c0/dataset_extracao_v1"))
    p.add_argument("--seed",type=int,default=SEED)
    a=p.parse_args()
    rng=random.Random(a.seed); data={}
    for split,n in COUNTS.items():
        rows=make_b(split,n,rng)+make_c(split,n,rng)
        rng.shuffle(rows); data[split]=rows
    total=validate(data)
    a.out.mkdir(parents=True,exist_ok=True)
    stats={}
    for split,rows in data.items():
        dest=a.out/(split+".jsonl"); tmp=dest.with_suffix(".tmp")
        tmp.write_text("".join(json.dumps(r,ensure_ascii=False)+"\n" for r in rows),encoding="utf-8")
        tmp.replace(dest)
        stats[split]={"total":len(rows),"tasks":dict(Counter(r["task"] for r in rows)),"subtypes":dict(Counter(r["subtype"] for r in rows))}
    (a.out/"manifest.json").write_text(json.dumps({"seed":a.seed,"total":total,"splits":stats,"note":"Sintético; famílias de frases separadas; não valida a execução semântica da tool nem a tokenização."},ensure_ascii=False,indent=2),encoding="utf-8")
    print(json.dumps(stats,ensure_ascii=False,indent=2))
    print("PRONTO:",a.out,"—",total,"exemplos, zero chamadas Codex.")
if __name__=="__main__":
    main()
