"""Experiência B isolada. Não altera o MVP nem o SQLite."""
import argparse
import json
import re
import time
from pathlib import Path
from statistics import median
from fractions import Fraction
from contextlib import closing
import sqlite3
import mvp_abc as mvp
import tools_c1 as tools
from avaliar_mvp_abc_massivo import sha, M5B, parameter_eq

CLARIFY="Para quantas pessoas queres preparar a receita, no total?"
UNSUPPORTED="Esta funcionalidade ainda não está disponível."
# Lista pequena e explícita de construções aceites. Fullmatch evita
# interpretar frases adicionais, negações ou numerais compostos.
PATTERNS=[
    r"(?:afinal )?somos (?P<n>\d+) pessoas?",
    r"(?:hoje )?somos (?P<n>\d+) à mesa(?:, ajusta a receita)?",
    r"tenho (?P<n>\d+) pessoas? para jantar(?:[.!?] ajustas)?",
    r"podes adaptar (?:isto|a receita) para (?P<n>\d+) pessoas?",
    r"(?:quero cozinhar|quero preparar isto|faz as contas|dá-me as quantidades|como ficam as quantidades) para (?P<n>\d+) pessoas?",
    r"(?:preciso de servir|só vamos ser) (?P<n>\d+) pessoas?",
    r"para (?P<n>\d+) pessoas?",
]
DOUBLE={"quero fazer o dobro","dobra as quantidades, por favor","vou duplicar a receita","preciso do dobro da receita","faz o dobro da receita","quero o dobro"}
HALF={"faço só metade","quero metade da receita","reduz a receita para metade","dá-me as quantidades para meia receita","quero só metade"}
WORDS={k:v for k,v in mvp.NUM_WORDS.items() if 0<=v<=12}
def direct(q):
    q=" ".join(q.casefold().strip().split()).rstrip(".?!")
    # Apenas números simples, em posição explícita; o fullmatch rejeita
    # "cento e doze", "duzentos e doze", "menos seis", etc.
    q=re.sub(r"\b("+"|".join(WORDS)+r")(?= pessoas?\b| à mesa\b)",lambda m:str(WORDS[m[1]]),q)
    for pattern in PATTERNS:
        m=re.fullmatch(pattern,q)
        if m:
            n=int(m["n"])
            return f"{n} "+("pessoa" if n==1 else "pessoas")
    if q in DOUBLE:return "Dobro da receita"
    if q in HALF:return "Metade da receita"
    return None

def self_test():
    cases=[
        ("Tenho 9 pessoas para jantar. Ajustas?","9 pessoas"),
        ("Afinal somos seis pessoas.","6 pessoas"),
        ("Somos 2 adultos e uma criança.",None),
        ("Somos entre 4 e 6 pessoas.",None),
        ("Afinal vêm mais duas pessoas.",None),
        ("Somos 9, mas só 5 vão comer.",None),
        ("Somos duzentos e doze pessoas.",None),
        ("Somos menos seis pessoas.",None),
        ("Não somos 9 pessoas.",None),
        ("Para 122 pessoas?","122 pessoas"),
        ("Dobra as quantidades, por favor.","Dobro da receita"),
        ("Faço só metade.","Metade da receita"),
        ("Tenho 500 g de frango. Para quantas pessoas dá?",None),
    ]
    for q,w in cases:
        got=direct(q);print("[OK]" if got==w else "[FALHOU]",q,repr(got),flush=True)
        assert got==w
    print("[OK] Controlo da extração:",len(cases),"/",len(cases),flush=True)

# Novos exemplos, sem usar o oráculo para decidir o comportamento.
NEW=[
("Somos 2 adultos e uma criança.",None),
("Somos entre 4 e 6 pessoas.",None),
("Afinal vêm mais duas pessoas.",None),
("Somos 9, mas só 5 vão comer.",None),
("Em vez de 4, somos 6.",None),
("Somos duzentos e doze pessoas.",None),
("Somos menos seis pessoas.",None),
("Não somos 9 pessoas.",None),
("Tenho 500 g de frango. Para quantas pessoas dá?",None),
("Somos nove pessoas.","9 pessoas"),
("Hoje somos 7 à mesa.","7 pessoas"),
("Para 1 pessoa?","1 pessoa"),
("Para 122 pessoas?","LIMIT"),
("Faz o dobro da receita.","Dobro da receita"),
("Quero só metade.","Metade da receita"),
("Vamos jantar a sete.","7 pessoas"),
("Preciso de comida para cinco pessoas.","5 pessoas"),
("Faz para 8, por favor.","8 pessoas"),
("Somos 4 pessoas e temos 500 g de carne.",None),
("Quero metade, ou talvez o dobro.",None),
("Quanto tempo demora a fazer?", "UNSUPPORTED"),
("Qual é a capital de Portugal?", "UNSUPPORTED"),
("Podes encomendar os ingredientes?", "UNSUPPORTED"),
]
def main():
    a=argparse.ArgumentParser()
    a.add_argument("--config",default="relatorios_locais/mvp_abc_massivo_v3/config.json")
    a.add_argument("--model",default="modelos/m5b_abc")
    a.add_argument("--db",default="dados/culinaria/culinaria.sqlite")
    a.add_argument("--out",default="relatorios_locais/experiencia_b_v1")
    a.add_argument("--self-test",action="store_true")
    args=a.parse_args();self_test()
    if args.self_test:return
    cfg=json.loads(Path(args.config).read_text())
    for name,p in [("model_sha",Path(args.model)/"model.safetensors"),("tokenizer_sha",Path(args.model)/"tokenizer.json"),("db_sha",args.db),("mvp_sha",mvp.__file__),("tools_sha",tools.__file__)]:
        if sha(p)!=cfg[name]:raise SystemExit("SHA diferente do V3: "+name)
    if cfg["model_sha"]!=M5B:raise SystemExit("Modelo errado")
    db=Path(args.db).resolve()
    with closing(sqlite3.connect(db.as_uri()+"?mode=ro",uri=True)) as con:
        recipes=[]
        for url in cfg["recipes"]:
            title,payload=con.execute("SELECT title,payload FROM recipes WHERE url=?",(url,)).fetchone()
            recipes.append((title,json.loads(payload)))
    cases=[dict(x) for x in cfg["cases"] if (x["cls"]=="B" and x["kind"] in {"supported","words","limit"}) or x["kind"]=="negative"]
    idx=next(i for i,(_,r) in enumerate(recipes) if r.get("servings")==4)
    for j,(q,p) in enumerate(NEW,1):
        cases.append(dict(id="new-"+str(j),recipe=idx,cls="B" if p!="UNSUPPORTED" else "OTHER",q=q,p=p,kind="new"))
    root=Path(args.out)
    root.mkdir(parents=True,exist_ok=True)
    target=root/"resultados.jsonl"
    if target.exists():raise SystemExit("Usa outra pasta --out para preservar resultados.")
    bot=mvp.Assistant(args.model,"cpu",True)
    results=[]
    print("[OK] Casos:",len(cases),"| três versões",flush=True)
    with target.open("x",encoding="utf-8") as f:
        for i,c in enumerate(cases,1):
            title,r=recipes[c["recipe"]];q=c["q"];kind=c["kind"];p=c["p"]
            t=time.perf_counter();observed,prob=bot.classify(q);ct=time.perf_counter()-t
            t=time.perf_counter();d=direct(q) if observed=="B" else None;dt=time.perf_counter()-t
            llm=None;lt=0;err=None
            if observed=="B":
                t=time.perf_counter()
                try:llm=bot.generate("Tarefa: Extrair ajuste de quantidades.\nPergunta: "+q+"\nParâmetro:")
                except ValueError as exc:err=str(exc)
                lt=time.perf_counter()-t
            expected="unsupported" if kind=="negative" or p=="UNSUPPORTED" else "limit" if kind=="limit" or p=="LIMIT" else "clarify" if p is None else "adjust"
            for version in ("B1","B2","B3"):
                t=time.perf_counter()
                # B3 fallback only executes when deterministic evidence
                # confirms the parameter; otherwise request clarification.
                param=llm if version=="B1" else d if d is not None else llm if version=="B3" else None
                if observed!="B":
                    action="other";answer=UNSUPPORTED
                elif param is None:
                    action="clarify";answer=CLARIFY
                else:
                    error=mvp.guard_b(q,param,r)
                    # In B3, a fallback without a recognized complete
                    # construction cannot authorize a change of doses.
                    if version=="B3" and d is None:
                        action="clarify";answer=CLARIFY
                    elif error==mvp.REFUSE:
                        action="limit";answer=error
                    elif error:
                        action="clarify";answer=CLARIFY
                    else:
                        action="adjust";answer=tools.escala(r,param)
                elapsed=ct+(0 if version=="B1" else dt)+(lt if observed=="B" and (version=="B1" or version=="B3" and d is None) else 0)+time.perf_counter()-t
                correct=(action==expected and (action!="adjust" or parameter_eq(param,p) and answer==tools.escala(r,p)))
                # Non-B routing is not executed in this isolated experiment.
                # A non-B classification is not proof of correct rejection.
                if expected=="unsupported":correct=None if action=="other" else False
                wrong_adjust=action=="adjust" and (expected!="adjust" or not parameter_eq(param,p))
                row=dict(c,version=version,title=title,observed=observed,prob=prob,parameter=param,direct=d,llm=llm,extraction_error=err,expected_action=expected,action=action,correct=correct,wrong_adjust=wrong_adjust,answer=answer,seconds=elapsed)
                results.append(row);f.write(json.dumps(row,ensure_ascii=False)+"\n");f.flush()
                print(f"[{i}/{len(cases)}] {version} | {q} | {observed} | {param} | {action} | correto={correct} | {elapsed:.3f}s",flush=True)
    report={}
    for version in ("B1","B2","B3"):
        report[version]={}
        for kind in sorted({x["kind"] for x in results}):
            rr=[x for x in results if x["version"]==version and x["kind"]==kind]
            scored=[x for x in rr if x["correct"] is not None]
            report[version][kind]=dict(n=len(rr),correct=sum(x["correct"] for x in scored),scored=len(scored),wrong_adjust=sum(x["wrong_adjust"] for x in rr),clarify=sum(x["action"]=="clarify" for x in rr),median_seconds=median(x["seconds"] for x in rr))
    (root/"resumo.json").write_text(json.dumps(report,ensure_ascii=False,indent=2))
    print("===== RESUMO =====\n"+json.dumps(report,ensure_ascii=False,indent=2),flush=True)
    print("Tempos estimados por etapas partilhadas; não são três execuções independentes. B3 usa fallback conservador, sem autorizar ajustes não fundamentados. Pedidos não-B não são executados. Não publicar dados de origem.",flush=True)
if __name__=="__main__":main()
