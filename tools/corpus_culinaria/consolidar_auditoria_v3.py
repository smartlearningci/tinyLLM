#!/usr/bin/env python3
"""Consolidar auditorias e decisões explícitas. Produz um plano, nunca reescreve V2."""
import argparse, json, re
from pathlib import Path
from collections import Counter
from copy import deepcopy
from auditar_naturalidade_v3 import load, dump, key, validate
from rever_auditoria_v3 import checks

def index(rows):
    out={}
    for r in rows:
        if r["id"] in out: raise ValueError("ID repetido")
        out[r["id"]]=r
    return out

def read(path):
    return json.loads(path.read_text(encoding="utf-8"))

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--data",required=True)
    p.add_argument("--audit",required=True)
    p.add_argument("--manual",required=True)
    p.add_argument("--split",choices=["train","validation","test"],default="train")
    a=p.parse_args()
    src=Path(a.audit); records,hashes=load(Path(a.data))
    if read(src/"config.json")["hashes"]!=hashes: raise ValueError("Dataset diferente")
    originals={r["id"]:r for r in records if r["split"]==a.split}
    proposals=index(read(src/f"propostas_{a.split}.json"))
    second=index(read(src/f"segunda_revisao_{a.split}.json"))
    manual_doc=read(Path(a.manual))
    if manual_doc["dataset_hashes"]!=hashes or manual_doc["scope"]!=a.split: raise ValueError("Decisões manuais de outro dataset/split")
    manual=index(manual_doc["decisions"])
    if not set(manual)<=set(proposals) or not set(second)<=set(proposals) or not set(proposals)<=set(originals): raise ValueError("IDs inesperados")
    for i,r in proposals.items():
        if any(r[k]!=originals[i][k] for k in ("question","split","tasks")): raise ValueError("Original divergente")
        validate([{"id":i,"decision":r["decision"],"question":r["proposed_question"],"reason":r["reason"]}],[originals[i]])
    for i,r in second.items():
        if any(r[k]!=proposals[i][k] for k in ("question","split","tasks","decision","proposed_question","reason")): raise ValueError("Segunda revisão desatualizada")
    questions={}
    for r in records: questions.setdefault(key(r["question"]),set()).add(r["id"])
    plan=[]
    for i,r in originals.items():
        q=r["question"]; decision=None; reason=""; new_label=None; target_changes={}; state="sem_auditoria"
        if i in manual:
            m=manual[i]
            if m["question"]!=q: raise ValueError("Decisão manual não corresponde ao original")
            decision=m["decision"]; q=m["proposed_question"]; reason=m["reason"]
            new_label=m.get("new_label"); target_changes=m.get("target_changes",{})
            state="adjudicado"
        elif i in second:
            s=second[i]
            decision=s["recommended_decision"]; q=s["second_question"] if decision=="reformular" else q; reason=s["second_reason"]
            state="proposto" if s["agreement"] else "divergencia_pendente"
        elif i in proposals:
            s=proposals[i]; decision=s["decision"]; q=s["proposed_question"]; reason=s["reason"]
            state="retencao_provisoria" if decision=="manter" and not checks(r) else "segunda_pendente"
        # Política E: a interface atual não expõe passos numerados.
        # Não inventar uma ação/ingrediente para salvar um exemplo sem receita.
        # Só intervém em exemplos de classificação E já auditados; V2 intacto.
        numbered_step=r"\b(?:passo|etapa|fase|instrução)\s*(?:número\s*|n[.º°]*\s*)?\d+\b"
        if decision is not None and all(t["task"]=="classify" and t["label"]=="E" for t in r["tasks"]) and re.search(numbered_step,r["question"],re.I):
            decision="excluir"
            q=r["question"]
            new_label=None
            target_changes={}
            reason="Política E: passos numerados não fazem parte da interface atual; recuperar exemplos apenas com contexto de receita real, sem inventar ações."
            state="exclusao_politica_E"
        candidate=deepcopy(r)
        if decision=="reclassificar":
            if new_label not in tuple("ABCDEFGHIJK") or not all(t["task"]=="classify" for t in r["tasks"]) or q!=r["question"]: raise ValueError("Reclassificação exige apenas tarefas classify e pergunta intacta")
            for t in candidate["tasks"]: t["label"]=new_label
        elif decision=="corrigir_alvo":
            if q!=r["question"] or not target_changes: raise ValueError("Correção de alvo inválida")
            for task,change in target_changes.items():
                matches=[t for t in candidate["tasks"] if t["task"]==task and t["expected"]==change["from"]]
                if not task.startswith("extract_") or len(matches)!=1: raise ValueError("Alvo original não identificado")
                matches[0]["expected"]=change["to"]
            # Respostas associadas podem necessitar de regeneração.
            if any(t["task"].startswith("answer_") for t in r["tasks"]): state="resposta_pendente"
        elif decision is not None:
            validate([{"id":i,"decision":decision,"question":q,"reason":reason}],[r])
        if decision=="rever": state="revisao_pendente"
        flags=checks(candidate)
        if flags and decision not in (None,"excluir"): state="contrato_pendente"
        if decision=="reformular" and questions.get(key(q),set())-{i}: state="colisao_pendente"
        plan.append({"id":i,"question":r["question"],"tasks":r["tasks"],"decision":decision,"proposed_question":q,"new_label":new_label,"target_changes":target_changes,"reason":reason,"flags_python":flags,"state":state})
    # Reformulações entre si também não podem convergir para a mesma pergunta.
    destinations={}
    for r in plan:
        if r["decision"]=="reformular": destinations.setdefault(key(r["proposed_question"]),[]).append(r)
    for rs in destinations.values():
        if len(rs)>1:
            for r in rs: r["state"]="colisao_pendente"
    summary={"split":a.split,"total":len(plan),"audited":len(proposals),"second_reviewed":len(second),"manual":len(manual),"states":dict(Counter(r["state"] for r in plan)),"decisions_audited":dict(Counter(r["decision"] for r in plan if r["decision"] is not None)),"status":"PLAN_ONLY","answers_validated":False}
    # Só guardar entradas auditadas no relatório p/ evitar publicar perguntas não auditadas.
    dump(src/f"plano_{a.split}.json",[r for r in plan if r["decision"] is not None])
    dump(src/f"resumo_plano_{a.split}.json",summary)
    print(json.dumps(summary,ensure_ascii=False,indent=2))
    print("Plano de revisão; nenhum exemplo alterado. As respostas e prompts ainda precisam de validação.")

if __name__=="__main__": main()
