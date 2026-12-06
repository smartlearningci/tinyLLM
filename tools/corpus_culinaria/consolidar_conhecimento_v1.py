#!/usr/bin/env python3
"""Build a reproducible experimental culinary corpus from reviewed original texts."""
import argparse, hashlib, json, re, unicodedata, random
from pathlib import Path
from collections import defaultdict, Counter
from tokenizers import Tokenizer
HASH="e7da31235ce7a28f52d45797ed68fd453072b904ab6d755844f50fe9cdfb550b"
def sha(b):return hashlib.sha256(b).hexdigest()
def norm(s):return " ".join(re.findall(r"[^\W_]+",unicodedata.normalize("NFKC",s).casefold()))
def dump(p,x):p.write_text(json.dumps(x,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",default="dados/culinaria/conhecimento_v1")
    p.add_argument("--out",default="dados/culinaria/dataset_conhecimento_v1")
    p.add_argument("--tokenizer",default="modelos/ptpt_400m_final/tokenizer.json")
    p.add_argument("--seed",type=int,default=42)
    a=p.parse_args()
    root=Path(a.root);out=Path(a.out);tp=Path(a.tokenizer)
    if sha(tp.read_bytes())!=HASH:raise ValueError("Tokenizer incorreto")
    tok=Tokenizer.from_file(str(tp))
    if tok.get_vocab_size()!=8000:raise ValueError("Vocabulário incorreto")
    audit_raw=(root/"auditoria_conjunta/relatorio.json").read_bytes()
    audit=json.loads(audit_raw)
    if audit["status"]!="AUDIT_ONLY" or audit["exact_duplicate_groups"] or audit["lexical_pairs"]:raise ValueError("Auditoria requer resolução de duplicados")
    flagged={r["id"] for r in audit["flags"]}
    rows=[];excluded=[];seen=set();candidate_count=0;candidate_tokens=0;ids=set()
    for folder,s in audit["sources"].items():
        d=root/folder;raw=(d/"textos_piloto.json").read_bytes();rev=(d/"segunda_revisao.json").read_bytes()
        if sha(raw)!=s["original_sha256"] or sha(rev)!=s["review_sha256"]:raise ValueError("Auditoria desatualizada")
        originals=json.loads(raw);reviews=json.loads(rev);original={r["id"]:r for r in originals}
        if len(original)!=len(originals) or len(reviews)!=len(original) or {r["id"] for r in reviews}!=set(original):raise ValueError("Revisão incompleta")
        for r in reviews:
            i=r["id"];o=original[i]
            if i in ids or r["original_sha256"]!=sha(o["text"].encode()) or r["topic"]!=o["topic"] or r["area"]!=o["area"]:raise ValueError("Identidade divergente")
            ids.add(i)
            if o.get("origin")!="original_generated":raise ValueError("Origem não autorizada pelo protocolo")
            if r["decision"] not in ("manter","corrigir","verificar_externamente","excluir"):raise ValueError("Decisão inválida")
            if r["decision"]!="corrigir" and r["text"]!=o["text"]:raise ValueError("Alteração indevida")
            n=len(tok.encode(r["text"],add_special_tokens=False).ids)
            if n!=r["tokens"] or not 1<=n<=511:raise ValueError("Tokens divergentes")
            if r["decision"] in ("manter","corrigir"):
                candidate_count+=1;candidate_tokens+=n
            if r["decision"] not in ("manter","corrigir") or i in flagged:
                excluded.append({"id":i,"topic":r["topic"],"reason":"audit_flag" if i in flagged else r["decision"]});continue
            k=norm(r["text"])
            if k in seen:raise ValueError("Texto normalizado repetido")
            seen.add(k)
            theme=r["topic"].split(" — ",1)[0]
            rows.append({"id":i,"area":r["area"],"theme":theme,"topic":r["topic"],"text":r["text"],"tokens":n,"source":folder,"origin":"original_generated","review_decision":r["decision"]})
    if candidate_count!=audit["candidates"] or candidate_tokens!=audit["candidate_tokens"] or len(rows)!=candidate_count-len(flagged):raise ValueError("Contagem divergente")
    # Keep every perspective of the same normalized base theme together, across sources.
    # This is theme grouping, not a guarantee of conceptual disjointness.
    groups=defaultdict(list)
    for r in rows:
        g=norm(r["theme"])
        g=re.sub(r"^preparar (?:um |uma )?","",g)
        g=g.replace("courgette","curgete")
        r["group"]=g;groups[g].append(r)
    rng=random.Random(a.seed)
    keys=sorted(groups);rng.shuffle(keys)
    splits={k:[] for k in ("train","validation","test")}
    targets={"train":.8,"validation":.1,"test":.1}
    totals=Counter(r["area"] for r in rows);areas={k:Counter() for k in splits}
    # Assign whole groups to the split with greatest relative deficit in size and area.
    for g in keys:
        b=groups[g];counts=Counter(r["area"] for r in b)
        def score(k):
            t=targets[k]
            overall=(len(rows)*t-len(splits[k]))/(len(rows)*t)
            byarea=sum(n*(totals[ar]*t-areas[k][ar])/(totals[ar]*t) for ar,n in counts.items())/len(b)
            return .7*overall+.3*byarea
        k=max(splits,key=score);splits[k].extend(b);areas[k].update(counts)
    if any(not v for v in splits.values()):raise ValueError("Split vazio")
    group_sets={k:{r["group"] for r in v} for k,v in splits.items()}
    for k in splits:
        for j in splits:
            if k!=j and group_sets[k]&group_sets[j]:raise ValueError("Fuga de grupos")
    out.mkdir(parents=True,exist_ok=True)
    manifest={"status":"EXPERIMENTAL_CANDIDATE","training_authorized":False,"seed":a.seed,"tokenizer_sha256":HASH,"context":512,"audit_sha256":sha(audit_raw),"sources":audit["sources"],"excluded":len(excluded),"splits":{},"limitations":["Synthetic text reviewed by language models, not independently certified","Theme grouping prevents exact theme overlap but not related-concept overlap","No third-party recipe texts included","General Portuguese evaluation must be provided separately"]}
    for k,v in splits.items():
        v.sort(key=lambda r:r["id"])
        f=out/(k+".jsonl")
        f.write_text("".join(json.dumps(r,ensure_ascii=False)+"\n" for r in v),encoding="utf-8")
        manifest["splits"][k]={"sha256":sha(f.read_bytes()),"documents":len(v),"tokens":sum(r["tokens"] for r in v),"groups":len(group_sets[k]),"areas":dict(areas[k])}
    dump(out/"excluidos.json",excluded);dump(out/"manifest.json",manifest)
    print(json.dumps(manifest,ensure_ascii=False,indent=2))
if __name__=="__main__":main()
