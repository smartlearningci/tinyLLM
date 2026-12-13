#!/usr/bin/env python3
"""Expansão sintética M6C com Codex CLI, cache e auditoria cega.
Apenas contextos fictícios são enviados ao Codex. Sem treino, sem aprovação
automática de fontes F/D. O teste semente e avaliações M6B ficam intactos.
"""
import argparse,fcntl,hashlib,json,random,re,shutil,unicodedata
from pathlib import Path
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from gerar_classificador_c0_stage3 import ParallelRunner,schema_array
from gerar_classificador_c0_economico import Stop,read,save
import preparar_m6c_acoes_v1 as seed

VERSION="m6c-expansion-1"
OLD_SHA="fbd1cd07cf9ea066a00d8dd834e7fae9ca24c2bd95dc45a16b5f307b95aed9a6"
PARENT_SHA="a8f3d5ef223d194d236f7d28ec2a31a915f86c54a1e4600ad11d69ac8326abe7"
TOKEN_SHA="e7da31235ce7a28f52d45797ed68fd453072b904ab6d755844f50fe9cdfb550b"
POOLS={
"train":"arroz|batata|cebola|tomate|cenoura|farinha|leite|açúcar|ovos|pescada|frango|limão|azeite|sal|maçã|canela|brócolos|ervilhas|natas|abóbora|courgette|massa|pepino|alface|alho|salsa|bacalhau|manteiga|camarão|coentros|grão|feijão|mel|queijo|pimento|atum|chocolate|vinagre|hortelã".split("|"),
"validation":"couve-flor|batata-doce|mandioca|sementes de abóbora|farinha de aveia|figo|manga|laranja|alho-francês|espinafres|rúcula|pinhões|amêndoas laminadas|iogurte natural|requeijão|cogumelos|cuscuz|lentilhas|salmão|nozes|pêra|milho|gengibre|tofu".split("|")}
TECHS={"train":["picar cebola","cortar em cubos","bater claras","misturar","amassar","pelar tomate","ralar cenoura","peneirar farinha"],
       "validation":["cortar em juliana","envolver claras","descascar manga","estender massa","branquear legumes","emulsionar molho"]}
STYLES=["curto e informal","pedido educado","frase oral espontânea","lapso ortográfico ligeiro","pedido indireto mas inequívoco","frase com contexto e referência","português europeu coloquial"]
POLICY="""Interpreta pedidos culinários em português europeu, com receita selecionada.
A saída é exatamente um objeto JSON com a chave a e os argumentos do contrato.
lista: todos os ingredientes; receita: ingredientes e preparação completas;
titulo: identificar receita; doses n: total absoluto de 1 a 12 doses;
dobro_original/metade_original: relativo às doses de origem;
dobro_atual/metade_atual: relativo às doses atuais. Não inferir a referência quando ambígua.
quantidade i: quantidade prevista de um ingrediente; disponibilidade i,q,u:
quantidade disponível explicitamente indicada, q inteiro não negativo,
u g/kg/ml/l/unidade (não converter massa em volume, não inventar unidades).
substituir i: alternativa a ingrediente; etapa n: etapa numerada;
primeira: começar a preparação; seguinte/anterior/repetir: etapa atual necessária;
etapas: todas as etapas; tecnica t: instruções de uma técnica identificada;
tempo tipo: preparacao/cozedura/total/todos; temperatura: temperatura explícita;
esclarecer campo: intencao/ingrediente/quantidade/unidade/etapa/tecnica/doses
quando o dado correspondente falta; fora: tema não culinário;
indisponivel: pedido claro fora das capacidades (comprar, encomendar, etc.).
i e t são IDs do catálogo do contexto. foco é o último ingrediente consultado.
Não inventes dados nem instruções culinárias. O utilizador pode cometer lapsos.
Pedido que contém referência válida deve usar o contexto, não pedir de novo.
Ação de consulta F/D não significa conhecimento aprovado; execução é separada.
"""
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def norm(s):return " ".join(re.findall(r"\w+",unicodedata.normalize("NFKC",s).casefold()))
def load(p):return [json.loads(x) for x in Path(p).read_text(encoding="utf-8").splitlines() if x.strip()]
def write(p,rr):
    p=Path(p);tmp=p.with_suffix(".tmp")
    with tmp.open("w",encoding="utf-8") as f:
        for r in rr:f.write(seed.compact(r)+"\n")
    tmp.replace(p)
def verify(root,splits):
    m=read(root/"manifest.json");out={}
    for s in splits:
        p=root/(s+".jsonl");spec=m["splits"][s]
        assert sha(p)==spec["sha256"],p
        out[s]=load(p);assert len(out[s])==spec["rows"],p
    return m,out
def qkey(r):
    q=r.get("question",r.get("q",""))
    return norm(q) if isinstance(q,str) else ""
def context_case(split,k,j):
    rng=random.Random(f"{VERSION}:{split}:{k}:{j}")
    names=rng.sample(POOLS[split],rng.randint(3,8))
    # Local IDs are stable within each context, not global names.
    items=[{"id":i,"nome":n} for i,n in enumerate(names)]
    i=rng.randrange(len(items));t=rng.randrange(3)
    tech=[{"id":n,"nome":name} for n,name in enumerate(rng.sample(TECHS[split],3))]
    base=rng.choice([2,4,6]);current=rng.choice([2,4,6])
    count=rng.randint(3,8);step=rng.randint(1,count)
    ctx={"receita":f"Preparação fictícia {split}-{k}-{j}","doses_originais":base,"doses_atuais":current,
         "etapas":count,"etapa":step,"ingredientes":items,"foco":None,"tecnicas":tech}
    args={};note=""
    if k=="doses":args={"n":rng.randint(1,12)}
    elif k in ("quantidade","substituir","disponibilidade"):
        args={"i":i}
        if j%3==0:
            ctx["foco"]=i;note="Usa referência natural ao ingrediente em foco, sem o repetir se for claro."
        if k=="disponibilidade":
            u=rng.choice(sorted(seed.UNITS))
            args.update(q=rng.randint(1,8) if u in {"kg","l","unidade"} else rng.choice([25,50,80,100,150,200,250,300,500,750]),u=u)
            if u=="unidade":note+=" Indica explicitamente a quantidade em unidades."
    elif k=="etapa":args={"n":rng.randint(1,count)}
    elif k=="primeira":ctx["etapa"]=None
    elif k=="seguinte":ctx["etapa"]=rng.randint(1,count-1)
    elif k=="anterior":ctx["etapa"]=rng.randint(2,count)
    elif k=="tecnica":args={"t":t}
    elif k=="tempo":args={"tipo":rng.choice(sorted(seed.TIMES))}
    elif k=="esclarecer":
        field=sorted(seed.FIELDS)[j%len(seed.FIELDS)];args={"campo":field}
        if field=="etapa":ctx["etapa"]=None
        if field=="ingrediente":ctx["foco"]=None
        note="Falta exatamente o campo indicado; não menciones o seu valor."
    if k.endswith("_original") or k.endswith("_atual"):note="Torna inequívoca a referência às doses originais ou atuais."
    expected=seed.action(k,**args)
    assert seed.valid(expected,ctx)
    return dict(id=f"{split}-{k}-{j:04d}",context=ctx,expected=expected,style=STYLES[j%len(STYLES)],note=note)
def plans(a):
    jobs=[]
    for split,n in [("train",a.train_per_action),("validation",a.val_per_action)]:
        cases=[context_case(split,k,j) for k in seed.SPECS for j in range(n)]
        random.Random(f"{VERSION}:{split}").shuffle(cases)
        for start in range(0,len(cases),a.batch_size):
            jobs.append((split,f"{split}-{start//a.batch_size:04d}",cases[start:start+a.batch_size]))
    return jobs
def schema(name,props,n):return schema_array(name,props,list(props),n)
def ordered(obj,name,n):
    rr=obj.get(name)
    if not isinstance(rr,list) or len(rr)!=n or sorted(r["id"] for r in rr)!=list(range(n)):raise ValueError("IDs inválidos")
    return sorted(rr,key=lambda r:r["id"])
def run_job(runner,job):
    split,jid,cases=job;n=len(cases)
    req=[dict(c,id=i) for i,c in enumerate(cases)]
    text="Gera uma pergunta plausível para cada contexto e ação esperada. "+POLICY+\
        "\nA ação deve ser inequívoca a partir da pergunta e contexto, incluindo os argumentos. Não copies rótulos JSON para a pergunta. Varia sintaxe e registo. Não faças perguntas de vários pedidos. Não introduzas factos novos. Respeita a nota de cada caso. Dados: "+seed.compact(req)
    sch=schema("questions",{"id":{"type":"integer"},"question":{"type":"string"}},n)
    def validate(x):
        assert all(isinstance(r["question"],str) for r in ordered(x,"questions",n))
    gen=ordered(runner.call("gen",{"version":VERSION,"job":jid,"cases":req},text,sch,validate),"questions",n)
    # Blind: no expected action, style, note, split-specific labels or generator explanation.
    blind=[{"id":i,"context":c["context"],"question":g["question"]} for i,(c,g) in enumerate(zip(cases,gen))]
    text="Auditoria independente da etiqueta de geração (não vês a resposta esperada). "+POLICY+\
        "\nPara cada item escolhe autonomamente a ação; action_json contém o objeto JSON como texto. certain=true apenas se a interpretação e argumentos forem inequívocos. natural=true se o pedido for PT-PT plausível; lapsos naturais permitidos. Não executes nem respondas. Dados: "+seed.compact(blind)
    sch=schema("decisions",{"id":{"type":"integer"},"action_json":{"type":"string"},"certain":{"type":"boolean"},"natural":{"type":"boolean"},"reason":{"type":"string"}},n)
    def validate(x):
        assert all(isinstance(r["action_json"],str) and type(r["certain"]) is bool and type(r["natural"]) is bool for r in ordered(x,"decisions",n))
    votes=ordered(runner.call("audit",{"version":VERSION,"job":jid+":blind","items":blind},text,sch,validate),"decisions",n)
    return [dict(c,question=g["question"],audit=v,split=split,job=jid) for c,g,v in zip(cases,gen,votes)]
def encode_ok(tok,r):
    p=tok.encode(r["prompt"],add_special_tokens=False)
    s=tok.encode(r["prompt"]+" "+r["completion"],add_special_tokens=False)
    t=s[len(p):] if s[:len(p)]==p else tok.encode(" "+r["completion"],add_special_tokens=False)
    return len(p)+128<=512 and len(t)+1<=128 and tok.eos_token_id not in t and tok.decode(t,skip_special_tokens=True).strip()==r["completion"]
def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--seed",type=Path,default=Path("dados/culinaria/m6c_acoes_semente_v1"))
    p.add_argument("--legacy",type=Path,default=Path("dados/culinaria/m6_dataset_v3"))
    p.add_argument("--model-path",type=Path,default=Path("modelos/m6b_abc"))
    p.add_argument("--holdout",type=Path,default=Path("relatorios_locais/m6b_holdout_v1/congelado.jsonl"))
    p.add_argument("--work",type=Path,default=Path("relatorios_locais/m6c_codex_v1"))
    p.add_argument("--train-per-action",type=int,default=120);p.add_argument("--val-per-action",type=int,default=24)
    p.add_argument("--batch-size",type=int,default=32);p.add_argument("--workers",type=int,default=8)
    p.add_argument("--model",default="gpt-6-luna");p.add_argument("--audit-model")
    p.add_argument("--reasoning",default="low",choices=["low","medium","high"])
    p.add_argument("--audit-reasoning",default="low",choices=["low","medium","high"])
    p.add_argument("--codex",default="codex");p.add_argument("--timeout",type=int,default=1200)
    p.add_argument("--attempts",type=int,default=3);p.add_argument("--max-new-calls",type=int,default=40)
    p.add_argument("--check-only",action="store_true")
    a=p.parse_args()
    if not(1<=a.workers<=16 and 8<=a.batch_size<=80 and a.train_per_action>0 and a.val_per_action>0 and a.max_new_calls>=0 and a.timeout>=60 and 1<=a.attempts<=5):p.error("Parâmetros inválidos")
    assert sha(a.legacy/"manifest.json")==OLD_SHA,"Manifesto M6B diferente"
    assert sha(a.model_path/"tokenizer.json")==TOKEN_SHA and sha(a.model_path/"model.safetensors")==PARENT_SHA
    _,old=verify(a.legacy,("train","validation","test","legacy_validation","legacy_test","qualifier_probe"))
    _,initial=verify(a.seed,("train","validation","test"))
    if not a.holdout.is_file():p.error("Indica o congelado.jsonl do holdout M6B com --holdout")
    holdout=load(a.holdout)
    held={qkey(r) for s in old if s!="train" for r in old[s]}|{qkey(r) for r in holdout}
    assert held-{""},"Avaliações não reconhecidas"
    legacy_train={qkey(r) for r in old["train"]}
    jobs=plans(a)
    from transformers import AutoTokenizer
    tok=AutoTokenizer.from_pretrained(a.model_path,local_files_only=True)
    assert len(tok)==8000 and tok.eos_token_id is not None
    print(json.dumps({"actions":len(seed.SPECS),"candidates_train":len(seed.SPECS)*a.train_per_action,
        "candidates_validation":len(seed.SPECS)*a.val_per_action,"planned_calls":2*len(jobs),
        "legacy_train":len(old["train"]),"legacy_held_questions":len(held),"seed":{s:len(r) for s,r in initial.items()}},indent=2),flush=True)
    if a.check_only:return
    if not shutil.which(a.codex):p.error("Codex CLI não encontrado")
    a.work.mkdir(parents=True,exist_ok=True)
    lock=(a.work/"coordinator.lock").open("a")
    try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    except BlockingIOError:p.error("Já existe execução ativa")
    config={"version":VERSION,"seed":sha(a.seed/"manifest.json"),"legacy":OLD_SHA,"holdout":sha(a.holdout),
        "script":sha(__file__),"seed_script":sha(seed.__file__),"model":a.model,"audit_model":a.audit_model or a.model,
        "reasoning":a.reasoning,"audit_reasoning":a.audit_reasoning,"train_per_action":a.train_per_action,
        "val_per_action":a.val_per_action,"batch_size":a.batch_size}
    cp=a.work/"config.json"
    if cp.exists() and read(cp)!=config:p.error("Configuração alterada; usar outra pasta")
    if not cp.exists():save(cp,config)
    runner=ParallelRunner(a,a.work/"calls")
    results=[];status={"status":"IN_PROGRESS"}
    try:
        # Cached generation and audit calls are reused on restart.
        with ThreadPoolExecutor(max_workers=a.workers) as pool:
            for job,rr in zip(jobs,pool.map(lambda job:run_job(runner,job),jobs)):
                results.extend(rr);print("[LOTE]",job[1],len(results),flush=True)
        write(a.work/"candidates_all.jsonl",results)
        rejected=Counter();accepted={"train":[],"validation":[]};seen=set()
        # Freeze the seed test and validation. Filter new and replay against these.
        seed_reserved={qkey(r) for s in ("validation","test") for r in initial[s]}
        seed_all={qkey(r) for rr in initial.values() for r in rr}
        forbidden=held|legacy_train|seed_all
        for r in results:
            q=r["question"];key=norm(q)
            try:
                observed=json.loads(r["audit"]["action_json"])
                okay=seed.valid(observed,r["context"]) and observed==r["expected"]
            except (TypeError,ValueError,KeyError):okay=False
            why=None
            if not r["audit"]["certain"] or not r["audit"]["natural"] or not okay:why="audit"
            elif not key or q!=q.strip() or "\n" in q or "\r" in q or len(q)>350:why="format"
            elif key in forbidden or key in seen:why="duplicate_or_reserved"
            else:
                row=dict(id=r["id"],task="action",question=q,context=r["context"],
                    group=r["id"],prompt=seed.prompt(r["context"],q),
                    completion=seed.compact(r["expected"]),action=r["expected"]["a"],origin="codex_synthetic_v1")
                if not encode_ok(tok,row):why="tokenization"
            if why:rejected[why]+=1;continue
            seen.add(key);accepted[r["split"]].append(row)
        for s,rr in accepted.items():write(a.work/(s+"_candidate.jsonl"),rr)
        # Replay candidates remain separate; not silently overwrite previous datasets.
        reserved=held|seed_reserved|{qkey(r) for r in accepted["validation"]}
        replay=[r for r in old["train"] if qkey(r) not in reserved]
        write(a.work/"replay_candidate.jsonl",replay)
        status={"status":"CANDIDATES_ONLY_NOT_TRAINING_READY","new_candidates":{s:len(rr) for s,rr in accepted.items()},
            "actions":{s:dict(Counter(r["action"] for r in rr)) for s,rr in accepted.items()},
            "rejected":dict(rejected),"replay_candidates":len(replay),"replay_reserved":len(old["train"])-len(replay),
            "seed_train_collisions_with_legacy_held":sum(qkey(r) in held for r in initial["train"]),
            "seed_eval_collisions_with_legacy_train":sum(qkey(r) in legacy_train for s in ("validation","test") for r in initial[s]),
            "sha256":{n:sha(a.work/n) for n in ("train_candidate.jsonl","validation_candidate.jsonl","replay_candidate.jsonl")},
            "limitations":"Same-family synthetic generator/auditor; exact question filter only; no human review, no independent test, no direct multi-turn execution; no automatic training authorization."}
    except Stop as e:
        status={"status":"PAUSED_RESUMABLE","reason":str(e),"processed_candidates_this_run":len(results)}
        print("PAUSA:",e,flush=True)
    except BaseException as e:
        status={"status":"ERROR_RESUMABLE","reason":str(e)}
        raise
    finally:
        status["new_calls_this_run"]=runner.calls
        status["planned_calls"]=2*len(jobs)
        save(a.work/"resumo.json",status);print(json.dumps(status,ensure_ascii=False,indent=2),flush=True)
if __name__=="__main__":main()
