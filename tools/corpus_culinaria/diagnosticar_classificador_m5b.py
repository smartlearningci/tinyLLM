"""Diagnóstico local A-K do M5B. Sem treino, sem SQLite, sem alterar MVP.
Perguntas originais de diagnóstico; não reutilizar este conjunto para treino.
"""
import argparse,json,time,math
from pathlib import Path
from collections import Counter
from statistics import median
from classificador_c0 import CLASSES,key,label_ids,prompt
from avaliar_mvp_abc_massivo import sha,M5B

QUESTIONS={
"A":[
"Antes de ir às compras, podes dizer tudo o que esta receita leva?",
"Quero ver a lista de produtos necessários para cozinhar isto.",
"Que ingredientes devo pôr na bancada?",
"Mostra todos os ingredientes que entram neste prato.",
"De que alimentos vou precisar para esta preparação?",
"Consegues indicar os ingredientes todos de uma vez?",
"Que produtos preciso de reunir antes de começar?",
"Abre a lista de ingredientes desta receita.",
"Quero saber tudo o que tenho de usar neste prato.",
"Faz-me uma lista do que leva a receita."],
"B":[
"Ajusta as doses para cinco pessoas, por favor.",
"Preciso de servir sete comensais, adapta as quantidades.",
"Somos três ao almoço, recalcula a receita.",
"Multiplica por dois as quantidades desta receita.",
"Quero preparar apenas meia receita.",
"Redimensiona os ingredientes para onze doses.",
"Passa esta receita para oito pessoas.",
"Divide todas as quantidades por dois.",
"Faz as contas para uma pessoa só.",
"Adapta as quantidades para dez convidados."],
"C":[
"Só me restam 180 g de farinha, será que chegam?",
"Tenho 75 ml de azeite disponíveis, falta algum?",
"Com três ovos consigo preparar isto ou preciso de mais?",
"Tenho 250 g de arroz na despensa, dá para a receita?",
"Restam 120 g de manteiga, quanto ainda me falta?",
"Chegam os 400 ml de leite que tenho no frigorífico?",
"Tenho apenas duas cenouras, são suficientes?",
"Tenho 0,4 kg de batata, preciso de comprar mais?",
"Tenho 90 g de chocolate, chega para fazer esta receita?",
"Ainda tenho 150 g de açúcar, falta alguma quantidade?"],
"D":[
"Posso substituir as natas por iogurte natural?",
"Que alternativa tenho ao óleo de girassol nesta receita?",
"Em vez de ovos, que ingrediente poderia utilizar?",
"Não quero usar alho, o que posso pôr no seu lugar?",
"Há algum substituto para o leite de vaca?",
"Posso trocar a farinha de trigo por farinha de arroz?",
"Que ingrediente posso usar em alternativa ao vinagre?",
"Se não tiver manjericão, por que erva o posso substituir?",
"Será possível usar margarina em lugar de manteiga?",
"O que pode substituir o pão ralado neste prato?"],
"E":[
"Qual é a primeira etapa da preparação?",
"Mostra a instrução número três da receita.",
"Repete a etapa de preparação anterior.",
"Quero avançar para o passo seguinte da receita.",
"Em que etapa devo adicionar o queijo?",
"Volta ao primeiro passo da preparação.",
"Mostra a última instrução deste prato.",
"Quero consultar o segundo passo da receita.",
"Que etapa vem depois da atual?",
"Em que momento da receita se juntam as cenouras?"],
"F":[
"Como se faz um banho-maria?",
"Explica a técnica de escalfar um ovo.",
"Como se corta uma cebola em juliana?",
"Ensina-me a envolver claras sem perder o ar.",
"Como se faz para emulsionar um molho?",
"O que significa saltear legumes?",
"Como posso demolhar grão-de-bico?",
"Explica como se faz uma redução de molho.",
"Como se amassa uma massa de pão à mão?",
"Ensina-me a temperar chocolate."],
"G":[
"Quantos minutos dura a preparação deste prato?",
"Qual é o tempo total desta receita?",
"Quanto tempo deve a massa cozer?",
"Quanto tempo precisa o prato de ficar no forno?",
"Quantas horas tem de repousar a massa?",
"Qual é a duração prevista da cozedura?",
"Durante quanto tempo deixo o molho ao lume?",
"Quanto tempo demora a etapa de marinada?",
"Qual é o tempo indicado para arrefecer?",
"Em quantos minutos fica esta receita pronta?"],
"H":[
"A quantos graus devo regular o forno?",
"Qual é a temperatura de cozedura indicada?",
"A que temperatura deve estar o óleo para fritar?",
"Quantos graus são necessários para pré-aquecer o forno?",
"Que temperatura devo manter durante a preparação?",
"Qual é a temperatura indicada para assar o pão?",
"A que temperatura se deve aquecer o leite?",
"A quantos graus fica a marinada no forno?",
"Que temperatura está indicada na etapa de gratinar?",
"Qual é a temperatura de confeção deste prato?"],
"I":[
"Quem escreveu Os Lusíadas?",
"Como configuro uma impressora em Linux?",
"Qual é o maior planeta do sistema solar?",
"Explica o teorema de Pitágoras.",
"Como se muda um pneu de bicicleta?",
"Qual é a capital da Noruega?",
"Como faço uma cópia de segurança do computador?",
"Explica as regras do xadrez.",
"Quantos lados tem um hexágono?",
"Como se conjuga o verbo ir no pretérito?"],
"J":[
"Encomenda os produtos desta receita num supermercado.",
"Efetua o pagamento dos ingredientes por mim.",
"Envia esta receita por SMS ao meu irmão.",
"Reserva uma mesa num restaurante para o jantar.",
"Imprime a receita na minha impressora.",
"Envia um estafeta para trazer os ingredientes.",
"Publica uma fotografia do prato na minha rede social.",
"Regista a compra dos ingredientes na minha conta.",
"Compra uma batedeira elétrica para mim.",
"Envia uma encomenda desta refeição para minha casa."],
"K":[
"E aquilo?",
"Faz isso.",
"É esse?",
"Não era bem assim.",
"Então?",
"O outro, por favor.",
"Qual deles?",
"Sim, mas não percebi.",
"Era diferente.",
"Pode ser daquela maneira?"],
}
# Consulta individual não tem classe própria no contrato A-K atual.
PROBES=["Quanto fermento leva esta receita?","Quantas gemas são necessárias neste prato?",
        "Que quantidade de água devo usar?","Diz-me só a quantidade de farinha.",
        "Quantos gramas de manteiga leva?"]
EXPECTED_DATA={"train":"608598345f901f71cf73eaddf3b43f5f075abb267a1f4dd30c3414005370b7c5",
               "validation":"52feb70cd85e176602b1f711c0b5b8c040ce5d54e3bf79edc7f3dba92a77840d"}

def audit_data(root):
    report={};known=set()
    for split,h in EXPECTED_DATA.items():
        p=root/(split+".jsonl")
        if not p.is_file():
            report[split]={"status":"missing"};continue
        digest=sha(p)
        if digest!=h:
            report[split]={"status":"hash_mismatch","sha":digest};continue
        rows=[json.loads(line) for line in p.read_text(encoding="utf-8").splitlines() if line.strip()]
        cls=Counter(r["completion"] for r in rows if r["task"]=="classify")
        report[split]={"status":"verified","sha":digest,"rows":len(rows),"classes":{c:cls[c] for c in CLASSES},"tasks":dict(Counter(r["task"] for r in rows))}
        known.update(key(r["question"]) for r in rows)
    return report,known

def cases(known):
    rows=[dict(q=q,expected=c,group="diagnostic",exact_overlap=key(q) in known) for c,qs in QUESTIONS.items() for q in qs]
    rows.extend(dict(q=q,expected=None,group="ingredient_quantity_probe",exact_overlap=key(q) in known) for q in PROBES)
    assert len({key(r["q"]) for r in rows})==len(rows)==115
    return rows

def evaluate(path,plan):
    import torch
    from transformers import AutoTokenizer,AutoModelForCausalLM
    tok=AutoTokenizer.from_pretrained(path,local_files_only=True)
    model=AutoModelForCausalLM.from_pretrained(path,local_files_only=True).to("cpu").eval()
    assert len(tok)==8000 and sum(p.numel() for p in model.parameters())==51294720
    labels=label_ids(tok);results=[]
    for i,r in enumerate(plan,1):
        t=time.perf_counter();pr=prompt(r["q"])
        x=tok(pr,return_tensors="pt",add_special_tokens=False).input_ids
        assert x.shape[1]<512
        with torch.inference_mode():
            z=model(input_ids=x).logits[0,-1].float()
            restricted=z[labels].softmax(-1)
            absolute=z.softmax(-1)[labels]
            probs=dict(zip(CLASSES,restricted.tolist()))
            order=sorted(probs,key=probs.get,reverse=True)
            observed=order[0]
            row=dict(r,observed=observed,prob=probs[observed],probs=probs,
                     top3=order[:3],label_mass=float(absolute.sum()),
                     absolute_top=float(absolute[list(CLASSES).index(observed)]),
                     full_vocab_top_id=int(z.argmax()),seconds=time.perf_counter()-t)
        results.append(row)
        print(f"[{i}/{len(plan)}] {r['expected'] or 'probe'} -> {observed} | {row['prob']:.2%} | {r['q']}",flush=True)
    return results

def summarize(rows):
    rr=[r for r in rows if r["expected"] and not r["exact_overlap"]]
    cm={c:{d:0 for d in CLASSES} for c in CLASSES}
    for r in rr:cm[r["expected"]][r["observed"]]+=1
    per={}
    for c in CLASSES:
        n=sum(cm[c].values());pred=sum(v[c] for v in cm.values());tp=cm[c][c]
        per[c]=dict(name=CLASSES[c],n=n,correct=tp,precision=tp/pred if pred else 0,recall=tp/n if n else None,f1=2*tp/(n+pred) if n+pred else None)
    neg=[r for r in rr if r["expected"] not in "ABC"]
    pos=[r for r in rr if r["expected"] in "ABC"]
    thresholds={}
    for threshold in (0.5,0.8,0.9,0.95,0.99,0.999):
        thresholds[str(threshold)]={"abc_correct_accepted":sum(r["expected"]==r["observed"] and r["prob"]>=threshold for r in pos),
          "abc_n":len(pos),"nonabc_false_accepted":sum(r["observed"] in "ABC" and r["prob"]>=threshold for r in neg),"nonabc_n":len(neg)}
    return dict(n=len(rr),correct=sum(r["expected"]==r["observed"] for r in rr),
      macro_f1=sum(x["f1"] or 0 for x in per.values())/len(per),
      per_class=per,confusion=cm,abc_correct=sum(r["expected"]==r["observed"] for r in pos),abc_n=len(pos),
      nonabc_routed_to_abc=sum(r["observed"] in "ABC" for r in neg),nonabc_n=len(neg),
      median_seconds=median(r["seconds"] for r in rows),threshold_diagnostic=thresholds,
      exact_overlaps=sum(r["exact_overlap"] for r in rows),
      quantity_probes=[r for r in rows if r["expected"] is None])

def main():
    a=argparse.ArgumentParser(description=__doc__)
    a.add_argument("--model",default="modelos/m5b_abc")
    a.add_argument("--data",type=Path,default=Path("dados/culinaria/treino_abc_piloto_v1"))
    a.add_argument("--compare",type=Path,help="Checkpoint anterior opcional (M4 ou M5a, com identificação a confirmar)")
    a.add_argument("--out",type=Path,default=Path("relatorios_locais/diagnostico_classificador_m5b_v1"))
    a.add_argument("--self-test",action="store_true")
    args=a.parse_args()
    assert set(QUESTIONS)==set(CLASSES) and all(len(q)==10 for q in QUESTIONS.values())
    plan=cases(set());print("[OK] 110 perguntas A-K + 5 sondas de consulta individual",flush=True)
    data,known=audit_data(args.data);plan=cases(known)
    print("Auditoria dados:",json.dumps(data,ensure_ascii=False),flush=True)
    if args.self_test:return
    model=Path(args.model)
    if sha(model/"model.safetensors")!=M5B:raise SystemExit("Checkpoint M5B incorreto")
    args.out.mkdir(parents=True,exist_ok=False)
    checkpoints={"M5B":model}
    if args.compare:checkpoints["comparison"]=args.compare
    report=dict(data=data,exact_overlap_check_complete=all(v["status"]=="verified" for v in data.values()),models={},
        limitations=["Perguntas sintéticas redigidas manualmente, ainda sem revisão humana independente.",
        "A ausência de duplicados exatos não prova independência semântica.",
        "Sondas de consulta individual não têm classe de referência A-K e não entram na precisão.",
        "Limiar exploratório no mesmo conjunto; não calibrado nem selecionado para produção."])
    for name,p in checkpoints.items():
        rows=evaluate(p,plan)
        (args.out/(name+"_resultados.jsonl")).write_text("".join(json.dumps(r,ensure_ascii=False)+"\n" for r in rows),encoding="utf-8")
        report["models"][name]=dict(model_sha=sha(p/"model.safetensors"),tokenizer_sha=sha(p/"tokenizer.json"),**summarize(rows))
    (args.out/"resumo.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
    print(json.dumps(report,ensure_ascii=False,indent=2),flush=True)

if __name__=="__main__":main()
