#!/usr/bin/env python3
"""C0 económico: reutilização V3, lotes grandes, auditoria cega compacta.
O piloto usa 20 exemplos por classe. A produção usa TARGETS.
Quotas de estilo são metas de distribuição, não bloqueios por lote.
"""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
import time
from classificador_c0 import CLASSES, TARGETS, key, load_data
from gerar_classificador_c0 import RULES, DEFINITIONS, QUOTAS, ESTILOS, THEMES, TOPICS_I, TOPICS_J
from preparar_piloto_c0 import VALIDATION, TEST

VERSION="c0-v4-compact-1"
QUOTA_ERRORS=("usage limit","usage cap","quota exceeded","rate limit exceeded",
              "rate_limit_exceeded","too many requests","usage_limit_reached",
              "weekly usage","limit reached")

def compact(obj):
    return json.dumps(obj,ensure_ascii=False,separators=(",",":"))

def digest(obj):
    return hashlib.sha256(compact(obj).encode()).hexdigest()

def read(p):
    return json.loads(p.read_text(encoding="utf-8"))

def save(p,obj):
    tmp=p.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj,ensure_ascii=False,indent=2),encoding="utf-8")
    tmp.replace(p)

def usage(events):
    u={}
    for line in events.splitlines():
        try: e=json.loads(line)
        except ValueError: continue
        if e.get("type")=="turn.completed": u=e.get("usage") or {}
    return {k:int(u.get(k) or 0) for k in ("input_tokens","output_tokens","cached_input_tokens")}

def good_question(q):
    return isinstance(q,str) and bool(q.strip()) and "\n" not in q and len(q)<=400

class Stop(Exception):
    pass

class Runner:
    def __init__(self,a,folder):
        self.a=a; self.folder=folder; self.calls=0
        folder.mkdir(parents=True,exist_ok=True)
    def call(self,kind,payload,prompt,schema,validate):
        model=(self.a.audit_model or self.a.model) if kind=="audit" else self.a.model
        effort=self.a.audit_reasoning if kind=="audit" else self.a.reasoning
        ident=digest([VERSION,kind,model,effort,payload,prompt,schema])
        dest=self.folder/(kind+"_"+ident+".json")
        if dest.exists():
            rec=read(dest)
            if rec["payload"]!=payload: raise ValueError("Cache incompatível")
            validate(rec["result"])
            return rec["result"]
        # Recuperar resposta de eventos completos sem gastar uma nova chamada.
        for ev in sorted(self.folder.glob(kind+"_"+ident+".*.events.jsonl"),reverse=True):
            raw=ev.read_text(encoding="utf-8")
            if not any('"turn.completed"' in line for line in raw.splitlines()): continue
            for line in reversed(raw.splitlines()):
                try:
                    event=json.loads(line); item=event.get("item") or {}
                    if event.get("type")!="item.completed" or item.get("type")!="agent_message": continue
                    result=json.loads(item["text"]); validate(result)
                except (ValueError,KeyError,TypeError): continue
                save(dest,{"kind":kind,"payload":payload,"result":result,"usage":usage(raw),"model":model,"reasoning":effort,"recovered":True})
                return result
        if self.a.max_new_calls and self.calls>=self.a.max_new_calls:
            raise Stop("Limite local de chamadas atingido; retomar com o mesmo comando.")
        attempt=1
        while (self.folder/(kind+"_"+ident+f".{attempt:03d}.events.jsonl")).exists(): attempt+=1
        prefix=self.folder/(kind+"_"+ident+f".{attempt:03d}")
        self.calls+=1
        started=time.monotonic()
        with tempfile.TemporaryDirectory() as d:
            sp=Path(d)/"schema.json"; op=Path(d)/"out.json"
            sp.write_text(compact(schema),encoding="utf-8")
            cmd=[self.a.codex,"--ask-for-approval","never","-c","model_reasoning_effort="+effort,"exec","--sandbox","read-only","--skip-git-repo-check","--output-schema",str(sp),"--json","-o",str(op),"--model",model,"-"]
            try:
                res=subprocess.run(cmd,input=prompt,text=True,capture_output=True,timeout=600,cwd=d)
            except subprocess.TimeoutExpired as e:
                raw=e.stdout or ""
                if isinstance(raw,bytes): raw=raw.decode(errors="replace")
                Path(str(prefix)+".events.jsonl").write_text(raw,encoding="utf-8")
                raise Stop("Timeout Codex; retomar sem perder chamadas concluídas.")
            Path(str(prefix)+".events.jsonl").write_text(res.stdout,encoding="utf-8")
            Path(str(prefix)+".stderr.txt").write_text(res.stderr,encoding="utf-8")
            if any(k in (res.stdout+res.stderr).casefold() for k in QUOTA_ERRORS):
                raise Stop("Plafond Codex atingido. Nenhuma nova chamada será iniciada.")
            if res.returncode or not op.exists():
                raise Stop("Codex interrompido: "+res.stderr[-400:])
            result=read(op); validate(result)
        u=usage(res.stdout)
        save(dest,{"kind":kind,"payload":payload,"result":result,"usage":u,"model":model,"reasoning":effort,"seconds":round(time.monotonic()-started,2)})
        print(kind,"chamada",self.calls,"tokens",u,flush=True)
        return result

def generation(runner,split,c,seq,n,styles,avoid):
    spec=dict(zip(CLASSES,DEFINITIONS))
    themes=TOPICS_I if c=="I" else TOPICS_J if c=="J" else THEMES
    offset=(seq*3+{"train":0,"validation":3,"test":7}[split])%len(themes)
    theme="; ".join(themes[(offset+j)%len(themes)] for j in range(4))
    constraints={"B":"Só número de pessoas, dobro ou metade.","C":"Ingrediente e quantidade disponível explícitos.","K":"Dúvida genuína ou múltiplas intenções; não pedido claro não suportado.","J":"Pedido culinário fora das funções atuais; varia entre conservação, nutrição, utensílios e criação."}
    constraints.update({
        "E":"Varia passos numerados, ordem de ações, primeiro/último passo e momento de adicionar ingredientes.",
        "I":"Varia assuntos não culinários. Inclui perguntas sobre tempos, temperaturas, quantidades, instruções e trocas em contextos explicitamente não culinários.",
        "J":"Varia pedidos culinários claros não suportados: congelação, conservação, nutrição, compras, utensílios e criação de receitas. Não confundas troca de utensílio com troca de ingrediente.",
        "K":"Varia referências sem antecedente, ingrediente ou quantidade disponível em falta, pedidos incompletos e duas intenções distintas. Não confundas com pedidos claros não suportados.",
        "F":"Pede como executar técnicas variadas, não a ordem ou duração de passos."
    })
    # Converter défices acumulados em metas para este pedido, nunca pedir
    # centenas de exemplos de cada estilo num lote de 60.
    weights=styles if sum(styles.values()) else QUOTAS
    total=sum(weights.values())
    quotas={e:n*v//total for e,v in weights.items()}
    for e in sorted(weights,key=lambda e:(n*weights[e]%total,weights[e]),reverse=True)[:n-sum(quotas.values())]:
        quotas[e]+=1
    styles=quotas
    payload={"split":split,"class":c,"seq":seq,"n":n,"styles":styles,"theme":theme}
    prompt=(f"Escreve {n} perguntas originais PT-PT para uma receita selecionada, sem histórico. "
            f"TODAS com a intenção: {spec[c]} {constraints.get(c,'')} Tema: {theme}. "
            f"Distribuição aproximada de estilos: {compact(styles)}. Curtas: 2-5 palavras; "
            "coloquiais: oralidade; implícitas: pedido indireto claro; erro: lapso real de escrita; complexas: contexto adicional. "
            "Varia situações, vocabulário e estruturas. Não incluas outras intenções. Apenas JSON questions. "
            f"Evita repetir: {compact(avoid[-12:])}.")
    schema={"type":"object","properties":{"questions":{"type":"array","items":{"type":"string"},"minItems":n,"maxItems":n}},"required":["questions"],"additionalProperties":False}
    def validate(r):
        qs=r.get("questions")
        if not isinstance(qs,list) or len(qs)!=n or any(not good_question(q) for q in qs): raise ValueError("Geração inválida")
    return runner.call("gen",payload,prompt,schema,validate)["questions"]

def classify(runner,qs):
    payload={"questions":qs}
    prompt=("Classifica cada pergunta independentemente, sem responder. "+RULES+
            " Estilo predominante: curta (2-5 palavras), erro (lapso evidente), coloquial, implicita, complexa ou direta. "
            "certain=true só quando classe inequívoca, inclusive K. IDs exatos, sem explicações. Perguntas: "+
            compact([{"id":i,"q":q} for i,q in enumerate(qs)]))
    schema={"type":"object","properties":{"decisions":{"type":"array","items":{"type":"object","properties":{
        "id":{"type":"integer"},"label":{"type":"string","enum":list(CLASSES)},"certain":{"type":"boolean"},
        "style":{"type":"string","enum":list(QUOTAS)}},"required":["id","label","certain","style"],"additionalProperties":False}}},"required":["decisions"],"additionalProperties":False}
    def validate(r):
        ds=r.get("decisions")
        if not isinstance(ds,list) or len(ds)!=len(qs) or sorted(d["id"] for d in ds)!=list(range(len(qs))) or any(d["label"] not in CLASSES or d["style"] not in QUOTAS or type(d["certain"]) is not bool for d in ds):
            raise ValueError("Auditoria inválida")
    ds=runner.call("audit",payload,prompt,schema,validate)["decisions"]
    return {qs[d["id"]]:d for d in ds}

def legacy_pool(root,a):
    """Importa decisões V3 comprovadamente ligadas ao texto; não repete auditorias."""
    candidates=[]; votes={}
    def add(q,c,g,d=None):
        if not good_question(q): return
        split=g.split("_")[0]
        if split not in TARGETS or c not in CLASSES: return
        candidates.append({"question":q,"label":c,"group":g})
        if d and d.get("label") in CLASSES and type(d.get("certain")) is bool and d.get("style") in QUOTAS:
            if q not in votes: votes[q]=d
    # Prioridade aos lotes completos e já auditados.
    for f in sorted((root/"validados_v3").glob("*.json")):
        for r in read(f):
            d=r.get("audit",{})
            if d.get("label")==r["label"] and d.get("certain") is True: add(r["question"],r["label"],r["group"],d)
    model=a.audit_model or a.model
    for folder,legacy in [("validados_v2",True),("batches",True),("candidatos_v3",False),("candidatos_v2",False)]:
        for f in sorted((root/folder).glob("*.json")):
            parts=f.stem.split("_")
            if len(parts)<3 or parts[0] not in TARGETS or parts[1] not in CLASSES: continue
            g="_".join(parts[:3]); c=parts[1]
            rows=read(f); qs=[r["question"] for r in rows] if legacy else rows
            if not isinstance(qs,list) or not qs or any(not good_question(q) for q in qs): continue
            h=hashlib.sha256(json.dumps(["c0-v3",model,RULES,qs],ensure_ascii=False).encode()).hexdigest()
            ap=root/"auditoria_v3"/(h+".json")
            ds={}
            if ap.exists():
                items=read(ap).get("decisions",[])
                if len(items)==len(qs) and sorted(d["id"] for d in items)==list(range(len(qs))):
                    ds={d["id"]:d for d in items}
            for i,q in enumerate(qs): add(q,c,g,ds.get(i))
    return candidates,votes

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--dir",default="dados/culinaria/classificador_c0")
    p.add_argument("--model",default="gpt-6-luna"); p.add_argument("--audit-model")
    p.add_argument("--reasoning",choices=["low","medium","high"],default="low")
    p.add_argument("--audit-reasoning",choices=["low","medium","high"],default="low")
    p.add_argument("--batch-size",type=int,default=60)
    p.add_argument("--audit-size",type=int,default=60)
    p.add_argument("--max-new-calls",type=int,default=20,help="0 sem limite local")
    stages=p.add_mutually_exclusive_group()
    stages.add_argument("--full",action="store_true",help="Dataset de 14300; por omissão piloto de 220")
    stages.add_argument("--stage2",action="store_true",help="1100 treino + 110 validação + 220 teste")
    p.add_argument("--codex",default="codex")
    a=p.parse_args()
    if not 10<=a.batch_size<=100 or not 10<=a.audit_size<=100 or a.max_new_calls<0: p.error("Limites inválidos")
    root=Path(a.dir); work=root/"economico_v4"; work.mkdir(parents=True,exist_ok=True)
    config={"version":VERSION,"model":a.model,"audit_model":a.audit_model or a.model,"reasoning":a.reasoning,"audit_reasoning":a.audit_reasoning}
    cfg=work/"config.json"
    if cfg.exists() and read(cfg)!=config:
        p.error("Modelo ou raciocínio alterado; preserva a execução anterior ou usa outro --dir.")
    if not cfg.exists(): save(cfg,config)
    runner=Runner(a,work/"calls")
    targets=TARGETS if a.full else {"train":100,"validation":10,"test":20} if a.stage2 else {"train":20}
    candidates,votes=legacy_pool(root,a)
    # Fixar o treino do piloto como subconjunto, sem voltar a auditar.
    pilot=root/"dataset_piloto"/"train.jsonl"
    if (a.stage2 or a.full) and pilot.exists():
        previous=[json.loads(line) for line in pilot.read_text(encoding="utf-8").splitlines() if line.strip()]
        if len(previous)!=220 or Counter(r["label"] for r in previous)!=dict.fromkeys(CLASSES,20):
            raise ValueError("Piloto anterior inválido")
        for row in previous:
            d=row.get("audit",{})
            if not good_question(row["question"]) or d.get("label")!=row["label"] or d.get("certain") is not True: raise ValueError("Piloto sem voto válido")
            votes[row["question"]]=d
        candidates=previous+candidates
    # Recupera todas as chamadas concluídas V4. Nunca reenvia perguntas já auditadas.
    seqs=Counter()
    for f in sorted(runner.folder.glob("gen_*.json")):
        rec=read(f); pl=rec["payload"]; split,c,seq=pl["split"],pl["class"],pl["seq"]
        seqs[(split,c)]=max(seqs[(split,c)],seq+1)
        for q in rec["result"]["questions"]: candidates.append({"question":q,"label":c,"group":f"{split}_{c}_v4_{seq:06d}"})
    for f in sorted(runner.folder.glob("audit_*.json")):
        rec=read(f); qs=rec["payload"]["questions"]
        for d in rec["result"]["decisions"]: votes[qs[d["id"]]]=d
    reserved={key(q) for src in (VALIDATION,TEST) for qs in src.values() for q in qs}
    def collect():
        accepted={ (s,c):[] for s in targets for c in CLASSES }; seen=set(reserved)
        for r in candidates:
            q=r["question"]; c=r["label"]; s=r["group"].split("_")[0]; d=votes.get(q)
            if (s,c) not in accepted or not d or d["label"]!=c or d["certain"] is not True: continue
            k=key(q)
            if k in seen or len(accepted[s,c])>=targets[s]: continue
            seen.add(k)
            style="curta" if 2<=len(q.split())<=5 else d["style"]
            if style=="curta" and not 2<=len(q.split())<=5: style="direta"
            accepted[s,c].append({**r,"style":style,"audit":d})
        return accepted,seen
    def report():
        accepted,_=collect()
        calls=[read(f) for f in runner.folder.glob("*.json")]
        tokens=Counter()
        for rec in calls: tokens.update(rec.get("usage",{}))
        # Eventos incluem tentativas sem resposta final; úteis para medir consumo conhecido.
        observed=Counter()
        for f in runner.folder.glob("*.events.jsonl"): observed.update(usage(f.read_text(encoding="utf-8")))
        stats={"accepted":{s:{c:len(accepted[s,c]) for c in CLASSES} for s in targets},
               "styles":{s:dict(Counter(r["style"] for c in CLASSES for r in accepted[s,c])) for s in targets},
               "successful_calls":dict(Counter(r["kind"] for r in calls)),
               "tokens_successful_calls":dict(tokens),"tokens_recorded_events":dict(observed),
               "new_calls_this_run":runner.calls}
        save(work/"estado.json",stats); print(json.dumps(stats,ensure_ascii=False,indent=2),flush=True)
        return accepted
    try:
        # Auditoria em bloco de candidatos anteriores ainda sem voto, só para classes em falta.
        while True:
            accepted,seen=collect()
            order="KIJEFABCDGH" if a.stage2 else "".join(CLASSES)
            missing=[(s,c) for s in targets for c in order if len(accepted[s,c])<targets[s]]
            if not missing: break
            pending=[]; local=set()
            for r in candidates:
                q=r["question"]; sc=(r["group"].split("_")[0],r["label"])
                if sc in missing and q not in votes and key(q) not in seen and q not in local:
                    pending.append(q); local.add(q)
                if len(pending)>=a.audit_size: break
            if pending:
                votes.update(classify(runner,pending)); continue
            # Um pedido grande, uma classe. Metas de estilo globais, sem bloqueio por lapso.
            s,c=missing[0]
            current=accepted[s,c]; deficit=targets[s]-len(current)
            n=min(a.batch_size,max(10,(deficit*3+1)//2))
            counts=Counter(r["style"] for r in current)
            needs={e:max(0,round(targets[s]*v/20)-counts[e]) for e,v in QUOTAS.items()}
            seq=seqs[s,c]
            qs=generation(runner,s,c,seq,n,needs,[r["question"] for r in current])
            seqs[s,c]+=1
            for q in qs: candidates.append({"question":q,"label":c,"group":f"{s}_{c}_v4_{seq:06d}"})
            print(s,c,"candidatos",n,"em falta",deficit,flush=True)
    except (Stop,ValueError,KeyError,TypeError) as e:
        print("Pausa:",e,flush=True); report(); return 1
    accepted=report()
    out=root/("dataset_v4" if a.full else "dataset_stage2" if a.stage2 else "dataset_piloto")
    out.mkdir(parents=True,exist_ok=True)
    partitions={s:[r for c in CLASSES for r in accepted[s,c]] for s in targets}
    if not a.full and not a.stage2:
        for s,src in (("validation",VALIDATION),("test",TEST)):
            partitions[s]=[{"question":q,"label":c,"group":f"piloto_{s}_{c}","source":"author_assistant"} for c,qs in src.items() for q in qs]
    for s,rows in partitions.items():
        dest=out/(s+".jsonl"); tmp=dest.with_suffix(".tmp")
        tmp.write_text("".join(compact(r)+"\n" for r in rows),encoding="utf-8"); tmp.replace(dest)
    load_data(out,targets if a.full or a.stage2 else {"train":20,"validation":5,"test":5})
    print("PRONTO:",out,"— avaliação preliminar; falta revisão semântica e quase duplicados.")
    return 0
if __name__=="__main__":
    raise SystemExit(main())
