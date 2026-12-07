#!/usr/bin/env python3
"""Consolidacao local ABC V4. No Codex calls, no training authorization."""
import argparse, hashlib, json, re, unicodedata, sqlite3, random
from collections import Counter, defaultdict
from fractions import Fraction
from pathlib import Path
from contextlib import closing
import tools_c1 as c

def sha(b):return hashlib.sha256(b).hexdigest()
def key(s):return " ".join(unicodedata.normalize("NFKC",s).casefold().split())
def read(p):return json.loads(p.read_text(encoding="utf-8"))
def dump(p,v):
    tmp=p.with_suffix(p.suffix+".tmp")
    tmp.write_text(json.dumps(v,ensure_ascii=False,indent=2)+"\n",encoding="utf-8");tmp.replace(p)
def jsonl(p,rows):
    tmp=p.with_suffix(".tmp")
    with tmp.open("w",encoding="utf-8") as f:
        for x in rows:f.write(json.dumps(x,ensure_ascii=False)+"\n")
    tmp.replace(p)
UNITS={"mg":("mass",Fraction(1,1000)),"g":("mass",1),"kg":("mass",1000),"ml":("volume",1),"cl":("volume",10),"dl":("volume",100),"l":("volume",1000)}
def parsed(p):
    m=re.fullmatch(r"tenho\s+("+c.NUM+r")\s+(.+)",key(c.normalizar(p)).rstrip("."))
    if not m:return None
    try:n=c.numero(m[1])
    except (ValueError,ZeroDivisionError):return None
    u=re.fullmatch(r"(mg|kg|g|ml|cl|dl|l)\s+(?:de\s+)?(.+)",m[2])
    if u:
        dimension,f=UNITS[u[1]]
        return dimension,n*f,key(u[2]),n
    # Unit-count normalization is limited to explicit unit prefix, not synonyms.
    return "count",n,re.sub(r"^(?:unidades?|unid\.)\s+(?:de\s+)?","",m[2]),n
def equivalent(a,b,label):
    if key(a).rstrip(".")==key(b).rstrip("."):return True
    if label!="C":return False
    x,y=parsed(a),parsed(b)
    return bool(x and y and x[:3]==y[:3])
def template(q):
    # Diagnostic only. Do not equate ingredients or imply semantic equivalence.
    q=key(q)
    q=re.sub(r"[^\w\s]"," ",q)
    return " ".join(q.split())
def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",default="dados/culinaria/perguntas_reais_noite_v4")
    p.add_argument("--db",default="dados/culinaria/culinaria.sqlite")
    p.add_argument("--out",default="dados/culinaria/consolidacao_abc_v1")
    a=p.parse_args();root=Path(a.root);out=Path(a.out);out.mkdir(parents=True,exist_ok=True)
    db=Path(a.db)
    dbhash=sha(db.read_bytes());toolhash=sha(Path(c.__file__).read_bytes())
    # Input manifests and original raw context batches are checked before use.
    counts=Counter();reasons=Counter();classes=defaultdict(Counter)
    global_reviews=defaultdict(list);rawrows=[];recipes={};input_hashes={}
    with closing(sqlite3.connect(db.resolve().as_uri()+"?mode=ro",uri=True)) as con:
        source={sha(url.encode()):(url,json.loads(payload),permission,eligible) for url,payload,permission,eligible in con.execute("SELECT url,payload,training_permission,training_eligible FROM recipes")}
    for stage in ("piloto","completo"):
        d=root/stage;cfg=read(d/"config.json");gen=read(d/"resumo.json");rev=read(d/"resumo_revisao_cega.json")
        if cfg["db_sha256"]!=dbhash or cfg["tools_sha256"]!=toolhash:raise ValueError("DB ou tools alterados desde a geracao")
        if gen["recipes_completed"]!=gen["recipes_selected"] or gen.get("recipes_pending") or gen.get("partial_recipes"):raise ValueError("Geracao incompleta: "+stage)
        qbytes=(d/"perguntas_para_revisao.json").read_bytes()
        if sha(qbytes)!=rev["source_sha256"]:raise ValueError("Hash da revisao divergente")
        qs=json.loads(qbytes);rs=read(d/"revisao_cega.json");sel=read(d/"selecionadas_local.json")
        if len(qs)!=len(rs) or len(rs)!=rev["reviewed"] or len(rs)!=rev["total"] or len(sel)!=gen["recipes_completed"]:raise ValueError("Contagem divergente")
        for f in ("config.json","resumo.json","resumo_revisao_cega.json","revisao_cega.json","perguntas_para_revisao.json","selecionadas_local.json"):
            input_hashes[stage+"/"+f]=sha((d/f).read_bytes())
        qmap={}
        for q,r in zip(qs,rs):
            if any(r.get(k)!=v for k,v in q.items()):raise ValueError("Revisao nao corresponde a pergunta")
            k=key(q["question"])
            if k in qmap:raise ValueError("Duplicado inesperado dentro da revisao")
            qmap[k]=q
            global_reviews[k].append(r)
            counts["reviewed"]+=1;counts["previously_accepted"]+=bool(r["candidate_accepted"])
        matched=set()
        stage_raw=0
        for i,rec in enumerate(sel):
            rid=rec["recipe_id"]
            if rid in recipes or rid not in source:raise ValueError("Receita duplicada ou inexistente")
            url,payload,permission,eligible=source[rid]
            if rec["url"]!=url or rec["training_permission"]!=permission or rec["source_training_eligible"]!=eligible:raise ValueError("Metadados de fonte divergentes")
            recipes[rid]={"title":payload.get("title",""),"category":str(payload.get("category","")),"permission":permission,"eligible":eligible}
            batch=read(d/f"batch_{i:04d}.json")
            if len(batch)!=2*len(rec["scenarios"]):raise ValueError("Lote incompleto")
            ns=Counter()
            for row in batch:
                idx=row["scenario"]
                if row["recipe_id"]!=rid or not 1<=idx<=len(rec["scenarios"]):raise ValueError("Identidade de contexto invalida")
                sc=rec["scenarios"][idx-1];ns[idx]+=1
                for field in ("label","parameter","tool_result","case"):
                    if row.get(field)!=sc.get(field):raise ValueError("Cenario divergente")
                k=key(row["question"]);reviewed=qmap.get(k)
                if reviewed and all(row.get(field)==reviewed.get(field) for field in ("recipe_id","scenario","question","label","parameter","case")):matched.add(k)
                rawrows.append(row);stage_raw+=1
            if any(n!=2 for n in ns.values()) or len(ns)!=len(rec["scenarios"]):raise ValueError("Cobertura de cenarios invalida")
        if len(matched)!=len(qmap) or stage_raw!=gen["questions_expected"]:raise ValueError("Perguntas originais divergentes")
        counts["raw_contexts"]+=stage_raw
    print("Integridade estrutural verificada:",len(recipes),"receitas,",len(rawrows),"contextos",flush=True)
    # A question receives a single interpretation, without using recipe data.
    # Conflicting targets or blind reviews are quarantined, not majority-voted.
    grouped=defaultdict(list)
    for x in rawrows:grouped[key(x["question"])].append(x)
    candidates=[];contexts=[];rejected=[];forms=Counter();context_seen=set()
    tool_cache={}
    for k,group in grouped.items():
        rr=global_reviews.get(k,[])
        labels={x["label"] for x in group}
        targets=sorted({x["parameter"] for x in group})
        label=group[0]["label"];param=group[0]["parameter"]
        why=None
        if not rr:why="no_review"
        elif len(labels)!=1 or not all(equivalent(param,t,label) for t in targets):why="conflicting_targets"
        elif any(v["blind_review"]["label"]!=label for v in rr):why="review_intent_disagreement"
        elif any(v["blind_review"]["naturalness"]<4 for v in rr):why="naturalness"
        elif any(not equivalent(param,v["blind_review"]["parameter"],label) for v in rr):why="review_parameter_disagreement"
        if why:
            reasons[why]+=1;classes[label]["rejected_questions"]+=1
            rejected.append({"question":group[0]["question"],"label":label,"reason":why,"targets":targets,"contexts":len(group)})
            continue
        recovered=not all(v["candidate_accepted"] for v in rr)
        valid=[]
        for row in group:
            rid=row["recipe_id"];param0=row["parameter"];ck=(rid,label,param0)
            if ck not in tool_cache:
                recipe=source[rid][1]
                tool_cache[ck]=(c.ingredientes(recipe) if label=="A" else c.escala(recipe,param0) if label=="B" else c.falta(recipe,param0))
            if tool_cache[ck]!=row["tool_result"]:
                counts["tool_replay_mismatch"]+=1;continue
            if label=="C":
                original=parsed(param0)
                if not original:counts["invalid_quantity"]+=1;continue
                expected=row["case"]
                if expected=="insufficient" and not row["tool_result"].startswith("Quantidade em falta:"):
                    counts["case_mismatch"]+=1;continue
                if expected in ("exact","surplus") and row["tool_result"]!="A quantidade disponível é suficiente.":
                    counts["case_mismatch"]+=1;continue
            dedup=(k,rid,label,param0)
            if dedup in context_seen:counts["duplicate_context"]+=1;continue
            context_seen.add(dedup)
            valid.append({"recipe_id":rid,"scenario":row["scenario"],"parameter":param0,"case":row.get("case"),"tool_result":row["tool_result"],"source_training_eligible":recipes[rid]["eligible"],"training_authorized":False})
        if not valid:
            reasons["no_valid_context"]+=1;continue
        qid=sha(k.encode())
        candidates.append({"id":qid,"question":group[0]["question"],"label":label,"parameter":param,"context_count":len(valid),"recovered_equivalence":recovered,"training_authorized":False})
        for v in valid:contexts.append({"question_id":qid,"label":label,**v})
        classes[label]["unique_questions"]+=1;classes[label]["contexts"]+=len(valid)
        if recovered:classes[label]["recovered_questions"]+=1
        forms[(label,template(group[0]["question"]))]+=1
    # Avoid putting connected questions and recipes into different sets.
    # Common A/B questions can form huge components: report this rather than
    # forcing an unsafe split. A future split will reserve recipes first.
    parent={}
    def find(x):
        parent.setdefault(x,x)
        while parent[x]!=x:
            parent[x]=parent[parent[x]];x=parent[x]
        return x
    def union(a,b):
        aa,bb=find(a),find(b)
        if aa!=bb:parent[bb]=aa
    for v in contexts:union("q:"+v["question_id"],"r:"+v["recipe_id"])
    components=Counter(find("q:"+v["id"]) for v in candidates)
    # Additional diagnostics on superficial spelling variation (not semantic dedup).
    variant_groups=defaultdict(list)
    for v in candidates:variant_groups[(v["label"],template(v["question"]))].append(v["id"])
    variants=[{"label":k[0],"ids":ids} for k,ids in variant_groups.items() if len(ids)>1]
    jsonl(out/"perguntas_candidatas.jsonl",candidates)
    jsonl(out/"contextos_local.jsonl",contexts)
    jsonl(out/"rejeitadas.jsonl",rejected)
    dump(out/"variantes_superficiais.json",variants)
    summary={"status":"AUDIT_ONLY","training_authorized":False,"db_sha256":dbhash,"tools_sha256":toolhash,"input_sha256":input_hashes,"recipes":len(recipes),"raw_contexts":counts["raw_contexts"],"reviewed_original":counts["reviewed"],"previously_accepted":counts["previously_accepted"],"unique_questions_before_review":len(grouped),"accepted_unique_questions":len(candidates),"accepted_contexts":len(contexts),"rejected_unique_questions":len(rejected),"cross_stage_duplicate_questions":counts["reviewed"]-len(global_reviews),"recovered_equivalence_questions":sum(v["recovered_equivalence"] for v in candidates),"classes":{k:dict(v) for k,v in classes.items()},"rejection_reasons":dict(reasons),"diagnostics":dict(counts),"superficial_variant_groups":len(variants),"connected_components":len(components),"largest_component_questions":max(components.values(),default=0),"source_training_eligible_contexts":sum(bool(v["source_training_eligible"]) for v in contexts),"output_sha256":{f:sha((out/f).read_bytes()) for f in ("perguntas_candidatas.jsonl","contextos_local.jsonl","rejeitadas.jsonl","variantes_superficiais.json")},"limitations":["Replay checks current tools against recorded outputs, not independent arithmetic proof","Equivalence only for identical ingredient names and exact rational unit conversions","Blind review remains same-model; conflicting reviews quarantined","No semantic deduplication or final split yet","Source permissions unresolved; local source-derived tool results must not be published"]}
    dump(out/"resumo.json",summary)
    print(json.dumps({k:v for k,v in summary.items() if k!="input_sha256"},ensure_ascii=False,indent=2))
if __name__=="__main__":main()
