#!/usr/bin/env python3
"""Provisional ABC partitions, separating recipe families and exact/superficial question families.
No training authorization, no source text export, no Codex calls.
"""
import argparse, hashlib, json, random, re, sqlite3, unicodedata
from pathlib import Path
from collections import Counter, defaultdict
from contextlib import closing

def sha(b):return hashlib.sha256(b).hexdigest()
def norm(s):return " ".join(unicodedata.normalize("NFKC",s).casefold().split())
def form(s):return " ".join(re.sub(r"[^\w\s]"," ",norm(s)).split())
def read(p):return json.loads(p.read_text(encoding="utf-8"))
def rows(p):
    with p.open(encoding="utf-8") as f:return [json.loads(x) for x in f if x.strip()]
def write(p,items):
    tmp=p.with_suffix(p.suffix+".tmp")
    with tmp.open("w",encoding="utf-8") as f:
        for x in items:f.write(json.dumps(x,ensure_ascii=False)+"\n")
    tmp.replace(p)
def dump(p,x):
    tmp=p.with_suffix(p.suffix+".tmp");tmp.write_text(json.dumps(x,ensure_ascii=False,indent=2)+"\n",encoding="utf-8");tmp.replace(p)
class Union:
    def __init__(self):self.p={}
    def find(self,x):
        self.p.setdefault(x,x)
        while self.p[x]!=x:
            self.p[x]=self.p[self.p[x]];x=self.p[x]
        return x
    def union(self,a,b):
        a,b=self.find(a),self.find(b)
        if a!=b:self.p[max(a,b)]=min(a,b)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",default="dados/culinaria/consolidacao_abc_v1")
    p.add_argument("--db",default="dados/culinaria/culinaria.sqlite")
    p.add_argument("--out",default="dados/culinaria/particoes_abc_v1")
    p.add_argument("--seed",type=int,default=42)
    a=p.parse_args();root=Path(a.root);out=Path(a.out);db=Path(a.db)
    audit=read(root/"resumo.json")
    if audit["db_sha256"]!=sha(db.read_bytes()):raise ValueError("DB alterada")
    for f,h in audit["output_sha256"].items():
        if sha((root/f).read_bytes())!=h:raise ValueError("Hash divergente: "+f)
    qs=rows(root/"perguntas_candidatas.jsonl");cs=rows(root/"contextos_local.jsonl")
    if len(qs)!=audit["accepted_unique_questions"] or len(cs)!=audit["accepted_contexts"]:raise ValueError("Contagem divergente")
    questions={q["id"]:q for q in qs}
    if len(questions)!=len(qs):raise ValueError("ID repetido")
    ids={c["recipe_id"] for c in cs}
    recipes={};family=Union();fingerprints={}
    with closing(sqlite3.connect(db.resolve().as_uri()+"?mode=ro",uri=True)) as con:
        for url,raw in con.execute("SELECT url,payload FROM recipes"):
            rid=sha(url.encode());r=json.loads(raw)
            # Include all database recipes when determining exact recipe-family links.
            title=norm(str(r.get("title","")))
            ingredients=sorted(norm(str(t)) for t in r.get("ingredients",[]) if str(t).strip())
            steps=[norm(str(t)) for t in r.get("steps",[]) if str(t).strip()]
            signatures=[]
            if title:signatures.append(("title",title))
            if ingredients:signatures.append(("ingredients",sha(json.dumps(ingredients,ensure_ascii=False).encode())))
            if steps:signatures.append(("steps",sha(json.dumps(steps,ensure_ascii=False).encode())))
            family.find(rid)
            for sig in signatures:
                if sig in fingerprints:family.union(rid,fingerprints[sig])
                else:fingerprints[sig]=rid
            if rid in ids:recipes[rid]=str(r.get("category") or "")
    if set(recipes)!=ids:raise ValueError("Receitas em falta")
    groups=defaultdict(list)
    for rid in sorted(ids):groups[family.find(rid)].append(rid)
    splits=("train","validation","test");ratios=dict(zip(splits,(.8,.1,.1)))
    # Stratify approximately by category, without splitting exact recipe families.
    total=Counter(recipes.values());assigned={s:Counter() for s in splits};recipe_split={}
    rng=random.Random(a.seed)
    order=list(groups.values());rng.shuffle(order);order.sort(key=len,reverse=True)
    for members in order:
        cc=Counter(recipes[r] for r in members)
        def cost(s):
            return sum(((assigned[s][k]+n-total[k]*ratios[s])**2-(assigned[s][k]-total[k]*ratios[s])**2)/max(1,total[k]) for k,n in cc.items())
        s=min(splits,key=cost)
        assigned[s].update(cc)
        recipe_split.update({rid:s for rid in members})
    question_family=defaultdict(list)
    for q in qs:question_family[form(q["question"])].append(q["id"])
    by_question=defaultdict(list)
    for c in cs:
        if c["question_id"] not in questions or c["label"]!=questions[c["question_id"]]["label"]:raise ValueError("Contexto invalido")
        by_question[c["question_id"]].append(c)
    qsplit={};quarantined=set();shared=Counter()
    for f,members in question_family.items():
        labels={questions[q]["label"] for q in members}
        # Punctuation removal can merge numeric values (e.g. 1,5 and 1 5).
        # Group only for partition isolation, never assert semantic equivalence.
        if len(labels)>1:
            quarantined.update(members);continue
        support=Counter(recipe_split[c["recipe_id"]] for q in members for c in by_question[q])
        if not support:raise ValueError("Pergunta sem contexto")
        if len(support)>1:shared[questions[members[0]]["label"]]+=len(members)
        # Prefer training if present, so test questions have no matching family
        # on training recipes. Otherwise quarantine held-out cross-set families
        # from test by assigning them to validation.
        chosen=next(s for s in splits if support[s])
        for q in members:qsplit[q]=chosen
    out.mkdir(parents=True,exist_ok=True)
    summary={}
    omitted=Counter()
    for s in splits:
        qq=[];cc=[];context_only=[]
        for c in cs:
            if recipe_split[c["recipe_id"]]!=s:continue
            qid=c["question_id"]
            if qid in quarantined:omitted["conflicting_surface_family"]+=1;continue
            if qsplit[qid]!=s:
                omitted["cross_partition_context"]+=1
                if s!="train":context_only.append(c)
                continue
            cc.append(c)
        used={c["question_id"] for c in cc}
        qq=[q for q in qs if q["id"] in used]
        write(out/(s+"_perguntas.jsonl"),qq)
        write(out/(s+"_contextos_local.jsonl"),cc)
        if s!="train":write(out/(s+"_contextos_partilhados_local.jsonl"),context_only)
        summary[s]={"recipes_reserved":sum(v==s for v in recipe_split.values()),"recipes_with_contexts":len({c["recipe_id"] for c in cc}),"questions":len(qq),"contexts":len(cc),"question_classes":dict(Counter(q["label"] for q in qq)),"context_classes":dict(Counter(c["label"] for c in cc)),"shared_contexts_excluded_from_unseen_question_eval":len(context_only)}
    dump(out/"receitas_particoes_local.json",recipe_split)
    # Verify all used context/question assignments and family isolation.
    for f,members in question_family.items():
        if len({qsplit[q] for q in members if q in qsplit})>1:raise AssertionError("Fuga de familia de pergunta")
    for members in groups.values():
        if len({recipe_split[r] for r in members})>1:raise AssertionError("Fuga de familia de receita")
    report={"status":"PROVISIONAL_SPLIT_AUDIT_ONLY","training_authorized":False,"seed":a.seed,"source_audit_sha256":sha((root/"resumo.json").read_bytes()),"recipes":len(ids),"recipe_families":len(groups),"question_families":len(question_family),"questions_quarantined":len(quarantined),"shared_questions_by_class":dict(shared),"omitted_contexts":dict(omitted),"splits":summary,"output_sha256":{f.name:sha(f.read_bytes()) for f in sorted(out.glob("*.jsonl"))},"limitations":["Exact recipe title, ingredient list and step sequence fingerprints only; near-duplicate recipes not yet audited","Surface question family isolation only; not semantic deduplication","All generated questions have already undergone review; these partitions are development sets, not an untouched independent benchmark","Shared held-out contexts are for context-only tests, not unseen-question classification","No source permissions confirmed; do not upload source-derived contexts or train"]}
    dump(out/"resumo.json",report)
    print(json.dumps(report,ensure_ascii=False,indent=2))
if __name__=="__main__":main()
