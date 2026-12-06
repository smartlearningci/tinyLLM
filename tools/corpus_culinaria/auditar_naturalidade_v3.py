#!/usr/bin/env python3
"""Auditoria de naturalidade PT-PT do V2: propostas, sem alterar os dados originais."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
import unicodedata

SPLITS=("train","validation","test")
TASKS={"classify","extract_B","extract_C","answer_A","answer_B","answer_C"}
RULES="""Avalia como um falante nativo de Portugal que está a cozinhar, frequentemente a falar em voz alta.
Classes: A ingredientes/quantidade/presença; B ajustar doses ou fazer dobro/metade; C verificar se a quantidade disponível chega ou quanto falta; D substituição; E passo da receita; F técnica; G tempo; H temperatura; I fora do domínio; J pedido claro não suportado; K ambíguo.
MANTER: perguntas espontâneas e plausíveis, mesmo longas, difíceis, informais ou com lapsos naturais. I pode ser uma pergunta natural não culinária. K deve continuar ambígua.
REFORMULAR: frase burocrática, matemática, traduzida literalmente, PT-BR ou pouco plausível, quando for possível manter exatamente a intenção, entidades, unidades, valores, negação, condições e informação disponível. Não acrescentar uma pergunta explícita a uma afirmação ambígua se isso alterar a classe.
EXCLUIR: pedido artificial sem reformulação credível, classe errada, dados contraditórios ou pedido B fora do contrato do MVP (apenas N pessoas, dobro ou metade; não ajuste por ingrediente, percentagem ou fator arbitrário). Pedidos destes tipos classificados J podem ser mantidos apenas se naturais e realmente não suportados. Não transformar B em C.
REVER: não é possível determinar a intenção, compatibilidade ou fidelidade da reformulação com segurança.
Exemplos: 'Ajusta usando o fator 9' -> excluir em B; 'Ajuste proporcional de 150%' -> excluir em B; 'Usando 225 g de bacalhau como limite' -> excluir em B; 'Somos seis, quanto preciso?' -> manter B; 'Só tenho dois ovos. Chega?' -> manter C; 'Confirma a quantidade em falta, sabendo que tenho 15 morangos' -> reformular 'Tenho 15 morangos. Quantos me faltam?'.
REGRAS PRIORITÁRIAS APÓS REVISÃO DO PILOTO:
- Assume receita ativa, mas não assumes um ingrediente anteriormente mencionado nem outros dados conversacionais inexistentes. C exige ingrediente identificável e quantidade disponível; se faltar um deles, rever a etiqueta ou excluir o exemplo, não inventar o referente.
- B aceita QUALQUER número inteiro positivo de pessoas, incluindo 19 ou 25. N pessoas significa isso mesmo, não um limite máximo. Não excluir por quantidade invulgar apenas. Excluir B por fator arbitrário, percentagem ou ajuste proporcional a um ingrediente, mesmo que a frase possa ficar natural. Dobro e metade são suportados.
- D é substituição de ingredientes, não equipamentos. J inclui escolha de recipientes, substituição de equipamentos, custos, nutrição e novos pratos, se o pedido for claro. F é uma técnica culinária, incluindo pedidos curtos como 'Desfiar bacalhau'. Não confundir naturalidade com suporte atual: D a H são intenções previstas, não tools implementadas nesta fase.
- Preferir a linguagem oral quotidiana. 'Fico aquém da quantidade necessária', 'Disponho de', 'Que procedimento aparece no passo', 'Que medida ... devo usar no preparado', 'nesta operação' e construções burocráticas semelhantes devem ser reformuladas quando preservável. Ex.: 'Tenho 350 ml de vinho branco. Chega?', 'O que faço no passo 18?'. Não eliminar termos culinários legítimos nem pedidos curtos estilo pesquisa.
- Zero unidades deve poder ser expresso como 'Não tenho nenhum limão. Quanto me falta?', se preservar a intenção original. Nunca produzir 'Só tenho 0 limões' como melhoria.
- Não reformular apenas por ausência de acento, pontuação, tratamento formal legítimo ou variação natural. 'Quantos minutos deixo as ameijoas a abrir?' pode ser mantida.
- Não aceitar manter quando a própria justificação contradiz a etiqueta. Se houver conflito entre tarefas ou intenção mista sem regra clara, rever.
- Verificar também a extração esperada, mas não modificar a pergunta para esconder um alvo errado. Se o alvo não corresponde ao contrato ou à pergunta, rever.
Não corrigir respostas nem inventar dados. Não converter a dificuldade legítima em motivo de exclusão. Não alterar frases só por estilo pessoal. A reformulação deve ser coloquial PT-PT, não uma frase de manual."""
def key(q):
    return " ".join(unicodedata.normalize("NFKC",q).casefold().split())
def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()
def dump(p,obj):
    tmp=p.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj,ensure_ascii=False,indent=2),encoding="utf-8")
    tmp.replace(p)
def load(root):
    manifest=json.loads((root/"manifest.json").read_text())
    groups={}; questions={}; records={}; prompt_seen=set(); hashes={}
    for s in SPLITS:
        p=root/(s+".jsonl"); hashes[s]=sha(p)
        if hashes[s]!=manifest["splits"][s]["sha256"]: raise ValueError("Hash divergente: "+s)
        rows=[json.loads(line) for line in p.read_text().splitlines() if line.strip()]
        if Counter(r["task"] for r in rows)!=manifest["splits"][s]["tasks"]: raise ValueError("Contagens divergentes")
        for r in rows:
            if r["task"] not in TASKS: raise ValueError("Tarefa desconhecida")
            q=r["question"]; k=key(q)
            if questions.setdefault(k,s)!=s or groups.setdefault(r["group"],s)!=s or key(r["prompt"]) in prompt_seen: raise ValueError("Duplicação/fuga nos dados")
            prompt_seen.add(key(r["prompt"]))
            rid=hashlib.sha256((s+"\0"+q).encode()).hexdigest()
            rec=records.setdefault(rid,{"id":rid,"split":s,"question":q,"tasks":[]})
            label=r["completion"] if r["task"]=="classify" else r["task"][-1]
            rec["tasks"].append({"task":r["task"],"label":label,"expected":r["completion"] if r["task"].startswith("extract_") else None})
    return list(records.values()),hashes

def validate(decisions,batch):
    expected={r["id"]:r for r in batch}
    if not isinstance(decisions,list) or len(decisions)!=len(expected): raise ValueError("Número de decisões incorreto")
    seen=set()
    for d in decisions:
        i=d["id"]
        if i not in expected or i in seen: raise ValueError("ID inválido/repetido")
        seen.add(i)
        if d["decision"] not in ("manter","reformular","excluir","rever") or not d["reason"].strip(): raise ValueError("Decisão inválida")
        q=d["question"]
        if d["decision"]=="reformular":
            if not q.strip() or "\n" in q or len(q)>500 or key(q)==key(expected[i]["question"]): raise ValueError("Reformulação inválida")
        elif q!=expected[i]["question"]: raise ValueError("Original alterado")
    return decisions

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--data",required=True)
    p.add_argument("--out",default="dados/culinaria/auditoria_naturalidade_v3_r2")
    p.add_argument("--model",default="gpt-6-luna")
    p.add_argument("--limit",type=int,default=5,help="Novos lotes nesta execução; 0 = todos")
    p.add_argument("--batch",type=int,default=20)
    p.add_argument("--split",choices=SPLITS,default="train")
    a=p.parse_args()
    if a.batch<1 or a.limit<0: p.error("Parâmetros inválidos")
    root=Path(a.out); root.mkdir(parents=True,exist_ok=True)
    records,hashes=load(Path(a.data))
    spec={"hashes":hashes,"model":a.model,"batch":a.batch,"rules_sha":hashlib.sha256(RULES.encode()).hexdigest()}
    conf=root/"config.json"
    if conf.exists() and json.loads(conf.read_text())!=spec: raise ValueError("Configuração alterada; usa nova pasta")
    dump(conf,spec)
    # Alternar classes para que o piloto cubra vários tipos de pedidos.
    buckets={}
    for r in records:
        if r["split"]!=a.split: continue
        label=r["tasks"][0]["label"]
        if len({t["label"] for t in r["tasks"]})>1: label="conflict"
        buckets.setdefault(label,[]).append(r)
    for b in buckets.values(): b.sort(key=lambda r:r["id"])
    queue=[b[i] for i in range(max(map(len,buckets.values()))) for _,b in sorted(buckets.items()) if i<len(b)]
    batches=[queue[i:i+a.batch] for i in range(0,len(queue),a.batch)]
    schema={"type":"object","properties":{"decisions":{"type":"array","items":{"type":"object","properties":{"id":{"type":"string"},"decision":{"type":"string","enum":["manter","reformular","excluir","rever"]},"question":{"type":"string"},"reason":{"type":"string"}},"required":["id","decision","question","reason"],"additionalProperties":False}}},"required":["decisions"],"additionalProperties":False}
    new=0
    for i,b in enumerate(batches):
        f=root/f"{a.split}_{i:05d}.json"
        if f.exists():
            validate(json.loads(f.read_text()),b); continue
        if a.limit and new>=a.limit: break
        # IDs curtos só no pedido ao Codex; persistência mantém os hashes originais.
        short={str(j+1):row for j,row in enumerate(b)}
        payload=[{**row,"id":j} for j,row in short.items()]
        schema["properties"]["decisions"]["items"]["properties"]["id"]["enum"]=list(short)
        schema["properties"]["decisions"]["minItems"]=len(b)
        schema["properties"]["decisions"]["maxItems"]=len(b)
        instruction=RULES+"\nDevolve exatamente uma decisão por ID curto, sem repetir ou omitir nenhum. Para manter/excluir/rever, devolve question como string vazia; só escreve a nova pergunta se reformular.\n"+json.dumps(payload,ensure_ascii=False)
        decisions=None
        for attempt in range(1,4):
            with tempfile.TemporaryDirectory() as d:
                sp=Path(d)/"schema.json"; op=Path(d)/"result.json"
                sp.write_text(json.dumps(schema))
                cmd=["codex","--ask-for-approval","never","-c","model_reasoning_effort=low","exec","--sandbox","read-only","--skip-git-repo-check","--output-schema",str(sp),"--json","-o",str(op),"--model",a.model,"-"]
                try:
                    res=subprocess.run(cmd,input=instruction,text=True,capture_output=True,timeout=300)
                except subprocess.TimeoutExpired:
                    print("Timeout; progresso preservado",flush=True)
                    break
                if res.returncode or not op.exists():
                    print("Interrompido; progresso preservado",res.stderr[-1500:],flush=True)
                    break
                try:
                    result=json.loads(op.read_text())["decisions"]
                    validate_ids=[d["id"] for d in result]
                    if len(validate_ids)!=len(short) or set(validate_ids)!=set(short):
                        raise ValueError("IDs omitidos, inválidos ou repetidos")
                    converted=[]
                    for d in result:
                        row=short[d["id"]]
                        if d["decision"]!="reformular" and d["question"] not in ("",row["question"]):
                            raise ValueError("Pergunta alterada sem decisão reformular")
                        converted.append({**d,"id":row["id"],"question":d["question"] if d["decision"]=="reformular" else row["question"]})
                    decisions=validate(converted,b)
                    break
                except (ValueError,TypeError,KeyError,AttributeError) as err:
                    log=root/f"invalid_{a.split}_{i:05d}_{attempt}.txt"
                    log.write_text(op.read_text(encoding="utf-8"),encoding="utf-8")
                    print(f"Lote {i+1}: tentativa {attempt}/3 inválida: {err}",flush=True)
        if decisions is None:
            print("Lote pendente. Volta a executar para retomar.",flush=True)
            break
        dump(f,decisions); new+=1
        print(a.split,i+1,"/",len(batches),dict(Counter(d["decision"] for d in decisions)),flush=True)
    out=[]
    for i,b in enumerate(batches):
        f=root/f"{a.split}_{i:05d}.json"
        if not f.exists(): continue
        byid={r["id"]:r for r in b}
        for d in validate(json.loads(f.read_text()),b):
            out.append({**byid[d["id"]],"proposed_question":d["question"],"decision":d["decision"],"reason":d["reason"]})
    dump(root/f"propostas_{a.split}.json",out)
    print(json.dumps({"split":a.split,"total":len(queue),"reviewed":len(out),"decisions":dict(Counter(r["decision"] for r in out))},ensure_ascii=False,indent=2))
    print("Nenhuma alteração aplicada ao dataset. Propostas requerem validação antes de reconstruir prompts e respostas.")

if __name__=="__main__":
    main()
