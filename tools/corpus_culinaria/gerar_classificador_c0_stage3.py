#!/usr/bin/env python3
"""Stage3: quotas rígidas por subtipo, auditoria cega, retoma determinística.
Não altera Stage2. Testes anteriores ficam reservados, não são treino.
"""
import argparse
import threading
import fcntl
import subprocess
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from collections import Counter, defaultdict
import json
from pathlib import Path
import random
import re
import unicodedata
from classificador_c0 import CLASSES, load_data
from gerar_classificador_c0 import RULES
from gerar_classificador_c0_economico import VERSION, QUOTA_ERRORS, digest, Stop, compact, read, save, good_question, usage
from preparar_piloto_c0 import VALIDATION, TEST

SUB={
"A":["quantidade de ingrediente específico","lista completa de ingredientes","presença ou ausência de ingrediente","quantidades de vários ingredientes","quantidade por componente da receita, sem ajuste"],
"B":["número de pessoas em algarismos","número de pessoas por extenso","número de convidados com contexto adicional","dobro da receita","metade da receita"],
"C":["contagem disponível de unidades, com comparação","massa disponível, com comparação","volume disponível, com comparação","quantidade disponível por extenso, com comparação","quantidade fracionária ou decimal disponível, com comparação"],
"D":["alternativa por falta de ingrediente","alternativa por preferência pessoal","alternativa por restrição alimentar explícita, sem aconselhamento médico","troca entre dois ingredientes identificados","alternativa a ingrediente numa preparação específica"],
"E":["primeiro ou último passo","consulta de passo numerado","passo seguinte com passo atual explicitado","momento de adicionar ingrediente","ordem de ações da receita"],
"F":["técnicas de corte e preparação","técnicas de mistura e batimento","técnicas de confeção ao lume","técnicas de forno e pastelaria","técnicas de preparação e acabamento, como executar"],
"G":["duração no forno","duração ao lume","duração de repouso ou fermentação","duração de técnica de preparação","tempo total ou de etapa da receita"],
"H":["temperatura do forno","temperatura de confeção ao lume ou óleo","temperatura de ingredientes na preparação","temperatura de etapa de confeção","temperatura em técnica culinária, não conservação"],
"I":["informática e tecnologia","transportes e deslocações","escola e trabalho","compras não alimentares e substituição de objetos","desporto, entretenimento e outras atividades não culinárias"],
"J":["criação de receita nova","conservação ou congelação","nutrição e calorias","utensílios e equipamento","listas de compras e planeamento de menus","métodos alternativos de confeção","rendimento em unidades finais ou fator arbitrário","apresentação e empratamento","custos e orçamento culinário","aproveitamento de sobras criando novo prato"],
"K":["referência sem antecedente identificável","quantidade disponível em falta","ingrediente não identificado na comparação","ausência de ingrediente sem pedido de alternativa","duas intenções distintas na mesma pergunta"]
}
# Cada subtipo recebe 50 (J) ou 100 (restantes) exemplos de treino.
TARGET={"train":500,"validation":50,"test":100}
STYLES=["curta","direta","coloquial","implicita","erro","complexa"]
FIXED=["Quantos ovos preciso?","E para oito pessoas?","Só tenho dois ovos. Chegam?","O que posso usar em vez dos ovos?","Quando junto os ovos?","Como bato as claras em castelo?","Quanto tempo bato os ovos?","A que temperatura cozem os ovos?","Como atualizo o Linux?","Posso congelar o bolo?","E agora, quanto ponho?"]

def key(q):
    return " ".join(re.findall(r"\w+",unicodedata.normalize("NFKC",q).casefold()))

def quota(s,c):
    return TARGET[s]//len(SUB[c])

def read_jsonl(path):
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]

def schema_array(name,props,required,n):
    return {"type":"object","properties":{name:{"type":"array","minItems":n,"maxItems":n,
        "items":{"type":"object","properties":props,"required":required,"additionalProperties":False}}},
        "required":[name],"additionalProperties":False}

def valid_decisions(items,n):
    """Não adivinhar IDs, classes ou subtipos; rejeitar IDs repetidos."""
    if not isinstance(items,list): return []
    counts=Counter(d["id"] for d in items if isinstance(d,dict) and type(d.get("id")) is int)
    valid=[]
    for d in items:
        if not isinstance(d,dict): continue
        i=d.get("id"); label=d.get("label"); subtype=d.get("subtype")
        if type(i) is not int or not 0<=i<n or counts[i]!=1: continue
        if not isinstance(label,str) or label not in SUB: continue
        if type(subtype) is not int or not -1<=subtype<len(SUB[label]): continue
        if d.get("style") not in STYLES: continue
        if type(d.get("certain")) is not bool or type(d.get("natural")) is not bool: continue
        valid.append(d)
    return valid

def audit(runner,questions,revision=0):
    payload={"stage":3,"questions":questions,"taxonomy":SUB}
    if revision: payload["revision"]=revision
    prompt=("Auditoria CEGA. Classifica as perguntas PT-PT sem ver a intenção de geração. "+RULES+
        "\nSubtipos por classe, numerados a partir de zero: "+compact(SUB)+
        "\nEscolhe label A-K e subtype (índice da classe escolhida). certain=true apenas se a intenção e o subtipo forem claros. "
        "Em A, dá prioridade ao subtipo 4 quando a quantidade é pedida especificamente para um componente nomeado (recheio, cobertura, massa, molho, etc.), mesmo que seja um só ingrediente. "
        "Exemplo: 'Que quantidade de açúcar leva a cobertura?' é A4; 'Quanto açúcar leva a receita?' é A0. "
        "Uma pergunta sobre a lista completa dos ingredientes da receita é A1; presença sem quantidade é A2; vários ingredientes identificados sem componente específico é A3. "
        "Em B, dobro/metade têm prioridade; depois número de convidados com contexto adicional; nos restantes, distingue algarismos de números por extenso. "
        "Em C, dá prioridade a valores fracionários ou decimais; depois números por extenso; nos restantes, distingue unidades, massa e volume. "
        "natural=true apenas se a pergunta soar plausível em PT-PT; lapsos ortográficos naturais são aceitáveis. "
        "Se nenhum subtipo encaixar, usa -1 e certain=false. Estilo: curta (2-5 palavras), direta, coloquial, implicita, erro, complexa. "
        "Não resolvas perguntas. IDs exatos. "+compact([{"id":i,"q":q} for i,q in enumerate(questions)]))
    schema=schema_array("decisions",{"id":{"type":"integer"},"label":{"type":"string","enum":list(CLASSES)},
        "subtype":{"type":"integer"},"certain":{"type":"boolean"},"natural":{"type":"boolean"},
        "style":{"type":"string","enum":STYLES}},["id","label","subtype","certain","natural","style"],len(questions))
    def validate(r):
        if not isinstance(r,dict) or not isinstance(r.get("decisions"),list):
            raise ValueError("Auditoria sem lista de decisões")
    raw=runner.call("audit",payload,prompt,schema,validate)["decisions"]
    valid=valid_decisions(raw,len(questions))
    if len(valid)!=len(questions):
        print("AVISO auditoria:",len(valid),"/",len(questions),
              "decisões tecnicamente válidas; restantes serão reauditadas.",flush=True)
    return valid

def valid_generated(items,c):
    # Quotas pedidas são uma meta de geração. Só as quotas do dataset
    # aceite são obrigatórias. Nunca descartar o lote inteiro por desvios.
    valid=[]
    if not isinstance(items,list):
        return valid
    for x in items:
        if not isinstance(x,dict): continue
        i=x.get("subtype"); q=x.get("question")
        if type(i) is int and 0<=i<len(SUB[c]) and good_question(q):
            valid.append({"subtype":i,"question":q})
    return valid

def generate(runner,s,c,seq,requests,avoid):
    n=sum(requests.values())
    payload={"stage":3,"split":s,"class":c,"seq":seq,"requests":requests,"avoid":avoid}
    prompt=(f"Gera {n} perguntas naturais e diversas em português europeu. Receita selecionada, sem histórico. "
        +RULES+f"\nA classe pretendida é {c}. Quotas EXATAS por subtipo (índices a partir de zero): "
        +compact([{"id":int(i),"n":v,"description":SUB[c][int(i)]} for i,v in requests.items()])
        +"\nVaria construções e ingredientes, não apenas substituições de nomes ou números. "
        "Inclui perguntas curtas (2-5 palavras quando inequívocas), diretas, coloquiais, indiretas, complexas e alguns lapsos realistas. "
        "Evita formulações artificiais e ambiguidade involuntária. Não uses português brasileiro. "
        "Não repitas nem parafraseies de perto estas perguntas: "+compact(avoid)+
        "\nDevolve questions com subtype e question. Não escrevas respostas.")
    schema=schema_array("questions",{"subtype":{"type":"integer"},"question":{"type":"string"}},["subtype","question"],n)
    def validate(r):
        if not isinstance(r,dict) or not isinstance(r.get("questions"),list):
            raise ValueError("Resposta de geração sem lista de perguntas")
        # Guardar também os lotes parciais para permitir retoma sem novo custo.
    raw=runner.call("gen",payload,prompt,schema,validate)["questions"]
    qs=valid_generated(raw,c)
    actual=Counter(str(x["subtype"]) for x in qs)
    if actual!=requests or len(raw)!=len(qs):
        print("AVISO: distribuição do lote diferente da pedida.",
              "válidas",len(qs),"/",len(raw),"recebidas",dict(actual),
              "— serão auditadas e as quotas finais mantêm-se.",flush=True)
    return qs

class RetryableTimeout(Exception):
    pass

class ParallelRunner:
    def __init__(self,a,folder):
        self.a=a; self.folder=folder; self.calls=0
        self.lock=threading.Lock(); self.stopped=threading.Event()
        folder.mkdir(parents=True,exist_ok=True)
    def call(self,kind,payload,prompt,schema,validate):
        for retry in range(self.a.attempts):
            try:
                return self.call_once(kind,payload,prompt,schema,validate)
            except RetryableTimeout:
                if retry+1>=self.a.attempts:
                    raise RetryableTimeout(f"Timeout após {self.a.attempts} tentativas")
                delay=min(60,10*(2**retry))
                print(f"Timeout {kind}: nova tentativa {retry+2}/{self.a.attempts} após {delay}s.",flush=True)
                if self.stopped.wait(delay):
                    raise Stop("Execução em pausa.")
    def call_once(self,kind,payload,prompt,schema,validate):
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
        with self.lock:
            if self.stopped.is_set():
                raise Stop("Execução em pausa.")
            if self.a.max_new_calls and self.calls>=self.a.max_new_calls:
                raise Stop("Limite local de chamadas atingido; retomar com o mesmo comando.")
            self.calls+=1
            call_id=self.calls
        attempt=1
        while (self.folder/(kind+"_"+ident+f".{attempt:03d}.events.jsonl")).exists(): attempt+=1
        prefix=self.folder/(kind+"_"+ident+f".{attempt:03d}")
        started=time.monotonic()
        with tempfile.TemporaryDirectory() as d:
            sp=Path(d)/"schema.json"; op=Path(d)/"out.json"
            sp.write_text(compact(schema),encoding="utf-8")
            cmd=[self.a.codex,"--ask-for-approval","never","-c","model_reasoning_effort="+effort,"exec","--sandbox","read-only","--skip-git-repo-check","--output-schema",str(sp),"--json","-o",str(op),"--model",model,"-"]
            try:
                res=subprocess.run(cmd,input=prompt,text=True,capture_output=True,timeout=self.a.timeout,cwd=d)
            except subprocess.TimeoutExpired as e:
                raw=e.stdout or ""
                if isinstance(raw,bytes): raw=raw.decode(errors="replace")
                Path(str(prefix)+".events.jsonl").write_text(raw,encoding="utf-8")
                if any(k in raw.casefold() for k in QUOTA_ERRORS):
                    self.stopped.set()
                    raise Stop("Plafond Codex atingido.")
                raise RetryableTimeout("Timeout Codex")
            Path(str(prefix)+".events.jsonl").write_text(res.stdout,encoding="utf-8")
            Path(str(prefix)+".stderr.txt").write_text(res.stderr,encoding="utf-8")
            if any(k in (res.stdout+res.stderr).casefold() for k in QUOTA_ERRORS):
                self.stopped.set()
                raise Stop("Plafond Codex atingido. Nenhuma nova chamada será iniciada.")
            if res.returncode or not op.exists():
                raise Stop("Codex interrompido: "+res.stderr[-400:])
            result=read(op); validate(result)
        u=usage(res.stdout)
        save(dest,{"kind":kind,"payload":payload,"result":result,"usage":u,"model":model,"reasoning":effort,"seconds":round(time.monotonic()-started,2)})
        print(kind,"chamada",call_id,"tokens",u,flush=True)
        return result

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--dir",default="dados/culinaria/classificador_c0")
    p.add_argument("--model",default="gpt-6-luna"); p.add_argument("--audit-model")
    p.add_argument("--reasoning",default="low",choices=["low","medium","high"])
    p.add_argument("--audit-reasoning",default="low",choices=["low","medium","high"])
    p.add_argument("--batch-size",type=int,default=80)
    p.add_argument("--audit-size",type=int,default=80)
    p.add_argument("--max-new-calls",type=int,default=20)
    p.add_argument("--codex",default="codex")
    p.add_argument("--workers",type=int,default=8)
    p.add_argument("--timeout",type=int,default=1200,help="Segundos por tentativa Codex")
    p.add_argument("--attempts",type=int,default=3,help="Total de tentativas por chamada")

    a=p.parse_args()
    if not 10<=a.batch_size<=100 or not 10<=a.audit_size<=100 or a.max_new_calls<0: p.error("Limites inválidos")
    if a.timeout<60 or not 1<=a.attempts<=5: p.error("Timeout ou tentativas inválidos")
    if not 1<=a.workers<=32: p.error("--workers deve estar entre 1 e 32")
    root=Path(a.dir); work=root/"stage3_quality_v1"; work.mkdir(parents=True,exist_ok=True)
    lockfile=(work/"coordinator.lock").open("a")
    try: fcntl.flock(lockfile,fcntl.LOCK_EX|fcntl.LOCK_NB)
    except BlockingIOError: p.error("Já existe um coordenador ativo. Não iniciar outra instância.")
    config={"version":1,"taxonomy":SUB,"targets":TARGET,"model":a.model,"audit_model":a.audit_model or a.model,
        "reasoning":a.reasoning,"audit_reasoning":a.audit_reasoning}
    cfg=work/"config.json"
    if cfg.exists() and read(cfg)!=config: p.error("Configuração alterada; não misturar caches.")
    if not cfg.exists(): save(cfg,config)
    runner=ParallelRunner(a,work/"calls")
    old=root/"dataset_stage2"
    previous=load_data(old,{"train":100,"validation":10,"test":20})
    reserved={key(q) for q in FIXED}
    for source in (VALIDATION,TEST):
        reserved.update(key(q) for qs in source.values() for q in qs)
    for s in ("validation","test"):
        reserved.update(key(r["question"]) for r in previous[s])
    # Também reservar perguntas dos testes de extração e formulação já observados.
    for folder in ("dataset_extracao_v1","dataset_respostas_v1","dataset_multitarefa_v1"):
        for s in ("validation","test"):
            f=root/folder/(s+".jsonl")
            if f.exists(): reserved.update(key(r["question"]) for r in read_jsonl(f))
    candidates=[{"question":r["question"],"label":r["label"],"split":"train","group":r["group"],"source":"stage2"} for r in previous["train"]]
    votes={}; seqs=Counter()
    for f in sorted(runner.folder.glob("gen_*.json")):
        rec=read(f); pl=rec["payload"]; s,c,seq=pl["split"],pl["class"],pl["seq"]
        seqs[s,c]=max(seqs[s,c],seq+1)
        for x in valid_generated(rec["result"]["questions"],c):
            candidates.append({"question":x["question"],"label":c,"split":s,"requested_subtype":x["subtype"],"group":f"{s}_{c}_stage3_{seq:06d}","source":"stage3"})
    for f in sorted(runner.folder.glob("audit_*.json")):
        rec=read(f); qs=rec["payload"]["questions"]
        for d in valid_decisions(rec["result"]["decisions"],len(qs)): votes[qs[d["id"]]]=d
    def collect():
        accepted=defaultdict(list); seen=set(reserved); rejects=Counter()
        # Prioridade a treino antigo válido; depois lotes ordenados por sequência.
        for r in candidates:
            q=r["question"]; s,c=r["split"],r["label"]; d=votes.get(q)
            if not d: continue
            if d["label"]!=c or not d["certain"] or not d["natural"] or d["subtype"]<0:
                rejects["audit"]+=1; continue
            i=d["subtype"]
            if "requested_subtype" in r and r["requested_subtype"]!=i:
                rejects["subtype_disagreement"]+=1; continue
            k=key(q)
            if k in seen: rejects["duplicate_or_reserved"]+=1; continue
            if len(accepted[s,c,i])>=quota(s,c): rejects["quota_full"]+=1; continue
            seen.add(k)
            accepted[s,c,i].append({**r,"subtype":i,"subtype_name":SUB[c][i],"style":d["style"],"audit":d})
        return accepted,seen,rejects
    def report():
        accepted,_,rejects=collect()
        stats={"accepted":{s:{c:sum(len(accepted[s,c,i]) for i in range(len(SUB[c]))) for c in CLASSES} for s in TARGET},
            "subtypes":{s:{c:{SUB[c][i]:len(accepted[s,c,i]) for i in range(len(SUB[c]))} for c in CLASSES} for s in TARGET},
            "styles":{s:dict(Counter(r["style"] for c in CLASSES for i in range(len(SUB[c])) for r in accepted[s,c,i])) for s in TARGET},
            "reused_stage2":sum(r["source"]=="stage2" for rows in accepted.values() for r in rows),
            "rejections":dict(rejects),"new_calls_this_run":runner.calls}
        tokens=Counter()
        for f in runner.folder.glob("*.events.jsonl"): tokens.update(usage(f.read_text(encoding="utf-8")))
        stats["tokens_recorded_events"]=dict(tokens)
        save(work/"estado.json",stats)
        print(json.dumps({k:v for k,v in stats.items() if k!="subtypes"},ensure_ascii=False,indent=2),flush=True)
        return accepted
    # Persistir planos antes de lançar subprocessos: a retoma repete os
    # mesmos argumentos e recupera caches/eventos pelo mesmo hash.
    plans=work/"plans"; plans.mkdir(exist_ok=True)
    def run_job(job):
        if job["kind"]=="audit":
            return audit(runner,job["questions"],job.get("revision",0))
        return generate(runner,job["split"],job["class"],job["seq"],job["requests"],job["avoid"])
    def apply(job,result):
        if job["kind"]=="audit":
            qs=job["questions"]
            for d in result: votes[qs[d["id"]]]=d
        else:
            s,c,seq=job["split"],job["class"],job["seq"]
            group=f"{s}_{c}_stage3_{seq:06d}"
            seqs[s,c]=max(seqs[s,c],seq+1)
            # O cache pode já ter sido importado no arranque.
            if not any(r["group"]==group for r in candidates):
                for x in result:
                    candidates.append({"question":x["question"],"label":c,"split":s,"requested_subtype":x["subtype"],"group":group,"source":"stage3"})
    def execute_wave(jobs):
        files=[]
        for job in jobs:
            f=plans/(digest(job)+".json")
            if not f.exists(): save(f,job)
            files.append(f)
        error=None
        timed_out=[]
        with ThreadPoolExecutor(max_workers=a.workers) as pool:
            futures=[pool.submit(run_job,job) for job in jobs]
            try:
                # Aplicar por ordem de planeamento, não por tempo de resposta.
                for job,f,future in zip(jobs,files,futures):
                    try:
                        result=future.result()
                        apply(job,result)
                        if job["kind"]=="audit":
                            valid_ids={d["id"] for d in result}
                            remaining=[q for i,q in enumerate(job["questions"]) if i not in valid_ids and q not in votes]
                            # Alterar o payload (e portanto o hash) para não reler
                            # indefinidamente uma auditoria parcial do cache.
                            if remaining:
                                if len(remaining)==len(job["questions"]):
                                    if len(remaining)==1:
                                        follow={"kind":"audit","questions":remaining,"revision":job.get("revision",0)+1}
                                        fp=plans/(digest(follow)+".json")
                                        if not fp.exists(): save(fp,follow)
                                        if follow["revision"]%a.attempts==0:
                                            timed_out.append(follow)
                                            print("AUDITORIA PENDENTE: decisão individual inválida; retomar mais tarde.",flush=True)
                                        f.unlink(missing_ok=True)
                                        continue
                                    middle=len(remaining)//2
                                    chunks=[remaining[:middle],remaining[middle:]]
                                else:
                                    chunks=[remaining[i:i+a.audit_size] for i in range(0,len(remaining),a.audit_size)]
                                for chunk in chunks:
                                    follow={"kind":"audit","questions":chunk}
                                    fp=plans/(digest(follow)+".json")
                                    if not fp.exists(): save(fp,follow)
                        f.unlink(missing_ok=True)
                    except RetryableTimeout as e:
                        # Não parar os outros workers; manter o plano para retoma.
                        timed_out.append(job)
                        print("LOTE PENDENTE:",job["kind"],str(e),flush=True)
                    except Exception as e:
                        runner.stopped.set()
                        if error is None: error=e
            except KeyboardInterrupt:
                runner.stopped.set()
                for future in futures: future.cancel()
                print("Interrupção: a guardar as chamadas em curso; planos mantidos.",flush=True)
                raise
        if error is not None: raise error
        return timed_out
    try:
        # Planos não concluídos de uma execução anterior têm prioridade.
        pending_plans=[read(f) for f in sorted(plans.glob("*.json"))]
        deferred=[]
        for offset in range(0,len(pending_plans),a.workers):
            deferred.extend(execute_wave(pending_plans[offset:offset+a.workers]))
        while True:
            deferred_ids={digest(job) for job in deferred}
            followups=[read(f) for f in sorted(plans.glob("*.json")) if f.stem not in deferred_ids]
            if followups:
                deferred.extend(execute_wave(followups[:a.workers]))
                continue
            accepted,seen,_=collect()
            pending=[]; local=set()
            # Não recriar lotes que esgotaram as tentativas nesta execução.
            blocked_questions={key(q) for job in deferred if job["kind"]=="audit" for q in job["questions"]}
            blocked_classes={(job["split"],job["class"]) for job in deferred if job["kind"]=="gen"}
            for r in candidates:
                q=r["question"]; k=key(q)
                if q not in votes and k not in seen and k not in local and k not in blocked_questions:
                    pending.append(q); local.add(k)
                if len(pending)>=a.audit_size*a.workers: break
            if pending:
                jobs=[{"kind":"audit","questions":pending[i:i+a.audit_size]} for i in range(0,len(pending),a.audit_size)]
            else:
                missing=[(s,c) for s in TARGET for c in "AJKIFBCDEGH" if any(len(accepted[s,c,i])<quota(s,c) for i in range(len(SUB[c])))]
                if not missing:
                    if deferred: raise Stop("Restam lotes com timeout; retoma para tentar novamente.")
                    break
                missing=[sc for sc in missing if sc not in blocked_classes]
                if not missing: raise Stop("Restam classes com lotes pendentes; retoma para tentar novamente.")
                # Uma geração por classe em cada vaga; não pedir o mesmo
                # défice a vários workers. Manter a ordem das partições.
                phase=missing[0][0]
                jobs=[]
                for s,c in [sc for sc in missing if sc[0]==phase][:a.workers]:
                    deficits={i:quota(s,c)-len(accepted[s,c,i]) for i in range(len(SUB[c]))}
                    requests=Counter()
                    for _ in range(a.batch_size):
                        eligible=[i for i in deficits if requests[str(i)]<min(a.batch_size,max(0,(deficits[i]*4+2)//3))]
                        if not eligible: break
                        i=max(eligible,key=lambda j:(deficits[j]-requests[str(j)],-j))
                        requests[str(i)]+=1
                    requests=dict(requests)
                    prior=[r["question"] for r in candidates if r["label"]==c and r["split"]==s]
                    seq=seqs[s,c]
                    rng=random.Random(31000+seq)
                    avoid=rng.sample(prior,min(20,len(prior))) if prior else []
                    print(s,c,"défices",deficits,"pedido",requests,flush=True)
                    jobs.append({"kind":"gen","split":s,"class":c,"seq":seq,"requests":requests,"avoid":avoid})
            if a.max_new_calls:
                remaining=a.max_new_calls-runner.calls
                if remaining<=0: raise Stop("Limite local de chamadas atingido.")
                jobs=jobs[:remaining]
            print("Vaga:",len(jobs),"workers ativos; tipo:",jobs[0]["kind"],flush=True)
            deferred.extend(execute_wave(jobs))
            accepted,_,_=collect()
            print("Progresso aceite:",sum(map(len,accepted.values())),"/",sum(TARGET.values())*len(CLASSES),flush=True)
    except (Stop,ValueError,KeyError,TypeError,OSError,KeyboardInterrupt) as e:
        print("Pausa:",e or "Interrupção pelo utilizador",flush=True); report(); return 1
    accepted=report()
    out=root/"dataset_stage3"; out.mkdir(parents=True,exist_ok=True)
    for s in TARGET:
        rows=[r for c in CLASSES for i in range(len(SUB[c])) for r in accepted[s,c,i]]
        assert len(rows)==TARGET[s]*len(CLASSES)
        random.Random(42).shuffle(rows)
        f=out/(s+".jsonl"); tmp=f.with_suffix(".tmp")
        tmp.write_text("".join(compact(r)+"\n" for r in rows),encoding="utf-8"); tmp.replace(f)
    load_data(out,TARGET)
    save(out/"manifest.json",{"targets":TARGET,"taxonomy":SUB,"note":"Auditoria cega por modelo; não é revisão humana. Quotas de subtipo exatas; sem garantia de independência semântica."})
    print("PRONTO:",out,flush=True)
    return 0
if __name__=="__main__":
    raise SystemExit(main())
