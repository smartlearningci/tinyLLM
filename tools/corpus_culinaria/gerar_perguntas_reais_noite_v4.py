#!/usr/bin/env python3
"""Pilot C1: recipe-grounded scenarios, deterministic tools, original questions only."""
import argparse, hashlib, json, random, re, sqlite3, subprocess, tempfile, time
from pathlib import Path
from fractions import Fraction
from collections import Counter
from contextlib import closing
from tokenizers import Tokenizer
import tools_c1 as c
from workers_conhecimento import run_batches, record_usage
from gerar_conhecimento_piloto_v1 import dump, key, HASH

POLICY="""Gera perguntas originais para um assistente de cozinha por voz, em português europeu informal. A receita já está selecionada. Para cada cenário produz duas formulações realmente diferentes: uma curta e espontânea, outra contextualizada com uma necessidade natural, sem inventar factos da receita. Não repitas frases entre cenários. Podes usar algarismos ou escrever números por extenso, mas nunca alterar valores ou unidades. Evita linguagem burocrática: «quantidades de todos os ingredientes», «indica», «ajuste proporcional», «fator», «multiplicador». A pede a lista de ingredientes, por exemplo o que comprar ou o que é preciso ter em casa; não pede o passo seguinte. B pede adaptação global: dobro, metade ou número explícito de pessoas; não confundas número de pessoas com fator e não inventes as doses originais. C pergunta se a quantidade disponível chega ou quanto falta; conserva o ingrediente e a quantidade do parâmetro. Se existir marca comercial ou qualificador no parâmetro, não o omitas nesta versão, pois ainda não há resolução segura de aliases. Não perguntes quanto sobra nem quanto devo retirar: a ferramenta C só responde se chega ou quanto falta. Para a primeira variante privilegia fala curta. Para a segunda variante alterna contexto natural, números por extenso (obrigatório quando o parâmetro contém número), ou uma formulação oral sem pergunta excessivamente formal. Não inventes substituições. Não acrescentes respostas nem passos numerados. A pergunta deve poder ser entendida isoladamente com a receita selecionada. Usa linguagem falada de Portugal, com variação de estruturas e sem fórmulas repetidas. Devolve exatamente duas perguntas por cenário."""
def sha(b):return hashlib.sha256(b).hexdigest()
def scenarios(r):
    entries=r.get("ingredient_entries") or []
    if not entries:return []
    out=[]
    a=c.ingredientes(r)
    if a and not a.startswith("Não ") and "por confirmar" not in a:
        out.append({"label":"A","parameter":"","tool_result":a})
    params=["Dobro da receita","Metade da receita"]
    if re.fullmatch(r"[1-9]\d*",str(r.get("servings",""))):
        params.append(f"{int(r['servings'])+2} pessoas")
    for param in params:
        result=c.escala(r,param)
        if result.startswith(("Não ","Ajuste parcial","O número")) or "por confirmar" in result:continue
        out.append({"label":"B","parameter":param,"tool_result":result})
    candidates=[]
    for e in entries:
        if e.get("kind") not in {"numeric","ingredient"} or c.pendente(e):continue
        parsed=c.quantidade(e.get("text",""))
        if not parsed:continue
        n,rest=parsed
        m=re.fullmatch(r"(kg|g|mg|l|dl|cl|ml)\s+(?:de\s+)?(.+)",rest,re.I)
        egg=re.fullmatch(r"(?:unidades?\s+|unid\.\s+)?ovos?",rest,re.I)
        if m:
            unit=m[1].lower();name=m[2].strip()
            if re.search(r"[\d()+,;]",name):continue
            if re.search(r"\b(?:Pingo Doce|marca|aromatizada)\b",name,re.I):continue
            suffix=unit+" de "+name
            factor={"kg":1000,"g":1,"mg":Fraction(1,1000),"l":1000,"dl":100,"cl":10,"ml":1}[unit]
            base_unit="g" if unit in {"kg","g","mg"} else "ml"
            low=n*Fraction(2,3) if n.denominator==1 and n%3==0 else n/2;high=n+max(n/4,Fraction(1))
        elif egg and n.denominator==1 and n>=3:
            suffix=rest;factor=1;base_unit=None
            low=Fraction(max(2,int(n)//2));high=n+2
            name="ovos"
        else:continue
        if n<=0 or n*factor>10000 or low>=n:continue
        values=[low,n,high]
        params=["Tenho "+c.formatar(v)+" "+suffix+"." for v in values]
        results=[c.falta(r,p) for p in params]
        delta=(n-low)*factor
        # Independently check numeric result against the parsed source amount.
        match=re.fullmatch(r"Quantidade em falta:\s*("+c.NUM+r")\s+(.+)\.",results[0])
        if not match or c.numero(match[1])!=delta:continue
        if base_unit and not match[2].lower().startswith(base_unit+" de "):continue
        if results[1:]!=["A quantidade disponível é suficiente."]*2:continue
        candidates.append([{"label":"C","parameter":p,"tool_result":v,"case":case} for p,v,case in zip(params,results,("insufficient","exact","surplus"))])
    if candidates:
        rng=random.Random(sha(json.dumps(r.get("ingredients",[]),ensure_ascii=False).encode()))
        rng.shuffle(candidates)
        for group in candidates[:2]:out.extend(group)
    return out
def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--db",default="dados/culinaria/culinaria.sqlite")
    p.add_argument("--tokenizer",default="modelos/ptpt_400m_final/tokenizer.json")
    p.add_argument("--out",default="dados/culinaria/perguntas_reais_noite_v4")
    p.add_argument("--recipes",type=int,default=100,help="0: todas as receitas elegíveis")
    p.add_argument("--stage",choices=["pilot","all"],default="pilot")
    p.add_argument("--workers",type=int,default=8)
    p.add_argument("--model",default="gpt-6-luna")
    p.add_argument("--seed",type=int,default=42)
    p.add_argument("--allow-external-generation",action="store_true",help="Confirm permission to send minimal derived ingredient facts to Codex for development, not training")
    a=p.parse_args()
    if not a.allow_external_generation:p.error("Confirmar autorização para enviar factos mínimos ao Codex; sem autorização não executar.")
    if a.recipes<0 or a.workers<1:p.error("Parâmetros inválidos")
    db=Path(a.db);tp=Path(a.tokenizer)
    if sha(tp.read_bytes())!=HASH:raise ValueError("Tokenizer incorreto")
    tok=Tokenizer.from_file(str(tp))
    root=Path(a.out);root.mkdir(parents=True,exist_ok=True)
    spec={"db_sha256":sha(db.read_bytes()),"tokenizer_sha256":HASH,"model":a.model,"seed":a.seed,"recipes":a.recipes,"stage":a.stage,"policy_sha256":sha(POLICY.encode()),"script_sha256":sha(Path(__file__).read_bytes()),"tools_sha256":sha(Path(c.__file__).read_bytes())}
    conf=root/"config.json"
    if conf.exists() and json.loads(conf.read_text())!=spec:raise ValueError("Configuração alterada; usar nova pasta")
    dump(conf,spec)
    with closing(sqlite3.connect(db.resolve().as_uri()+"?mode=ro",uri=True)) as con:
        records=con.execute("SELECT url,payload,training_permission,training_eligible FROM recipes ORDER BY url").fetchall()
    random.Random(a.seed).shuffle(records)
    selected=[];categories=Counter();titles=set();used=set()
    pool=[]
    for url,raw,permission,eligible in records:
        r=json.loads(raw)
        ss=[x for x in scenarios(r) if len(tok.encode(x["tool_result"],add_special_tokens=False).ids)<=360]
        if ss:pool.append((url,r,ss,permission,eligible))
    availability={label:sum(any(x["label"]==label for x in row[2]) for row in pool) for label in "ABC"}
    print("Receitas disponíveis por funcionalidade:",availability,flush=True)
    # Pilot is a fixed prefix of the complete selection; reserve all eligible
    # functionalities per recipe rather than forcing each recipe into one class.
    ordered=[]
    while pool:
        j=min(range(len(pool)),key=lambda i:categories[str(pool[i][1].get("category",""))])
        url,r,ss,permission,eligible=pool.pop(j)
        title=key(str(r.get("title","")))
        if title in titles:continue
        titles.add(title);categories[str(r.get("category",""))]+=1
        ordered.append({"recipe_id":sha(url.encode()),"url":url,"title":r.get("title"),"category":r.get("category"),"servings":r.get("servings"),"training_permission":permission,"source_training_eligible":eligible,"scenarios":ss})
    pilot=ordered[:100]
    if a.stage=="pilot":
        selected=pilot[:a.recipes or 100]
    else:
        selected=ordered[100:]
        if a.recipes:selected=selected[:a.recipes]
    categories=Counter(str(r["category"]) for r in selected)
    targets=Counter(x["label"] for r in selected for x in r["scenarios"])
    if not selected:raise ValueError("Seleção vazia")
    dump(root/"selecionadas_local.json",selected)
    def validate(items,rec):
        n=len(rec["scenarios"])
        if len(items)!=2*n:raise ValueError("Número de perguntas incorreto")
        count=Counter();seen=set();rows=[]
        for x in items:
            idx=int(x["scenario"]);q=x["question"].strip()
            if not 1<=idx<=n or not 8<=len(q)<=180 or "\n" in q or not q.endswith("?") or key(q) in seen:raise ValueError("Pergunta inválida ou repetida")
            if re.search(r"\b(?:fator|multiplicador|passo\s+n?[.º°]*\s*\d+)\b|quantidades de todos os ingredientes",q,re.I):raise ValueError("Linguagem artificial")
            if re.search(r"\b(?:quanto sobra|quanto é que sobra|quanto vai sobrar|quanto me sobra|quanto devo retirar)\b",q,re.I):raise ValueError("Excedente não suportado")
            seen.add(key(q));count[idx]+=1
            s=rec["scenarios"][idx-1]
            rows.append({"recipe_id":rec["recipe_id"],"scenario":idx,"question":q,"label":s["label"],"parameter":s["parameter"],"tool_result":s["tool_result"],"case":s.get("case"),"status":"pending_semantic_review","training_authorized":False})
        if any(count[i]!=2 for i in range(1,n+1)):raise ValueError("Cobertura incorreta")
        return rows
    def make_schema(n):return {"type":"object","properties":{"questions":{"type":"array","minItems":2*n,"maxItems":2*n,"items":{"type":"object","properties":{"scenario":{"type":"integer","minimum":1,"maximum":n},"question":{"type":"string"}},"required":["scenario","question"],"additionalProperties":False}}},"required":["questions"],"additionalProperties":False}
    def worker(i,rec):
        f=root/f"batch_{i:04d}.json"
        schema=make_schema(len(rec["scenarios"]))
        # No recipe title, URL, instructions or full ingredient list sent to generation.
        payload=[{"scenario":j,"label":s["label"],"parameter":s["parameter"]} for j,s in enumerate(rec["scenarios"],1)]
        for attempt in range(3):
            with tempfile.TemporaryDirectory() as d:
                sp=Path(d)/"schema.json";op=Path(d)/"result.json";sp.write_text(json.dumps(schema))
                cmd=["codex","--ask-for-approval","never","-c","model_reasoning_effort=medium","exec","--sandbox","read-only","--skip-git-repo-check","--output-schema",str(sp),"--json","-o",str(op),"--model",a.model,"-"]
                start=time.monotonic()
                try:res=subprocess.run(cmd,input=POLICY+"\n"+json.dumps(payload,ensure_ascii=False),text=True,capture_output=True,timeout=300,cwd=d)
                except subprocess.TimeoutExpired:return False
                record_usage(root,f"questions_{i}_{attempt}",res.stdout,time.monotonic()-start,res.returncode==0 and op.exists())
                if res.returncode or not op.exists():
                    print(res.stderr[-1000:]);return False
                try:rows=validate(json.loads(op.read_text())["questions"],rec)
                except (ValueError,TypeError,KeyError,AttributeError) as e:
                    print("Lote inválido",i+1,attempt+1,e,flush=True);continue
                dump(f,rows);print("Receita",i+1,"/",len(selected),len(rows),"perguntas",flush=True);return True
        return False
    jobs=[(i,r) for i,r in enumerate(selected) if not (root/f"batch_{i:04d}.json").exists()]
    execution=run_batches(jobs,worker,a.workers)
    rows=[];seen=set();duplicates=0
    for i,rec in enumerate(selected):
        f=root/f"batch_{i:04d}.json"
        if not f.exists():continue
        cached=json.loads(f.read_text())
        rebuilt=validate(cached,rec)
        if cached!=rebuilt:raise ValueError("Cache divergente")
        for r in rebuilt:
            k=key(r["question"])
            if k in seen:duplicates+=1;continue
            seen.add(k);rows.append(r)
    # Local-only results contain tool output derived from source. Export questions and
    # minimal intent/parameter metadata only for review; no recipe text or source URLs.
    dump(root/"perguntas_local.json",rows)
    public=[{k:v for k,v in r.items() if k!="tool_result"} for r in rows]
    dump(root/"perguntas_para_revisao.json",public)
    summary={"status":"REVIEW_ONLY","training_authorized":False,"recipes_selected":len(selected),"recipes_completed":sum((root/f"batch_{i:04d}.json").exists() for i in range(len(selected))),"eligible_pool":len(ordered),"availability_by_class":availability,"recipe_targets":targets,"questions_expected":sum(2*len(r["scenarios"]) for r in selected),"questions":len(rows),"duplicates_removed":duplicates,"classes":dict(Counter(r["label"] for r in rows)),"categories":dict(categories),"execution":execution,"limitations":["Only clean A list, B full scaling and C explicit simple quantities; no ambiguous quantities or other intents","Semantic review and independent arithmetic checks still required","Source permissions remain unverified; no training export"]}
    dump(root/"resumo.json",summary);print(json.dumps(summary,ensure_ascii=False,indent=2))
    if summary["recipes_completed"]!=len(selected):raise SystemExit(2)
if __name__=="__main__":main()
