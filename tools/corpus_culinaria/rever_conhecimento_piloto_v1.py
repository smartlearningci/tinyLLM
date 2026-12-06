#!/usr/bin/env python3
"""Revisão independente de textos originais; não aprova automaticamente para treino."""
import argparse, hashlib, json, subprocess, tempfile, unicodedata
from pathlib import Path
from collections import Counter
from tokenizers import Tokenizer
from workers_conhecimento import run_batches, record_usage
import time
HASH="e7da31235ce7a28f52d45797ed68fd453072b904ab6d755844f50fe9cdfb550b"
POLICY="""Revê criticamente cada texto didático de culinária PT-PT. Usa AO90, vocabulário de Portugal, linguagem natural e rigor técnico. Não copies fontes nem inventes factos. Corrige afirmações excessivamente gerais, confusão entre técnicas, massa/peso, dispersão/dissolução, métodos possíveis versus obrigatórios. Não uses textura, cor ou tempo como garantia de segurança alimentar. Não introduzas recomendações de segurança alimentar não verificadas, temperaturas internas, conservação ou instruções para grupos vulneráveis. Assinala como verificar_externamente qualquer questão de segurança ou facto técnico material cuja correção não possas assegurar. Mantém o tema original; não transformes em perguntas/respostas. Evita fórmulas repetidas e generalizações. Se o texto estiver correto, conserva-o integralmente. Decisões: manter, corrigir, verificar_externamente, excluir. Para corrigir, fornece o texto integral corrigido. Para as outras decisões, conserva o original. Todas as decisões são propostas, não certificação factual."""
def digest(b):return hashlib.sha256(b).hexdigest()
def dump(p,x):
    t=p.with_suffix(".tmp");t.write_text(json.dumps(x,ensure_ascii=False,indent=2)+"\n",encoding="utf-8");t.replace(p)
def key(s):return " ".join(unicodedata.normalize("NFKC",s).casefold().split())
def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",default="dados/culinaria/conhecimento_v1/piloto_original")
    p.add_argument("--notes",required=True)
    p.add_argument("--tokenizer",default="modelos/ptpt_400m_final/tokenizer.json")
    p.add_argument("--model",default="gpt-6-luna")
    p.add_argument("--batch",type=int,default=5)
    p.add_argument("--limit",type=int,default=0)
    p.add_argument("--workers",type=int,default=8)
    a=p.parse_args()
    if a.batch<1 or a.limit<0 or a.workers<1:p.error("Parâmetros inválidos")
    root=Path(a.root);src=root/"textos_piloto.json";raw=src.read_bytes()
    rows=json.loads(raw);notes_doc=json.loads(Path(a.notes).read_text());notes={x["id"]:x["notes"] for x in notes_doc["documents"]}
    if len({r["id"] for r in rows})!=len(rows):raise ValueError("ID original repetido")
    if not set(notes)<= {r["id"] for r in rows}:raise ValueError("Notas de outro conjunto")
    path=Path(a.tokenizer)
    if digest(path.read_bytes())!=HASH:raise ValueError("Tokenizer incorreto")
    tok=Tokenizer.from_file(str(path))
    if tok.get_vocab_size()!=8000:raise ValueError("Vocabulário incorreto")
    cache=root/"revisao_cache";cache.mkdir(exist_ok=True)
    def cachepath(r):
        return cache/(digest(json.dumps([POLICY,a.model,HASH,r,notes.get(r["id"],"")],ensure_ascii=False,sort_keys=True).encode())+".json")
    def check(r,x):
        if r["id"]!=x["id"] or x["original_sha256"]!=digest(r["text"].encode()):raise ValueError("Origem divergente")
        if x["decision"] not in ("manter","corrigir","verificar_externamente","excluir"):raise ValueError("Decisão inválida")
        if not x["reason"].strip():raise ValueError("Justificação vazia")
        if x["decision"]!="corrigir" and x["text"]!=r["text"]:raise ValueError("Alteração não autorizada")
        n=len(tok.encode(x["text"],add_special_tokens=False).ids)
        if n!=x["tokens"] or not 1<=n<=511:raise ValueError("Tokens inválidos")
        if x["decision"]=="corrigir" and not 60<=len(x["text"].split())<=230:raise ValueError("Comprimento inválido")
        return x
    pending=[r for r in rows if not cachepath(r).exists()]
    batches=[pending[i:i+a.batch] for i in range(0,len(pending),a.batch)]
    jobs=list(enumerate(batches))
    if a.limit:jobs=jobs[:a.limit]
    def worker(i,b):
        short={str(j+1):r for j,r in enumerate(b)}
        inputs=[{"id":j,"area":r["area"],"topic":r["topic"],"text":r["text"],"review_notes":notes.get(r["id"],"")} for j,r in short.items()]
        schema={"type":"object","properties":{"reviews":{"type":"array","minItems":len(b),"maxItems":len(b),"items":{"type":"object","properties":{"id":{"type":"string","enum":list(short)},"decision":{"type":"string","enum":["manter","corrigir","verificar_externamente","excluir"]},"text":{"type":"string"},"reason":{"type":"string"}},"required":["id","decision","text","reason"],"additionalProperties":False}}},"required":["reviews"],"additionalProperties":False}
        results=None
        for attempt in range(3):
            with tempfile.TemporaryDirectory() as d:
                sp=Path(d)/"schema.json";op=Path(d)/"result.json";sp.write_text(json.dumps(schema))
                cmd=["codex","--ask-for-approval","never","-c","model_reasoning_effort=medium","exec","--sandbox","read-only","--skip-git-repo-check","--output-schema",str(sp),"--json","-o",str(op),"--model",a.model,"-"]
                started=time.monotonic()
                try:res=subprocess.run(cmd,input=POLICY+"\n"+json.dumps(inputs,ensure_ascii=False),text=True,capture_output=True,timeout=300,cwd=d)
                except subprocess.TimeoutExpired:print("Timeout; cache preservada");break
                record_usage(root,"review_"+str(i)+"_"+str(attempt),res.stdout,time.monotonic()-started,res.returncode==0 and op.exists())
                if res.returncode or not op.exists():print(res.stderr[-1500:]);break
                try:
                    items=json.loads(op.read_text())["reviews"]
                    if len(items)!=len(short) or {x["id"] for x in items}!=set(short):raise ValueError("IDs inválidos")
                    converted=[]
                    for x in items:
                        r=short[x["id"]];t=x["text"].strip() if x["decision"]=="corrigir" else r["text"]
                        v={"id":r["id"],"topic":r["topic"],"area":r["area"],"original_sha256":digest(r["text"].encode()),"decision":x["decision"],"reason":x["reason"],"text":t,"tokens":len(tok.encode(t,add_special_tokens=False).ids),"review_status":"pending_final"}
                        converted.append((r,check(r,v)))
                    results=converted;break
                except (ValueError,TypeError,KeyError,AttributeError) as e:
                    print("Tentativa inválida",attempt+1,e)
        if results is None:return False
        for r,v in results:dump(cachepath(r),v)
        print("Lote",i+1,"/",len(batches),dict(Counter(v["decision"] for r,v in results)),flush=True)
        return True
    execution=run_batches(jobs,worker,a.workers)
    reviewed=[check(r,json.loads(cachepath(r).read_text())) for r in rows if cachepath(r).exists()]
    dup=Counter(key(x["text"]) for x in reviewed if x["decision"] in ("manter","corrigir"))
    summary={"execution":execution,"status":"REVIEW_ONLY","source_sha256":digest(raw),"review_model":a.model,"total":len(rows),"reviewed":len(reviewed),"pending":len(rows)-len(reviewed),"decisions":dict(Counter(x["decision"] for x in reviewed)),"candidate_tokens":sum(x["tokens"] for x in reviewed if x["decision"] in ("manter","corrigir")),"duplicate_candidates_extra":sum(n-1 for n in dup.values()),"training_authorized":False}
    dump(root/"segunda_revisao.json",reviewed);dump(root/"resumo_segunda_revisao.json",summary)
    print(json.dumps(summary,ensure_ascii=False,indent=2))
if __name__=="__main__":main()
