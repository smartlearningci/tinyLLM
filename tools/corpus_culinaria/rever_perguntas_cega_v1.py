#!/usr/bin/env python3
"""Blind semantic review of generated questions, with resumable eight-worker batches."""
import argparse,hashlib,json,re,subprocess,tempfile,time
from pathlib import Path
from collections import Counter
from workers_conhecimento import run_batches,record_usage
from gerar_conhecimento_piloto_v1 import dump,key
POLICY="""Avalia cada pergunta original para um assistente de cozinha PT-PT. Primeiro determina, independentemente do alvo, a intenção observada: A lista completa de ingredientes; B ajustar globalmente todas as quantidades para dobro, metade ou número de pessoas; C verificar se uma quantidade disponível de um ingrediente chega ou quanto falta; X outra intenção, incluindo excedente, substituição, quantidade de um único ingrediente sem disponibilidade, passos ou ambiguidade. Extrai para B exatamente Dobro da receita, Metade da receita ou N pessoas (1 pessoa no singular); para C a quantidade e ingrediente expressos em Tenho N unidade de ingrediente. Usa algarismos e abreviações de unidades; preserva o nome do ingrediente, não inventes informação. A/X têm parâmetro vazio. Avalia naturalidade 1-5: 1 ininteligível, 2 artificial, 3 aceitável mas pouco natural, 4 natural, 5 espontânea e idiomática. Não penalizes uma pergunta curta. Não reescrevas. Não conheces o alvo esperado. Devolve exatamente uma avaliação por ID."""
def sha(b):return hashlib.sha256(b).hexdigest()
def norm(s):return key(s).rstrip(".").replace("1 pessoa","1 pessoa") 
def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",required=True)
    p.add_argument("--workers",type=int,default=8)
    p.add_argument("--batch",type=int,default=12)
    p.add_argument("--model",default="gpt-6-luna")
    p.add_argument("--pilot-gate",action="store_true")
    a=p.parse_args()
    if min(a.workers,a.batch)<1:p.error("Parâmetros inválidos")
    root=Path(a.root);src=root/"perguntas_para_revisao.json";raw=src.read_bytes();rows=json.loads(raw)
    if not rows:raise ValueError("Sem perguntas")
    generation=json.loads((root/"resumo.json").read_text())
    if generation["recipes_completed"]!=generation["recipes_selected"]:raise ValueError("Geração incompleta")
    cache=root/"review_cache";cache.mkdir(exist_ok=True)
    def cachepath(r):
        return cache/(sha(json.dumps([POLICY,a.model,r["question"]],ensure_ascii=False).encode())+".json")
    def check(v):
        if v["label"] not in "ABCX" or len(v["label"])!=1 or not 1<=v["naturalness"]<=5 or not isinstance(v["parameter"],str):raise ValueError("Avaliação inválida")
        return v
    pending=[r for r in rows if not cachepath(r).exists()]
    batches=[pending[i:i+a.batch] for i in range(0,len(pending),a.batch)]
    def worker(i,b):
        short={str(j+1):r for j,r in enumerate(b)}
        inputs=[{"id":j,"question":r["question"]} for j,r in short.items()]
        schema={"type":"object","properties":{"reviews":{"type":"array","minItems":len(b),"maxItems":len(b),"items":{"type":"object","properties":{"id":{"type":"string","enum":list(short)},"label":{"type":"string","enum":["A","B","C","X"]},"parameter":{"type":"string"},"naturalness":{"type":"integer","minimum":1,"maximum":5}},"required":["id","label","parameter","naturalness"],"additionalProperties":False}}},"required":["reviews"],"additionalProperties":False}
        for attempt in range(3):
            with tempfile.TemporaryDirectory() as d:
                sp=Path(d)/"schema.json";op=Path(d)/"result.json";sp.write_text(json.dumps(schema))
                cmd=["codex","--ask-for-approval","never","-c","model_reasoning_effort=medium","exec","--sandbox","read-only","--skip-git-repo-check","--output-schema",str(sp),"--json","-o",str(op),"--model",a.model,"-"]
                start=time.monotonic()
                try:res=subprocess.run(cmd,input=POLICY+"\n"+json.dumps(inputs,ensure_ascii=False),text=True,capture_output=True,timeout=120,cwd=d)
                except subprocess.TimeoutExpired:
                    print("Timeout Codex",i+1,"tentativa",attempt+1,"(120 s)",flush=True)
                    time.sleep(5)
                    continue
                record_usage(root,f"blind_review_{i}_{attempt}",res.stdout,time.monotonic()-start,res.returncode==0 and op.exists())
                if res.returncode or not op.exists():
                    detail=(res.stderr+"\n"+res.stdout)[-2500:]
                    print("Falha Codex revisão",i+1,"tentativa",attempt+1,"exit",res.returncode,detail,flush=True)
                    if re.search(r"usage limit|quota exceeded|insufficient_quota|authentication|unauthorized|sign in",detail,re.I):return False
                    time.sleep(5)
                    continue
                try:
                    vv=json.loads(op.read_text())["reviews"]
                    if len(vv)!=len(short) or {v["id"] for v in vv}!=set(short):raise ValueError("IDs inválidos")
                    for v in vv:check(v)
                except (ValueError,TypeError,KeyError,AttributeError) as e:
                    print("Revisão inválida",i+1,attempt+1,e,flush=True);continue
                for v in vv:dump(cachepath(short[v["id"]]),{k:x for k,x in v.items() if k!="id"})
                print("Revisão",i+1,"/",len(batches),flush=True);return True
        print("Lote de revisão pendente",i+1,"; continuar restantes",flush=True)
        return True
    execution=run_batches(list(enumerate(batches)),worker,a.workers)
    reviewed=[];counts=Counter();classes={k:Counter() for k in "ABC"}
    for r in rows:
        if not cachepath(r).exists():continue
        v=check(json.loads(cachepath(r).read_text()))
        label_ok=v["label"]==r["label"]
        param_ok=norm(v["parameter"])==norm(r["parameter"])
        natural=v["naturalness"]>=4
        accepted=label_ok and param_ok and natural
        counts["label_ok"]+=label_ok;counts["parameter_ok"]+=param_ok;counts["natural"]+=natural;counts["accepted"]+=accepted
        cc=classes[r["label"]];cc["reviewed"]+=1;cc["accepted"]+=accepted
        reviewed.append({**r,"blind_review":v,"candidate_accepted":accepted,"training_authorized":False})
    n=len(rows);complete=len(reviewed)==n
    # Gate is deliberately a screening criterion, not factual certification.
    passed=complete and counts["accepted"]/n>=.75 and all(v["reviewed"]>=20 and v["accepted"]/v["reviewed"]>=.65 for v in classes.values())
    report={"status":"REVIEW_ONLY","training_authorized":False,"source_sha256":sha(raw),"total":n,"reviewed":len(reviewed),"counts":dict(counts),"classes":{k:dict(v) for k,v in classes.items()},"pilot_gate_passed":passed,"execution":execution,"limitations":["Same-model blind review; not independent human validation","Strict literal parameter comparison may reject equivalent formats","No source permissions confirmed","No train/validation/test assignment yet"]}
    dump(root/"revisao_cega.json",reviewed);dump(root/"resumo_revisao_cega.json",report)
    print(json.dumps(report,ensure_ascii=False,indent=2))
    if not complete or (a.pilot_gate and not passed):raise SystemExit(2)
if __name__=="__main__":main()
