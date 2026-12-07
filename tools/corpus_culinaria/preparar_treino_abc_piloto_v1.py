#!/usr/bin/env python3
"""Build a small ABC SFT candidate from original questions and synthetic tool fixtures.
No source recipe text, no database access, no Codex calls.
"""
import argparse,hashlib,json,random,re,unicodedata
from pathlib import Path
from collections import Counter
from fractions import Fraction
from tokenizers import Tokenizer
import tools_c1 as c
from gerar_conhecimento_piloto_v1 import HASH

TASKS=("classify","extract_B","extract_C","answer_A","answer_B","answer_C")
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def key(s):return " ".join(unicodedata.normalize("NFKC",s).casefold().split())
def rows(p):return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x.strip()]
def fmt(n):return c.formatar(Fraction(n))
# Manually authored ingredient pools for independent arithmetic fixtures, not scraped recipes.
POOLS=[
    [("g","farinha",100),("ml","leite",100),("","ovos",2),("g","açúcar",25),("g","manteiga",25)],
    [("g","batata",150),("g","cenoura",100),("g","cebola",50),("ml","água",250),("ml","azeite",10)],
    [("g","arroz",80),("g","ervilhas",50),("g","cenoura",60),("ml","água",180),("ml","azeite",10)],
    [("g","massa",100),("g","tomate",100),("g","curgete",80),("g","queijo",30),("ml","azeite",10)],
    [("g","aveia",40),("ml","leite",150),("g","banana",100),("g","iogurte",80),("g","mel",10)],
    [("g","grão-de-bico",120),("g","pepino",80),("g","tomate",80),("g","cebola",30),("ml","azeite",10)],
    [("g","maçã",100),("g","farinha",60),("g","açúcar",20),("g","manteiga",20),("","ovos",2)],
    [("g","lentilhas",80),("g","cenoura",70),("g","tomate",100),("ml","água",250),("ml","azeite",10)],
]
def line(n,u,name):
    return fmt(n)+" "+(u+" de " if u else "")+name
def fixture(lines,servings):
    return {"servings":servings,"ingredients":lines,"ingredient_entries":[{"kind":"numeric","text":t} for t in lines]}
def expected_answer(label,result):
    if label=="A":return "Vais precisar de:\n"+result
    if label=="B":return "As quantidades ajustadas são:\n"+result
    if result=="A quantidade disponível é suficiente.":return "Sim. A quantidade que tens é suficiente."
    m=re.fullmatch(r"Quantidade em falta: (.+)\.",result)
    if not m:raise ValueError("Unexpected C result")
    shortage=m[1]
    if shortage=="1 ovos":shortage="1 ovo"
    return "Não. Precisas de mais "+shortage+"."
def original_fixture(label,param,rng,split,i):
    if label in "AB":
        # Separate arithmetic combinations per split; fixtures have unique signatures globally.
        pool=POOLS[rng.randrange(len(POOLS))]
        servings=rng.choice((2,4,6,8))
        chosen=rng.sample(pool,rng.randint(3,5))
        amounts=[(Fraction(base*rng.randint(1,8),2),u,name) for u,name,base in chosen]
        # Counts stay integral before scaling.
        amounts=[(n if u else Fraction(max(1,int(n))),u,name) for n,u,name in amounts]
        lines=[line(n,u,name) for n,u,name in amounts]
        r=fixture(lines,servings)
        if label=="A":
            result=c.ingredientes(r); assert result=="\n".join(lines)
        else:
            if param=="Dobro da receita":factor=Fraction(2)
            elif param=="Metade da receita":factor=Fraction(1,2)
            else:
                m=re.fullmatch(r"([1-9]\d*) pessoas?",param)
                if not m:raise ValueError("Unsupported B parameter")
                factor=Fraction(int(m[1]),servings)
            result=c.escala(r,param)
            oracle="\n".join(line(n*factor,u,name) for n,u,name in amounts)
            if result!=oracle:raise ValueError("B oracle mismatch")
        return r,result
    m=re.fullmatch(r"Tenho ("+c.NUM+r") (.+)\.",c.normalizar(param))
    if not m:raise ValueError("Unsupported C parameter")
    n=c.numero(m[1]);suffix=m[2]
    u=re.fullmatch(r"(kg|g|mg|l|dl|cl|ml)\s+(?:de\s+)?(.+)",suffix,re.I)
    units={"kg":1000,"g":1,"mg":Fraction(1,1000),"l":1000,"dl":100,"cl":10,"ml":1}
    if u:
        unit,name=u[1].lower(),u[2]
        factor=units[unit];base="g" if unit in ("kg","g","mg") else "ml"
        available=n*factor
        # Construct a new amount, independent of the source recipe.
        # Alternate sufficient/insufficient, with a mix of exact/surplus.
        mode=i%3
        required=available+Fraction(rng.choice((5,10,20,25,50,100))) if mode==0 else available if mode==1 else available/2
        recipe_line=line(required,base,name)
        expected="Quantidade em falta: "+line(required-available,base,name.casefold())+"." if required>available else "A quantidade disponível é suficiente."
    elif re.fullmatch(r"(?:unidades?\s+|unid\.\s+)?ovos?",suffix,re.I) and n.denominator==1:
        name=re.sub(r"^(?:unidades?\s+|unid\.\s+)","",suffix,flags=re.I)
        required=n+rng.choice((1,2,3)) if i%3==0 else n if i%3==1 else max(Fraction(1),n-1)
        recipe_line=line(required,"",name)
        expected="Quantidade em falta: "+fmt(required-n)+" "+name.casefold()+"." if required>n else "A quantidade disponível é suficiente."
    else:raise ValueError("Unsupported C count")
    r=fixture([recipe_line],rng.choice((2,4,6)))
    result=c.falta(r,param)
    if result!=expected:raise ValueError("C oracle mismatch")
    return r,result
def prompt(task,q,result=None):
    if task=="classify":return "Tarefa: Classificar intenção.\nPergunta: "+q+"\nClasse:"
    if task=="extract_B":return "Tarefa: Extrair ajuste de quantidades.\nPergunta: "+q+"\nParâmetro:"
    if task=="extract_C":return "Tarefa: Extrair quantidade disponível e ingrediente.\nPergunta: "+q+"\nParâmetro:"
    return "Tarefa: Responder com base no resultado da ferramenta.\nPergunta: "+q+"\nResultado da ferramenta:\n"+result+"\nResposta:"
def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",default="dados/culinaria/particoes_abc_v1")
    p.add_argument("--tokenizer",default="modelos/ptpt_400m_final/tokenizer.json")
    p.add_argument("--out",default="dados/culinaria/treino_abc_piloto_v1")
    p.add_argument("--train-per-class",type=int,default=1000)
    p.add_argument("--validation-per-class",type=int,default=60)
    p.add_argument("--seed",type=int,default=42)
    a=p.parse_args()
    if min(a.train_per_class,a.validation_per_class)<1:p.error("Contagens invalidas")
    root=Path(a.root);out=Path(a.out);tp=Path(a.tokenizer)
    if sha(tp)!=HASH:raise ValueError("Tokenizer incorreto")
    tok=Tokenizer.from_file(str(tp))
    part=json.loads((root/"resumo.json").read_text())
    for s in ("train","validation","test"):
        f=root/(s+"_perguntas.jsonl")
        if sha(f)!=part["output_sha256"][f.name]:raise ValueError("Hash divergente: "+f.name)
    rng=random.Random(a.seed);seen_questions=set();seen_prompts=set();fixture_splits={};datasets={};reasons=Counter()
    for split,n in (("train",a.train_per_class),("validation",a.validation_per_class)):
        data=rows(root/(split+"_perguntas.jsonl"));outrows=[]
        for label in "ABC":
            pool=[r for r in data if r["label"]==label];rng.shuffle(pool)
            accepted=0
            for row in pool:
                q=row["question"];param=row["parameter"];k=key(q)
                if k in seen_questions:continue
                try:
                    for attempt in range(40):
                        recipe,result=original_fixture(label,param,rng,split,accepted)
                        sig=hashlib.sha256(json.dumps(recipe["ingredients"],ensure_ascii=False,sort_keys=True).encode()).hexdigest()
                        # Never reuse identical synthetic ingredient lists across partitions.
                        if sig not in fixture_splits or fixture_splits[sig]==split:break
                    else:raise ValueError("Synthetic fixture overlap")
                    ans=expected_answer(label,result)
                except (ValueError,AssertionError,ZeroDivisionError) as e:
                    reasons[str(e)]+=1;continue
                tasks=[("classify",label,None)]
                if label!="A":tasks.append(("extract_"+label,param,None))
                tasks.append(("answer_"+label,ans,result))
                prepared=[]
                for task,target,context in tasks:
                    pr=prompt(task,q,context)
                    nt=len(tok.encode(pr,add_special_tokens=False).ids)
                    nc=len(tok.encode(" "+target,add_special_tokens=False).ids)
                    if nt+nc+1>512 or (task!="classify" and (nc+1>128 or nt+128>512)):break
                    if key(pr) in seen_prompts:break
                    r={"task":task,"question":q,"group":row["id"],"prompt":pr,"completion":target,"label":label,"origin":"original_generated_question_and_independent_synthetic_fixture"}
                    if context is not None:r.update(tool_result=context,synthetic_fixture_id=sig)
                    prepared.append(r)
                if len(prepared)!=len(tasks):reasons["context_or_duplicate_prompt"]+=1;continue
                seen_questions.add(k);seen_prompts.update(key(r["prompt"]) for r in prepared)
                fixture_splits[sig]=split;outrows.extend(prepared);accepted+=1
                if accepted==n:break
            if accepted!=n:raise ValueError(f"{split} {label}: {accepted}/{n}; reasons={dict(reasons)}")
        rng.shuffle(outrows);datasets[split]=outrows
    heldout={key(r["question"]) for r in rows(root/"test_perguntas.jsonl")}
    if heldout&seen_questions:raise ValueError("Exact question leakage")
    out.mkdir(parents=True,exist_ok=True)
    manifest={"status":"EXPERIMENTAL_CANDIDATE","training_authorized":False,"seed":a.seed,"tokenizer_sha256":HASH,"source_partitions_sha256":sha(root/"resumo.json"),"tools_sha256":sha(Path(c.__file__)),"splits":{},"rejections":dict(reasons),"limitations":["Original generated questions and minimal factual parameters only; no source recipe lists or tool outputs used","Answer fixtures are synthetic arithmetic examples, not real recipes","Question usage rights must be confirmed before training; all rows remain candidates","Surface partition isolation only, no independent semantic audit","ABC closed-set pilot, no out-of-domain capability"]}
    for split,data in datasets.items():
        f=out/(split+".jsonl")
        f.write_text("".join(json.dumps(r,ensure_ascii=False)+"\n" for r in data),encoding="utf-8")
        manifest["splits"][split]={"rows":len(data),"sha256":sha(f),"tasks":dict(Counter(r["task"] for r in data)),"classification":dict(Counter(r["label"] for r in data if r["task"]=="classify"))}
    (out/"manifest.json").write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(manifest,ensure_ascii=False,indent=2))
if __name__=="__main__":main()
