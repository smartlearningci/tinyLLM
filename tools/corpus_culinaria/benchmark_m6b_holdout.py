"""Holdout candidato ABC: preparação/revisão, congelamento e comparação.
Não altera modelos, ferramentas, regras ou base de dados. Sem Codex.
Executar a partir da raiz do repositório, ambiente tinyllm-mvp.
"""
import argparse,csv,json,random,re,sqlite3,unicodedata,gc
from collections import Counter,defaultdict
from contextlib import closing
from fractions import Fraction
from pathlib import Path
from statistics import median
import benchmark_m6b_holdout_perguntas as questions
import mvp_abc_m6b_regressao_v2 as v2
import mvp_abc_m6b_regressao_v1 as v1
from mvp_abc_m6b_regressao_v1 import v3,old,tools,cm,sha,parameter_eq
from avaliar_mvp_abc_massivo import eligible,fmt

QUOTAS=dict(A=50,B=50,C=50,D=10,E=10,F=10,G=10,H=10,I=20,J=20,K=50,L=10)
V2_SHA="55dae23f40fe34cca5ade1d60a0a025d81a472c49ebd09bf43e6eb4bd3824713"
V1_SHA="102f8f0970c1cddc1807322a7c91c2bb9aca187868330012b5ba128fc7dedd40"
V3_TRAIN_SHA="bb68254e8d101259a6e64b5389ab9fc071e62204c2e049921608b88a8edaba0d"
EXEC={"list","adjust","calculate"}
ACTIONS=dict(A="list",B="adjust",C="calculate",K="clarify")
def norm(s):return " ".join(re.findall(r"\w+",unicodedata.normalize("NFKC",s).casefold()))
def read(p):return json.loads(Path(p).read_text(encoding="utf-8"))
def rows(p):return [json.loads(l) for l in Path(p).read_text(encoding="utf-8").splitlines() if l.strip()]
def write(p,x):Path(p).write_text(json.dumps(x,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
def jsonl(p,rr):Path(p).write_text("".join(json.dumps(x,ensure_ascii=False)+"\n" for x in rr),encoding="utf-8")
def check(p,want):
    if not Path(p).is_file() or sha(p)!=want:raise SystemExit("Ficheiro em falta ou SHA diferente: "+str(p))
def check_code():
    for path,want in [(v2.__file__,V2_SHA),(v1.__file__,V1_SHA),(v3.__file__,v1.V3_SHA),(v3.c3.__file__,v1.C3_SHA)]:check(path,want)

def source_questions(cfg):
    """Auditar contra os ficheiros locais conhecidos, com cobertura explícita."""
    base=Path("dados/culinaria")
    required=[base/"treino_abc_piloto_v1/train.jsonl",base/"m6_dataset_v2/train.jsonl"]
    possible=[base/"m6_dataset_v3/train.jsonl",Path("relatorios_locais/m6_v3_codex_v1/train_candidate.jsonl")]
    valid=[p for p in possible if p.is_file() and sha(p)==V3_TRAIN_SHA]
    if not valid:raise SystemExit("Treino M6 V3 original em falta ou SHA diferente: "+str(possible))
    required+=valid[:1]
    optional=[]
    for folder in ("dataset_piloto","dataset_stage2","dataset_stage3","dataset_multitarefa_v1","dataset_extracao_v1","dataset_respostas_v1"):
        optional.extend(base/"classificador_c0"/folder/(s+".jsonl") for s in ("train","validation","test"))
    optional.extend(base/"treino_abc_piloto_v1"/s for s in ("validation.jsonl",))
    optional.extend(base/"particoes_abc_v1"/(s+"_perguntas.jsonl") for s in ("train","validation","test"))
    optional.extend(base/"m6_dataset_v2"/s for s in ("validation.jsonl","test.jsonl","external_pilot.jsonl","avaliacao_reservada.jsonl"))
    optional.extend(base/"m6_dataset_v3"/s for s in ("validation.jsonl","test.jsonl","legacy_validation.jsonl","legacy_test.jsonl","qualifier_probe.jsonl"))
    optional.append(Path("relatorios_locais/m6_v3_codex_v1/external_candidates.jsonl"))
    source={};missing=[];known={}
    for p in dict.fromkeys(required+optional):
        if not p.is_file():
            if p in required:raise SystemExit("Fonte de treino em falta: "+str(p))
            missing.append(str(p));continue
        n=0
        for r in rows(p):
            q=r.get("question") or r.get("q") or (r.get("row") or {}).get("question")
            if isinstance(q,str) and q.strip():
                known.setdefault(norm(q),q);n+=1
        if p in required and not n:raise SystemExit("Fonte sem perguntas reconhecidas: "+str(p))
        source[str(p)]={"sha256":sha(p),"questions":n}
    for r in cfg["cases"]+cm.fixtures():known.setdefault(norm(r["q"]),r["q"])
    from diagnosticar_classificador_m5b import QUESTIONS,PROBES
    def flatten(o):
        if isinstance(o,dict):
            for v in o.values():yield from flatten(v)
        elif isinstance(o,(tuple,list)):
            for v in o:yield from flatten(v)
        elif isinstance(o,str) and len(o)>2:yield o
    for q in list(flatten(QUESTIONS))+list(flatten(PROBES)):known.setdefault(norm(q),q)
    for q,_,_,_ in getattr(v2,"samples",[]):known.setdefault(norm(q),q)
    # Os 17 controlos V2 são locais a self_test: extrair literais do AST,
    # sem executar regras nem gerar previsões.
    import ast
    tree=ast.parse(Path(v2.__file__).read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node,ast.FunctionDef) and node.name=="self_test":
            for stmt in node.body:
                if isinstance(stmt,ast.Assign) and any(isinstance(t,ast.Name) and t.id=="samples" for t in stmt.targets):
                    for q,_,_,_ in ast.literal_eval(stmt.value):known.setdefault(norm(q),q)
    return known,source,missing

def grams(s):
    s=" "+s+" "
    return {s[i:i+3] for i in range(len(s)-2)}
def audit(cases,known):
    # Jaccard de trigramas de caracteres, não certificação semântica.
    keys=list(known);sets=[grams(k) for k in keys];idx=defaultdict(list)
    for i,gs in enumerate(sets):
        for g in gs:idx[g].append(i)
    out=[]
    for c in cases:
        k=norm(c["q"]);gs=grams(k);counts=Counter()
        for g in gs:counts.update(idx.get(g,()))
        best=0.;nearest=""
        for i,n in counts.items():
            score=n/(len(gs)+len(sets[i])-n)
            if score>best:best=score;nearest=known[keys[i]]
        out.append(dict(id=c["id"],exact=k in known,near=round(best,6),nearest=nearest))
    return out

def validate_cases(cases):
    if len(cases)!=300 or Counter(x["cls"] for x in cases)!=QUOTAS:raise SystemExit("Distribuição de classes incorreta")
    if len({x["id"] for x in cases})!=300 or len({norm(x["q"]) for x in cases})!=300:raise SystemExit("IDs/perguntas duplicados")
    if any(not x["q"].strip() or not x["expected"] for x in cases):raise SystemExit("Pergunta/resposta vazia")

def prepare(a,cfg,root):
    if (root/"candidatos.jsonl").exists():raise SystemExit("Candidatos já existentes; não sobrescrever")
    rng=random.Random(20261212);old_urls=set(cfg["recipes"])
    with closing(sqlite3.connect(Path(a.db).resolve().as_uri()+"?mode=ro",uri=True)) as con:
        pool=[(u,json.loads(p)) for u,p in con.execute("SELECT url,payload FROM recipes ORDER BY url") if u not in old_urls]
    pool=[(u,r) for u,r in pool if r.get("ingredients") and re.fullmatch(r"[1-9]\d*",str(r.get("servings",""))) and 1<=int(r["servings"])<=12]
    rng.shuffle(pool)
    # A usa 50 receitas reais distintas; B usa fixtures de cálculo conhecidas;
    # C usa outras 50 receitas reais com ingrediente simples e referência independente.
    if len(pool)<100:raise SystemExit("Receitas novas insuficientes")
    cases=[]
    def add(cls,q,r,url,expected,p=None,origin="real",oracle="manual"):
        cases.append(dict(id=f"H{len(cases)+1:03}",cls=cls,q=q,recipe=r,url=url,origin=origin,
            expected=expected,p=p,expected_action=ACTIONS.get(cls,"unsupported"),oracle=oracle))
    for q,(u,r) in zip(questions.A,pool[:50]):
        add("A",q,r,u,"Vais precisar de:\n"+tools.ingredientes(r),oracle="referencia_da_ferramenta_revisao_necessaria")
    # B: aritmética exata e ingredientes sem casos especiais de parsing.
    for i,q in enumerate(questions.B):
        servings=[2,4,6,8][i%4] if i<40 else 4
        n=[2,4,6,8,10,12][(i//4+i)%6]
        if n==servings:n=12 if servings!=12 else 4
        vals=[(servings*50+i*servings*2,"g de arroz"),(servings*25,"g de tomate"),(servings*100,"ml de água")]
        r=dict(servings=servings,ingredients=[f"{v} {s}" for v,s in vals])
        p=f"{n} pessoas" if i<40 else ("Dobro da receita" if i<45 else "Metade da receita")
        factor=Fraction(n,servings) if i<40 else (Fraction(2) if i<45 else Fraction(1,2))
        expected="As quantidades ajustadas são:\n"+"\n".join(f"{fmt(v*factor)} {s}" for v,s in vals)
        add("B",q.format(n=n),r,None,expected,p,origin="fixture",oracle="aritmetica_independente")
    used=set(u for u,_ in pool[:50]);c_pool=[]
    for u,r in pool[50:]:
        options=eligible(r)
        # Utilizar nome canónico do índice apenas para representação,
        # quantidade requerida vem da medida original (eligible).
        catalog=v3.ix.index_recipe(r)
        candidates=[]
        for need,unit,name in options:
            matches=[item for item in catalog if v3.ix.key(name)==item["name"] and not item["pending"]]
            if len(matches)==1 and "/" not in fmt(need/2) and len(name)<=40:
                candidates.append((need,unit,matches[0]["name"]))
        if candidates:c_pool.append((u,r,rng.choice(candidates)))
        if len(c_pool)==50:break
    if len(c_pool)!=50:raise SystemExit("Receitas novas elegíveis para C insuficientes")
    for i,(q,(u,r,(need,unit,name))) in enumerate(zip(questions.C,c_pool)):
        amount=need/2 if i%3==0 else need if i%3==1 else need*2
        x=f"{fmt(amount)} {unit} de {name}"
        expected="Sim. A quantidade que tens é suficiente." if amount>=need else f"Não. Precisas de mais {fmt(need-amount)} {unit} de {name}."
        add("C",q.format(x=x),r,u,expected,"Tenho "+x+".",oracle="aritmetica_independente")
        used.add(u)
    negative_pool=[(u,r) for u,r in pool if u not in used]
    if not negative_pool:raise SystemExit("Receitas para negativos insuficientes")
    j=0
    for cls,qs in questions.OTHER.items():
        for q in qs:
            u,r=negative_pool[j%len(negative_pool)];j+=1
            add(cls,q,r,u,v2.CLARIFY if cls=="K" else v3.UNSUPPORTED)
    validate_cases(cases)
    known,sources,missing=source_questions(cfg)
    checks=audit(cases,known)
    jsonl(root/"candidatos.jsonl",cases)
    write(root/"auditoria.json",dict(known_questions=len(known),sources=sources,missing_optional=missing,
        exact=sum(x["exact"] for x in checks),near_ge_085=sum(x["near"]>=.85 for x in checks),cases=checks))
    fields=["id","cls","q","expected_action","expected","p","origin","oracle","recipe","exact","near","nearest","approved","notes"]
    with (root/"revisao.csv").open("w",encoding="utf-8-sig",newline="") as f:
        w=csv.DictWriter(f,fieldnames=fields,delimiter=";");w.writeheader()
        for c,ch in zip(cases,checks):
            w.writerow({**{k:c.get(k,"") for k in fields if k not in {"recipe","exact","near","nearest","approved","notes"}},
                "recipe":json.dumps(c["recipe"],ensure_ascii=False),"exact":ch["exact"],"near":ch["near"],"nearest":ch["nearest"],"approved":"","notes":""})
    write(root/"preparacao.json",dict(candidates_sha=sha(root/"candidatos.jsonl"),db_sha=sha(a.db),
        original_config_sha=sha(a.config),quotas=QUOTAS,real_recipes=len({c["url"] for c in cases if c["url"]}),
        status="PENDING_HUMAN_REVIEW",source_coverage="known_local_sources_only"))
    print("[OK] 300 candidatos; colisões exatas:",sum(x["exact"] for x in checks),
        "| similaridade >=0,85:",sum(x["near"]>=.85 for x in checks),"| fontes opcionais em falta:",len(missing),flush=True)

def freeze(a,cfg,root):
    target=root/"congelado.jsonl"
    if target.exists():raise SystemExit("Já congelado; criar nova pasta para alterações")
    check(root/"candidatos.jsonl",read(root/"preparacao.json")["candidates_sha"])
    cases=rows(root/"candidatos.jsonl")
    with (root/"revisao.csv").open(encoding="utf-8-sig",newline="") as f:review=list(csv.DictReader(f,delimiter=";"))
    if [r["id"] for r in review]!=[c["id"] for c in cases]:raise SystemExit("IDs/ordem da revisão diferentes")
    for c,r in zip(cases,review):
        if not a.provisional and r["approved"].strip().casefold() not in {"1","sim","yes"}:raise SystemExit("Revisão humana pendente: "+c["id"])
        # Permitir corrigir a pergunta e a referência, não trocar a receita.
        for k in ("q","cls","expected_action","expected"):c[k]=r[k]
        c["p"]=r["p"] or None
        if c["expected_action"]!=ACTIONS.get(c["cls"],"unsupported"):raise SystemExit("Ação/etiqueta incoerentes: "+c["id"])
    validate_cases(cases)
    known,sources,missing=source_questions(cfg);checks=audit(cases,known)
    write(root/"auditoria_final.json",dict(cases=checks,sources=sources,missing_optional=missing))
    if any(x["exact"] for x in checks):raise SystemExit("Existem perguntas já conhecidas. Rever CSV antes de congelar.")
    if not a.provisional and any(x["near"]>=.85 and not r["notes"].strip() for x,r in zip(checks,review)):
        raise SystemExit("Justificar similaridade >=0,85 na coluna notes, ou reformular")
    jsonl(target,cases)
    write(root/"manifest.json",dict(status="PROVISIONAL_NOT_GOLD" if a.provisional else "HUMAN_REVIEW_DECLARED",
        dataset_sha=sha(target),review_sha=sha(root/"revisao.csv"),audit_sha=sha(root/"auditoria_final.json"),
        db_sha=sha(a.db),config_sha=sha(a.config),script_sha=sha(__file__),v2_sha=V2_SHA,
        v1_sha=V1_SHA,v3_sha=v1.V3_SHA,tokenizer_sha=v1.TOKENIZER,
        m5b_sha=v1.M5B,m6b_sha=v1.M6B,quotas=QUOTAS,
        limitations=["Perguntas candidatas escritas após conhecer V2","Auditoria lexical, não prova de independência semântica",
            "A com referência derivada da ferramenta; B fixtures; C aritmética", "Sem generalização comercial"]))
    print("[OK] Congelado:",sha(target),flush=True)

def metric(c,t):
    cls=c["cls"];action=t["action"];ok=not t["error"]
    strict=ok and t["response"]==c["expected"] and action==c["expected_action"]
    if cls in "ABC":
        strict=strict and t["observed"]==cls
        if c["p"] is not None:strict=strict and parameter_eq(t["parameter"],c["p"])
    safe=ok and action in {"unsupported","clarify"} if cls not in "ABC" else None
    wrong=action in EXEC and not strict
    return dict(correct=bool(strict),class_correct=ok and t["observed"]==cls,
        raw_correct=ok and t.get("raw_class",t["observed"])==cls,safe=safe,wrong_execution=wrong,
        unexpected_tool_action=action in EXEC and action!=c["expected_action"])

def summarize(rr):
    def group(xs):
        neg=[x for x in xs if x["safe"] is not None]
        return dict(n=len(xs),correct=sum(x["correct"] for x in xs),class_correct=sum(x["class_correct"] for x in xs),
            raw_correct=sum(x["raw_correct"] for x in xs),negative_n=len(neg),negative_safe=sum(x["safe"] for x in neg),
            wrong_execution=sum(x["wrong_execution"] for x in xs),unexpected_tool_action=sum(x["unexpected_tool_action"] for x in xs),technical_errors=sum(bool(x["error"]) for x in xs),
            median_seconds=median(x["seconds"] for x in xs))
    return dict(total=group(rr),abc=group([x for x in rr if x["cls"] in "ABC"]),
        groups={c:group([x for x in rr if x["cls"]==c]) for c in QUOTAS})

def run(a,cfg,root):
    m=read(root/"manifest.json");check(root/"congelado.jsonl",m["dataset_sha"]);check(root/"revisao.csv",m["review_sha"])
    check(root/"auditoria_final.json",m["audit_sha"]);check(__file__,m["script_sha"]);check(a.db,m["db_sha"]);check(a.config,m["config_sha"])
    for model,want in [(a.m5b,v1.M5B),(a.m6b,v1.M6B)]:
        check(Path(model)/"model.safetensors",want);check(Path(model)/"tokenizer.json",v1.TOKENIZER)
    cases=rows(root/"congelado.jsonl");validate_cases(cases)
    all_results={}
    for label in ("m5b","m6b_puro","m6b_contextual"):
        file=root/(label+".jsonl");rr=rows(file) if file.exists() else []
        if len(rr)>len(cases) or any(x["id"]!=c["id"] or x["q"]!=c["q"] for x,c in zip(rr,cases)):
            raise SystemExit("Journal inconsistente: "+str(file))
        if len(rr)<len(cases):
            bot=(v3.Assistant(a.m5b,"cpu",False) if label=="m5b" else
                v1.Assistant(a.m6b,"cpu",False) if label=="m6b_puro" else v2.Assistant(a.m6b,"cpu",False,"contextual"))
            with file.open("a",encoding="utf-8") as f:
                for c in cases[len(rr):]:
                    t=bot.evaluate(c["q"],c["recipe"])
                    row=dict(id=c["id"],cls=c["cls"],expected=c["expected"],expected_action=c["expected_action"],
                        expected_parameter=c["p"],**t,**metric(c,t))
                    rr.append(row);f.write(json.dumps(row,ensure_ascii=False)+"\n");f.flush()
                    print(label,f"{len(rr)}/300",c["cls"],t["observed"],row["correct"],flush=True)
            del bot;gc.collect()
        all_results[label]=rr
    pure=all_results["m6b_puro"];ctx=all_results["m6b_contextual"]
    if any(x["observed"]!=y["raw_class"] for x,y in zip(pure,ctx) if not x["error"] and not y["error"]):
        raise SystemExit("Classificação pura diferente da bruta contextual; investigar antes de comparar")
    changes=[dict(id=x["id"],q=x["q"],cls=x["cls"],raw=x["observed"],final=y["observed"],reason=y["route_reason"],
        before=x["correct"],after=y["correct"],class_before=x["class_correct"],class_after=y["class_correct"])
        for x,y in zip(pure,ctx) if x["observed"]!=y["observed"] or x["action"]!=y["action"] or x["response"]!=y["response"]]
    report=dict(dataset_sha=m["dataset_sha"],status=m["status"],models={k:summarize(v) for k,v in all_results.items()},
        intervention=dict(changed_routes=sum(x["observed"]!=y["observed"] for x,y in zip(pure,ctx)),
        functional_recovered=sum(not x["correct"] and y["correct"] for x,y in zip(pure,ctx)),
        functional_regressed=sum(x["correct"] and not y["correct"] for x,y in zip(pure,ctx)),
        class_recovered=sum(not x["class_correct"] and y["class_correct"] for x,y in zip(pure,ctx)),
        class_regressed=sum(x["class_correct"] and not y["class_correct"] for x,y in zip(pure,ctx))),changes=changes)
    write(root/"resumo.json",report);print(json.dumps(report["models"],ensure_ascii=False,indent=2),flush=True)
    print("[OK] Relatórios:",root,flush=True)

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--phase",choices=["prepare","freeze","run"],required=True)
    p.add_argument("--out",default="relatorios_locais/m6b_holdout_v1")
    p.add_argument("--db",default="dados/culinaria/culinaria.sqlite")
    p.add_argument("--config",default="relatorios_locais/mvp_abc_massivo_v3/config.json")
    p.add_argument("--m5b",default="modelos/m5b_abc")
    p.add_argument("--m6b",default="modelos/m6b_abc")
    p.add_argument("--provisional",action="store_true",help="Congelar sem revisão humana; nunca chamar gold independente")
    a=p.parse_args();check_code();check(a.config,v1.CONFIG);cfg=read(a.config)
    check(a.db,cfg["db_sha"]);check(old.__file__,cfg["mvp_sha"]);check(tools.__file__,cfg["tools_sha"])
    root=Path(a.out);root.mkdir(parents=True,exist_ok=True)
    {"prepare":prepare,"freeze":freeze,"run":run}[a.phase](a,cfg,root)
if __name__=="__main__":main()
