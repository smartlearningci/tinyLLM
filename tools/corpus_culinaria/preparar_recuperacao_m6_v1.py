"""Preparação local de candidatos M6; não gera dados nem autoriza treino.
Preserva partições, exclui sobreposições exatas e coloca A/L em revisão.
Não publicar os ficheiros gerados sem confirmar direitos de utilização.
"""
import argparse,csv,hashlib,json,unicodedata
from collections import Counter,defaultdict
from pathlib import Path
from diagnosticar_classificador_m5b import QUESTIONS,PROBES,EXPECTED_DATA
from avaliar_mvp_abc_massivo import sha

SPLITS=("train","validation","test")
CLASSES="ABCDEFGHIJKL"
TARGET={"train":500,"validation":50,"test":100}
A_LIST="lista completa de ingredientes"
A_SINGLE="quantidade de ingrediente específico"

def key(q):
    return " ".join(unicodedata.normalize("NFKC",q).casefold().split())

def read(p):
    return [json.loads(l) for l in p.read_text(encoding="utf-8").splitlines() if l.strip()]

def write(p,rows):
    with p.open("x",encoding="utf-8") as f:
        for r in rows:f.write(json.dumps(r,ensure_ascii=False)+"\n")

def candidate_id(source,split,q):
    return hashlib.sha256((source+"\0"+split+"\0"+key(q)).encode()).hexdigest()[:24]

def main():
    a=argparse.ArgumentParser(description=__doc__)
    a.add_argument("--root",type=Path,default=Path("dados/culinaria"))
    a.add_argument("--benchmark",type=Path,default=Path("relatorios_locais/mvp_abc_massivo_v3/config.json"))
    a.add_argument("--out",type=Path,default=Path("relatorios_locais/recuperacao_m6_v1"))
    args=a.parse_args()
    base=args.root/"classificador_c0"
    stage=base/"dataset_stage3"
    m5b=args.root/"treino_abc_piloto_v1"
    files={}
    def load(p):
        files[str(p)]=sha(p)
        return read(p)
    old={s:load(stage/(s+".jsonl")) for s in SPLITS}
    replay={}
    for s,h in EXPECTED_DATA.items():
        p=m5b/(s+".jsonl")
        if sha(p)!=h:raise SystemExit("SHA M5B diferente: "+str(p))
        replay[s]=load(p)
    seen={};groups={}
    for s,rows in old.items():
        if Counter(r["label"] for r in rows)!=dict.fromkeys(CLASSES[:-1],TARGET[s]):
            raise SystemExit("Contagens Stage3 diferentes: "+s)
        for r in rows:
            k=key(r["question"])
            if k in seen:raise SystemExit("Duplicado Stage3")
            seen[k]=s
            g=r.get("group")
            if g and groups.setdefault(g,s)!=s:raise SystemExit("Grupo Stage3 em várias partições: "+str(g))
    used={key(r["question"]) for rr in replay.values() for r in rr}
    diagnostic={key(q) for rr in QUESTIONS.values() for q in rr}|{key(q) for q in PROBES}
    bench=json.loads(args.benchmark.read_text(encoding="utf-8"))
    files[str(args.benchmark)]=sha(args.benchmark)
    regression={key(r["q"]) for r in bench["cases"]}
    # Earlier validation/test sets are reserved; never promote them to train.
    prior_eval=set()
    for name in ("dataset_piloto","dataset_stage2","dataset_multitarefa_v1","dataset_extracao_v1","dataset_respostas_v1"):
        for s in ("validation","test"):
            p=base/name/(s+".jsonl")
            if p.exists():prior_eval.update(key(r["question"]) for r in load(p))
    reserved=diagnostic|regression
    candidates=defaultdict(list);excluded=[];review=[];replay_tools=defaultdict(list)
    for s,rows in old.items():
        for r in rows:
            q=r["question"];k=key(q);label=r["label"]
            cid=candidate_id("stage3",s,q)
            why=None
            if k in used:why="overlap_M5B"
            elif k in reserved:why="overlap_diagnostic_or_regression"
            elif s=="train" and k in prior_eval:why="prior_evaluation"
            if why:
                excluded.append(dict(id=cid,source="stage3",split=s,reason=why,original=r));continue
            if label=="A":
                subtype=r.get("subtype_name")
                if subtype==A_LIST:label="A"
                elif subtype==A_SINGLE:label="L"
                else:
                    excluded.append(dict(id=cid,source="stage3",split=s,reason="A_subtype_outside_current_contract",original=r));continue
            row=dict(id=cid,source="stage3",split=s,question=q,original_label=r["label"],suggested_label=label,
                     group=r.get("group"),subtype=r.get("subtype_name"),status="candidate_requires_review")
            candidates[s].append(row)
            if r["label"]=="A":review.append(row)
    for s,rows in replay.items():
        by_question=defaultdict(list)
        for r in rows:by_question[key(r["question"])].append(r)
        for k,rr in by_question.items():
            cls=[r for r in rr if r["task"]=="classify"]
            if len(cls)!=1:raise SystemExit("Grupo M5B sem classificação única")
            r=cls[0];q=r["question"];label=r["completion"]
            if k in reserved or (s=="train" and k in prior_eval):
                excluded.append(dict(id=candidate_id("M5B",s,q),source="M5B",split=s,reason="reserved_evaluation_overlap",original=r))
                continue
            if label=="A":
                review.append(dict(id=candidate_id("M5B",s,q),source="M5B",split=s,question=q,original_label="A",
                    suggested_label="",group=r.get("group"),subtype="",status="review_A_L_or_reserve"))
            # A answers must be checked together with the classification; never silently
            # retain a full-list answer if the question is relabelled L.
            for t in rr:
                if t["task"]!="classify":
                    replay_tools[s].append(dict(source="M5B",split=s,status="review_A_group" if label=="A" else "candidate_requires_review",
                       review_id=candidate_id("M5B",s,q),original=t))
    args.out.mkdir(parents=True,exist_ok=False)
    report=dict(status="CANDIDATES_ONLY_NOT_AUTHORIZED_FOR_TRAINING",source_sha256=files,stage3={},review={},replay_tools={},
       exclusions=dict(Counter(r["reason"] for r in excluded)),
       limitations=["Exclusão por igualdade textual normalizada, não por equivalência semântica.",
        "Os dados e grupos anteriores podem conter paráfrases; revisão semântica obrigatória.",
        "Validação M5B é conjunto de desenvolvimento/replay, não teste independente.",
        "A/L e respostas A requerem revisão conjunta; nenhuma decisão automática é definitiva.",
        "Verificar direitos de utilização antes de treino ou publicação."])
    for s in SPLITS:
        rr=candidates[s];write(args.out/(s+"_candidatos.jsonl"),rr)
        counts=Counter(r["suggested_label"] for r in rr)
        report["stage3"][s]={"counts":{c:counts[c] for c in CLASSES},
           "missing_to_target":{c:max(0,TARGET[s]-counts[c]) for c in CLASSES},"total":len(rr)}
    for s,rr in replay_tools.items():
        write(args.out/(s+"_replay_tools.jsonl"),rr)
        report["replay_tools"][s]=dict(Counter(r["original"]["task"] for r in rr))
    write(args.out/"excluidos_e_reservados.jsonl",excluded)
    fields=["id","source","split","question","original_label","suggested_label","group","subtype","status","decision","notes"]
    with (args.out/"revisao_A_L.csv").open("x",encoding="utf-8-sig",newline="") as f:
        w=csv.DictWriter(f,fieldnames=fields);w.writeheader()
        for r in review:w.writerow(r)
    for source in ("stage3","M5B"):
        report["review"][source]={s:sum(r["source"]==source and r["split"]==s for r in review) for s in SPLITS}
    (args.out/"resumo.json").write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(report,ensure_ascii=False,indent=2))
    print("[OK] Candidatos locais preparados; não iniciar treino sem revisão.",flush=True)

if __name__=="__main__":main()
