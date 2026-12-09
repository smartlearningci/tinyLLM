"""B4: o LLM interpreta; Python verifica evidência numérica, não frases completas.
Experiência isolada, reutiliza as inferências registadas em B1. Sem GPU/novo treino.
"""
import argparse,json,re,time
from pathlib import Path
from statistics import median
from collections import Counter
import experimentar_extracao_b as old
import mvp_abc as mvp
import tools_c1 as tools
from fractions import Fraction
import sqlite3
from contextlib import closing

WORDS=dict(mvp.NUM_WORDS)
# Reconhecer também componentes de numerais que não suportamos converter.
COMPOUND=set("duzentos duzentas trezentos trezentas quatrocentos quatrocentas quinhentos quinhentas seiscentos seiscentas setecentos setecentas oitocentos oitocentas novecentos novecentas milhão milhões milhar milhares".split())
# Salvaguardas de risco, não gramática de intenções. Não provam significado.
RISK=re.compile(r"\b(?:não|nem|menos|mais|entre|ou|talvez|cerca|aproximadamente|adultos?|crianças?|bebés?|convidados? extra|faltam|sobram|exceto|excepto|sem|apenas mais|em vez|hora[s]?|minuto[s]?|kg|g|ml|litros?|gramas?|quilos?|euros?|doses? extra)\b",re.I)
FACTOR={"dobro":"Dobro da receita","dobrar":"Dobro da receita","dobra":"Dobro da receita","duplicar":"Dobro da receita","duplica":"Dobro da receita","metade":"Metade da receita","meia":"Metade da receita"}
def evidence(q):
    q=q.casefold()
    tokens=re.findall(r"\d+(?:[.,/]\d+)*|[^\W\d_]+",q)
    nums=[];unknown=[]
    for t in tokens:
        if t in WORDS:nums.append(WORDS[t])
        elif t in COMPOUND:unknown.append(t)
        elif t[0].isdigit():
            if t.isdecimal() and len(t)<=9:nums.append(int(t))
            else:unknown.append(t)
    factors=[FACTOR[t] for t in tokens if t in FACTOR]
    risks=[m.group() for m in RISK.finditer(q)]
    if re.search(r"[-−+]\s*(?:\d|\w+)",q): # only signed numerals, not hyphenated words
        if re.search(r"(?<!\w)[-−+]\s*(?:\d|"+ "|".join(WORDS)+r"\b)",q):risks.append("sinal")
    return dict(numbers=nums,unknown=unknown,factors=factors,risks=risks)
def canonical(p):
    if not isinstance(p,str):return None
    p=p.strip().casefold().rstrip(".").strip()
    if p in ("dobro da receita","metade da receita"):return p.capitalize()
    m=re.fullmatch(r"(\d{1,9})(?: pessoas?)?",p)
    if m:
        n=int(m[1]);return f"{n} "+("pessoa" if n==1 else "pessoas")
    return None

def decide(q,p,observed,recipe):
    ev=evidence(q);param=canonical(p)
    if observed!="B":return "other",None,"classificação não-B",ev
    if ev["risks"] or ev["unknown"] or len(ev["numbers"])+len(ev["factors"])!=1:
        return "clarify",None,"evidência ambígua ou insuficiente",ev
    if ev["numbers"]:
        n=ev["numbers"][0]
        if not 1<=n<=mvp.MAX_PEOPLE:return "limit",None,"limite numérico",ev
        wanted=f"{n} "+("pessoa" if n==1 else "pessoas")
    else:wanted=ev["factors"][0]
    if param!=wanted:return "clarify",None,"divergência ou extração ausente",ev
    # Validar o parâmetro concordante, não reinterpretar a frase.
    servings=str(recipe.get("servings",""))
    if not re.fullmatch(r"[1-9]\d*",servings):return "clarify",None,"doses originais desconhecidas",ev
    if wanted in FACTOR.values():
        n=int(servings)*(2 if wanted=="Dobro da receita" else Fraction(1,2))
        if not 1<=n<=mvp.MAX_PEOPLE:return "limit",None,"limite de doses",ev
    return "adjust",wanted,"concordância numérica/operador",ev

def self_test():
    r={"servings":4}
    cases=[
        ("Vamos jantar a sete.","7.","adjust"),
        ("Tenho 9 pessoas para jantar. Ajustas?","10 pessoas","clarify"),
        ("Não somos 9 pessoas.","9 pessoas","clarify"),
        ("Somos 2 adultos e uma criança.","2 pessoas","clarify"),
        ("Somos duzentos e doze pessoas.","12 pessoas","clarify"),
        ("Somos menos seis pessoas.","6 pessoas","clarify"),
        ("Para 122 pessoas?","12 pessoas","limit"),
        ("Faz para 8, por favor.","8 pessoas","adjust"),
        ("Quero metade, ou talvez o dobro.","Dobro da receita","clarify"),
        ("Dobra as quantidades, por favor.","Dobro da receita","adjust"),
        ("Tenho 500 g de frango. Para quantas pessoas dá?","5 pessoas","clarify"),
        ("Vamos jantar às sete.","7 pessoas","adjust"), # intentional counterexample: numeric agreement cannot distinguish time
    ]
    for q,p,w in cases:
        got,_,why,ev=decide(q,p,"B",r)
        print("[OK]" if got==w else "[FALHOU]",q,got,why,ev,flush=True)
        assert got==w
    print("[AVISO] Último caso demonstra limitação semântica, NÃO é um acerto funcional.",flush=True)

def main():
    a=argparse.ArgumentParser()
    a.add_argument("--previous",default="relatorios_locais/experiencia_b_v1/resultados.jsonl")
    a.add_argument("--config",default="relatorios_locais/mvp_abc_massivo_v3/config.json")
    a.add_argument("--db",default="dados/culinaria/culinaria.sqlite")
    a.add_argument("--model",default="modelos/m5b_abc")
    a.add_argument("--out",default="relatorios_locais/experiencia_b_v2")
    a.add_argument("--self-test",action="store_true")
    args=a.parse_args();self_test()
    if args.self_test:return
    cfg=json.loads(Path(args.config).read_text())
    for name,p in [("db_sha",args.db),("model_sha",Path(args.model)/"model.safetensors"),("tokenizer_sha",Path(args.model)/"tokenizer.json"),("mvp_sha",mvp.__file__),("tools_sha",tools.__file__)]:
        if old.sha(p)!=cfg[name]:raise SystemExit("SHA diferente do V3: "+name)
    rows=[json.loads(line) for line in Path(args.previous).read_text().splitlines()]
    base=[x for x in rows if x["version"]=="B1"]
    assert len(base)==902 and len({x["id"] for x in base})==902
    fixed={x["id"]:x for x in cfg["cases"]}
    for x in base:
        if x["kind"]!="new":
            assert all(x[k]==fixed[x["id"]][k] for k in ("q","p","recipe","kind","cls"))
    root=Path(args.out);root.mkdir(parents=True,exist_ok=True)
    target=root/"resultados.jsonl"
    if target.exists():raise SystemExit("Usa outra pasta --out.")
    db=Path(args.db).resolve()
    with closing(sqlite3.connect(db.as_uri()+"?mode=ro",uri=True)) as con:
        recipes=[json.loads(con.execute("SELECT payload FROM recipes WHERE url=?",(url,)).fetchone()[0]) for url in cfg["recipes"]]
    results=[]
    def evaluate(x):
        r=recipes[x["recipe"]];q=x["q"];t=time.perf_counter()
        action,param,why,ev=decide(q,x["llm"],x["observed"],r)
        expected=x["expected_action"]
        answer=tools.escala(r,param) if action=="adjust" else mvp.REFUSE if action=="limit" else old.CLARIFY if action=="clarify" else old.UNSUPPORTED
        correct=action==expected and (action!="adjust" or old.parameter_eq(param,x["p"]) and answer==tools.escala(r,x["p"]))
        if expected=="unsupported":correct=None if action=="other" else False
        return dict(x,version="B4",action=action,parameter=param,reason=why,evidence=ev,answer=answer,correct=correct,wrong_adjust=action=="adjust" and (expected!="adjust" or not old.parameter_eq(param,x["p"])),verification_seconds=time.perf_counter()-t,seconds=None)
    # Additional challenge set: fresh inference only for these cases.
    extra=[
        ("Vamos jantar às sete.",None),("Somos sete ao jantar.","7 pessoas"),
        ("Hoje jantamos a nove.","9 pessoas"),("A receita é para quatro, somos seis.",None),
        ("Tenho nove convidados.","9 pessoas"),("Preciso de servir sete.","7 pessoas"),
        ("Só tenho 8 ovos.",None),("Quanto tempo demora para 4 pessoas?",None),
        ("Somos seis, mas não sei se todos comem.",None),("Somos 4 adultos e 2 crianças.",None),
        ("Faz para 3.","3 pessoas"),("Quero preparar isto para vinte pessoas.","LIMIT"),
        ("Afinal não somos sete.",None),("Somos 2,5 pessoas.",None),
        ("Quero 7 porções.","7 pessoas"),("Somos sete mais dois.",None),
    ]
    idx=next(i for i,r in enumerate(recipes) if r.get("servings")==4)
    bot=mvp.Assistant(args.model,"cpu",True)
    with target.open("x",encoding="utf-8") as f:
        for i,x in enumerate(base,1):
            y=evaluate(x);results.append(y);f.write(json.dumps(y,ensure_ascii=False)+"\n")
            if not y["correct"]:print("[DIAGNÓSTICO]",x["q"],y["evidence"],x["llm"],y["action"],y["reason"],flush=True)
        for i,(q,p) in enumerate(extra,1):
            observed,prob=bot.classify(q);llm=None
            if observed=="B":
                try:llm=bot.generate("Tarefa: Extrair ajuste de quantidades.\nPergunta: "+q+"\nParâmetro:")
                except ValueError:pass
            x=dict(id="challenge-"+str(i),recipe=idx,q=q,p=p,kind="challenge",observed=observed,prob=prob,llm=llm,expected_action="clarify" if p is None else "limit" if p=="LIMIT" else "adjust")
            y=evaluate(x);results.append(y);f.write(json.dumps(y,ensure_ascii=False)+"\n");f.flush()
            print("[NOVO]",q,observed,llm,y["action"],y["correct"],y["evidence"],flush=True)
    report={}
    for kind in sorted({x["kind"] for x in results}):
        rr=[x for x in results if x["kind"]==kind]
        report[kind]=dict(n=len(rr),correct=sum(x["correct"] is True for x in rr),scored=sum(x["correct"] is not None for x in rr),wrong_adjust=sum(x["wrong_adjust"] for x in rr),clarify=sum(x["action"]=="clarify" for x in rr),median_verification_seconds=median(x["verification_seconds"] for x in rr))
    (root/"resumo.json").write_text(json.dumps(report,ensure_ascii=False,indent=2))
    print("===== B4 =====\n"+json.dumps(report,ensure_ascii=False,indent=2),flush=True)
    print("Inferências anteriores reutilizadas; não mede latência integral. Concordância não é probabilidade calibrada. Casos novos exploratórios.",flush=True)
if __name__=="__main__":main()
