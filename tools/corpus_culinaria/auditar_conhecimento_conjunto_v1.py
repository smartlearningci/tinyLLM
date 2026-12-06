#!/usr/bin/env python3
"""Auditoria conjunta de candidatos culinários: sem alterar fontes nem aprovar treino."""
import argparse, hashlib, json, re, unicodedata, math
from pathlib import Path
from collections import Counter, defaultdict

def digest(b):return hashlib.sha256(b).hexdigest()
def norm(s):return " ".join(unicodedata.normalize("NFKC",s).casefold().split())
def words(s):return re.findall(r"[^\W_]+",norm(s),re.UNICODE)
def shingles(s,n=4):
    w=words(s);return set(tuple(w[i:i+n]) for i in range(len(w)-n+1))
def dump(p,x):
    t=p.with_suffix(".tmp");t.write_text(json.dumps(x,ensure_ascii=False,indent=2)+"\n",encoding="utf-8");t.replace(p)
def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",default="dados/culinaria/conhecimento_v1")
    p.add_argument("--threshold",type=float,default=.30)
    a=p.parse_args()
    if not 0<a.threshold<=1:p.error("Limiar inválido")
    root=Path(a.root);out=root/"auditoria_conjunta";out.mkdir(parents=True,exist_ok=True)
    candidates=[];excluded=[];sources={};ids=set()
    for folder in ("piloto_original","expansao_original","expansao_contextual"):
        d=root/folder;raw=(d/"textos_piloto.json").read_bytes()
        original=json.loads(raw);reviews_raw=(d/"segunda_revisao.json").read_bytes()
        reviews=json.loads(reviews_raw);summary=json.loads((d/"resumo_segunda_revisao.json").read_text())
        if summary["source_sha256"]!=digest(raw):raise ValueError("Origem da revisão divergente: "+folder)
        orig={r["id"]:r for r in original}
        if len(orig)!=len(original) or len({r["id"] for r in reviews})!=len(reviews) or {r["id"] for r in reviews}!=set(orig):raise ValueError("Revisão incompleta ou IDs repetidos: "+folder)
        sources[folder]={"original_sha256":digest(raw),"review_sha256":digest(reviews_raw),"documents":len(original)}
        for r in reviews:
            o=orig[r["id"]]
            if r["id"] in ids or r["original_sha256"]!=digest(o["text"].encode()) or r["topic"]!=o["topic"] or r["area"]!=o["area"]:raise ValueError("Identidade divergente")
            ids.add(r["id"])
            if r["decision"] not in ("manter","corrigir","verificar_externamente","excluir"):raise ValueError("Decisão desconhecida")
            if r["decision"]!="corrigir" and r["text"]!=o["text"]:raise ValueError("Texto divergente")
            if not 1<=r["tokens"]<=511:raise ValueError("Tokens fora de contexto")
            v={**r,"source_folder":folder}
            if r["decision"] in ("manter","corrigir"):candidates.append(v)
            else:excluded.append(v)
    # Exact duplicates and lexical overlap, not semantic equivalence.
    exact=defaultdict(list);index=defaultdict(list);sets=[]
    for i,r in enumerate(candidates):
        exact[norm(r["text"])].append(r["id"])
        sh=shingles(r["text"]);sets.append(sh)
        for k in sh:index[k].append(i)
    intersections=Counter()
    for postings in index.values():
        for j,i in enumerate(postings):
            for k in postings[j+1:]:intersections[i,k]+=1
    pairs=[]
    for (i,j),n in intersections.items():
        union=len(sets[i])+len(sets[j])-n
        score=n/union if union else 0
        if score>=a.threshold:
            pairs.append({"id_a":candidates[i]["id"],"id_b":candidates[j]["id"],"topic_a":candidates[i]["topic"],"topic_b":candidates[j]["topic"],"jaccard_4gram":round(score,4)})
    pairs.sort(key=lambda x:-x["jaccard_4gram"])
    coverage=defaultdict(lambda:{"documents":0,"tokens":0,"themes":set()})
    flags=[]
    patterns={"ptbr_bolsoes":r"\bbolsões\b","ptbr_preparos":r"\bpreparos\b","hot_spoon_finger":r"(?:colher.{0,100}dedo|dedo.{0,100}colher)","food_safety_topics":r"\b(?:ovos?|gemas?|fritura|leguminosas?|conservação|carne|maionese|creme de pasteleiro)\b"}
    for r in candidates:
        c=coverage[r["area"]];c["documents"]+=1;c["tokens"]+=r["tokens"];c["themes"].add(r["topic"].split(" — ",1)[0])
        hits=[k for k,v in patterns.items() if re.search(v,r["text"],re.I|re.S)]
        if hits:flags.append({"id":r["id"],"topic":r["topic"],"flags":hits})
    cov={k:{"documents":v["documents"],"tokens":v["tokens"],"themes":sorted(v["themes"]),"distinct_themes":len(v["themes"])} for k,v in coverage.items()}
    report={"status":"AUDIT_ONLY","training_authorized":False,"sources":sources,"candidates":len(candidates),"candidate_tokens":sum(r["tokens"] for r in candidates),"excluded_or_pending":len(excluded),"exact_duplicate_groups":[v for v in exact.values() if len(v)>1],"lexical_threshold":a.threshold,"lexical_pairs":pairs,"flags":flags,"coverage":cov,"limitations":["4-gram overlap measures lexical redundancy, not semantic duplication","Flags are review signals, not factual judgments","Token counts are inherited from validated review outputs"]}
    dump(out/"relatorio.json",report)
    dump(out/"pendentes.json",[{"id":r["id"],"topic":r["topic"],"decision":r["decision"],"reason":r["reason"],"source_folder":r["source_folder"]} for r in excluded])
    print(json.dumps({k:v for k,v in report.items() if k not in ("lexical_pairs","flags","coverage")}|{"lexical_pairs_count":len(pairs),"flagged_count":len(flags),"coverage":{k:{"documents":v["documents"],"tokens":v["tokens"],"distinct_themes":v["distinct_themes"]} for k,v in cov.items()}},ensure_ascii=False,indent=2))
if __name__=="__main__":main()
