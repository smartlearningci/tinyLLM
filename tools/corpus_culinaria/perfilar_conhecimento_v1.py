#!/usr/bin/env python3
"""Perfil local de conteúdo culinário, sem exportar texto nem autorizar treino."""
import argparse, collections, hashlib, json, re, sqlite3, unicodedata
from pathlib import Path

def key(s):
    return " ".join(unicodedata.normalize("NFKC",s).casefold().split())

def stats(values):
    if not values: return {"n":0}
    a=sorted(values)
    return {"n":len(a),"sum":sum(a),"min":a[0],"median":a[len(a)//2],"p90":a[int((len(a)-1)*.9)],"p99":a[int((len(a)-1)*.99)],"max":a[-1]}

def text_items(table,p):
    # Excluir URL, HTML original, metadados de rastreio e flags.
    if table=="recipes":
        return [p.get("title",""),*p.get("ingredients",[]),*p.get("steps",[])]
    if table=="techniques":
        return [p.get("title",""),p.get("description",""),*[x.get("text","") for x in p.get("materials",[]) if isinstance(x,dict)],*p.get("steps",[])]
    return [p.get("title",""),*p.get("paragraphs",[])]

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--db",default="dados/culinaria/culinaria.sqlite")
    ap.add_argument("--out",default="dados/culinaria/conhecimento_v1/perfil.json")
    ap.add_argument("--tokenizer",help="Diretório local do tokenizer; opcional. Sem download.")
    a=ap.parse_args()
    db=Path(a.db).resolve()
    if not db.is_file(): ap.error("Base de dados inexistente")
    tok=None;tok_status="not_requested"
    if a.tokenizer:
        path=Path(a.tokenizer)
        if path.is_dir():
            try:
                from tokenizers import Tokenizer
                tokenizer_file=path/"tokenizer.json"
                if hashlib.sha256(tokenizer_file.read_bytes()).hexdigest()!="e7da31235ce7a28f52d45797ed68fd453072b904ab6d755844f50fe9cdfb550b": raise ValueError("Hash do tokenizer diferente do modelo base")
                tok=Tokenizer.from_file(str(tokenizer_file))
                if tok.get_vocab_size()!=8000: raise ValueError("Vocabulário diferente de 8000")
                tok_status="loaded"
            except (ImportError,OSError,ValueError) as e:
                tok=None;tok_status="unavailable: "+type(e).__name__
        else: tok_status="directory_not_found"
    report={"database_sha256":hashlib.sha256(db.read_bytes()).hexdigest(),"tokenizer_status":tok_status,"context":512,"tables":{},"status":"PROFILE_ONLY","training_authorized":False}
    with sqlite3.connect(db.as_uri()+"?mode=ro",uri=True) as con:
        con.row_factory=sqlite3.Row
        for table in ("recipes","techniques","articles"):
            count=collections.Counter(); lens=collections.defaultdict(list); titles=collections.Counter(); documents=collections.Counter(); steps=collections.Counter();categories=collections.Counter()
            for row in con.execute(f"SELECT * FROM {table}"):
                p=json.loads(row["payload"]); count["documents"]+=1
                items=[x.strip() for x in text_items(table,p) if isinstance(x,str) and x.strip()]
                text="\n".join(items); words=len(text.split())
                titles[key(p.get("title",""))]+=1
                documents[hashlib.sha256(key(text).encode()).hexdigest()]+=1
                lens["document_chars"].append(len(text));lens["document_words"].append(words)
                count["marked_eligible"]+=str(row["training_eligible"])=="1"
                count["nonempty_documents"]+=bool(text)
                if tok is not None:
                    n=len(tok.encode(text,add_special_tokens=False).ids)
                    lens["document_tokens"].append(n);count["over_511_tokens"]+=n>511
                units=p.get("steps",[]) if table!="articles" else p.get("paragraphs",[])
                for unit in units:
                    if not isinstance(unit,str) or not unit.strip():count["empty_units"]+=1;continue
                    lens["unit_words"].append(len(unit.split()))
                    steps[hashlib.sha256(key(unit).encode()).hexdigest()]+=1
                    if tok is not None:
                        n=len(tok.encode(unit,add_special_tokens=False).ids);lens["unit_tokens"].append(n);count["units_over_511_tokens"]+=n>511
                if table=="recipes":
                    categories[str(p.get("category") or "unknown")]+=1
                    evidence=p.get("time_evidence",[])
                    count["with_duration_evidence"]+=any(isinstance(e,dict) and bool(e.get("durations")) for e in evidence)
                    count["with_temperature_evidence"]+=any(isinstance(e,dict) and bool(e.get("temperatures")) for e in evidence)
                    count["with_pending_ingredients"]+=any(isinstance(e,dict) and (e.get("c1_quantity_review")=="pending" or e.get("review_decision")=="unknown") for e in p.get("ingredient_entries",[]))
            report["tables"][table]={"counts":dict(count),"lengths":{k:stats(v) for k,v in lens.items()},"duplicate_titles_extra":sum(n-1 for n in titles.values()),"duplicate_documents_extra":sum(n-1 for n in documents.values()),"repeated_units_extra":sum(n-1 for n in steps.values()),"categories":dict(categories)}
    out=Path(a.out);out.parent.mkdir(parents=True,exist_ok=True)
    tmp=out.with_suffix(".tmp");tmp.write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf-8");tmp.replace(out)
    print(json.dumps(report,ensure_ascii=False,indent=2))
    print("Nenhum texto de origem exportado. Medições não autorizam treino.")
if __name__=="__main__":main()
