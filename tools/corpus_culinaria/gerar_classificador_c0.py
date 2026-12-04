"""Geração incremental de perguntas C0 com Codex; sem dependências externas."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
from classificador_c0 import CLASSES, TARGETS, key

DEFINITIONS=[
"Consultar quantidade necessária, presença ou lista de ingredientes da receita.",
"Ajustar as quantidades a outro número de pessoas ou fator.",
"Comparar quantidade disponível com a necessária, saber se chega ou quanto falta.",
"Pedir alternativa a um ingrediente.",
"Consultar o passo ou momento de adição de ingrediente na receita.",
"Pedir explicação geral de técnica culinária.",
"Consultar duração ou tempo de preparação ou operação.",
"Consultar temperatura de uma operação.",
"Pergunta claramente fora da culinária.",
"Pedido culinário claro mas não suportado, por exemplo criar uma receita nova.",
"Pergunta ambígua, insuficiente ou com múltiplas intenções incompatíveis."
]
def main():
    p=argparse.ArgumentParser()
    p.add_argument("--dir",default="dados/culinaria/classificador_c0")
    p.add_argument("--model",default="gpt-6-luna")
    p.add_argument("--limit",type=int,default=0,help="Máximo de novos lotes; 0 sem limite")
    a=p.parse_args()
    root=Path(a.dir); batches=root/"batches"; batches.mkdir(parents=True,exist_ok=True)
    spec=dict(zip(CLASSES,DEFINITIONS))
    # Cada lote tem um cenário exclusivo e pertence a uma só partição.
    jobs=[(split,c,i) for split,n in TARGETS.items() for i in range(n//20) for c in CLASSES]
    schema={"type":"object","properties":{"questions":{"type":"array","items":{"type":"string"},"minItems":20,"maxItems":20}},"required":["questions"],"additionalProperties":False}
    def path(job):
        return batches/("%s_%s_%03d.json"%job)
    seen=set()
    def read(job):
        rows=json.loads(path(job).read_text(encoding="utf-8"))
        if len(rows)!=20: raise ValueError("Lote inválido")
        for r in rows:
            if r["label"]!=job[1] or r["group"]!="%s_%s_%03d"%job: raise ValueError("Metadados inválidos")
            q=r["question"]
            if not isinstance(q,str) or not q.strip() or "\n" in q or len(q)>400 or key(q) in seen: raise ValueError("Pergunta inválida ou repetida: "+q)
            seen.add(key(q))
        return rows
    for job in jobs:
        if path(job).exists(): read(job)
    temas=["ovos e pastelaria","legumes e sopas","arroz e massas","peixe e marisco","carne e assados","leguminosas e saladas","molhos e temperos","fruta e sobremesas","pão e massas levedadas","laticínios e gratinados"]
    new=0
    for job in jobs:
        if path(job).exists(): continue
        if a.limit and new>=a.limit: break
        split,c,i=job
        seed=hashlib.sha256(repr(job).encode()).hexdigest()[:12]
        tema=temas[(i+{"train":0,"validation":3,"test":7}[split])%len(temas)]
        instruction=f"""Cria 20 perguntas originais em português europeu para classificar intenções de um assistente culinário com uma receita selecionada.
Classes e fronteiras: {json.dumps(spec,ensure_ascii=False)}
Classe obrigatória: {c} - {spec[c]}.
Lote {seed}, partição {split}. Tema de contraste partilhado com as outras classes deste lote: {tema}. Usa o tema quando fizer sentido; nas classes I/J/K não forces o tema se desvirtuar a intenção.
Distribuição obrigatória, nesta ordem: 4 perguntas curtas (2 a 5 palavras), 4 coloquiais, 4 implícitas mas inequivocamente classificáveis, 3 com erros naturais de escrita ou pontuação, 3 mais elaboradas e 2 próximas da fronteira com outra classe mas claramente pertencentes à classe pedida. Para K, a ambiguidade deve ser genuína, não apenas uma frase curta. Para I, usa também assuntos não culinários que partilham palavras com a culinária; para J, pedidos culinários não suportados. Não uses erros artificiais excessivos.
Contrastes de intenção: quantidade prevista (A), quantidade para outras doses (B), quantidade disponível chega ou falta (C), alternativa a ingrediente (D), passo da receita (E), explicação de técnica (F), duração (G), temperatura (H). Usa vocabulário semelhante em classes diferentes. Não confundas ausência de ingrediente com pedido explícito de substituição; se não for possível distinguir o pedido, pertence a K. Evita padrões repetidos e frases quase iguais. Varia pessoas, situações, operações e ingredientes. Não transformes cada exemplo numa pergunta formal. Não menciones rótulos, não respondas às perguntas. Evita depender de contexto de conversas anteriores. Não copies receitas nem textos de sites. Uma pergunta por string. Em caso de fronteira, respeita a definição da classe. Devolve apenas o JSON pedido."""
        with tempfile.TemporaryDirectory() as d:
            sp=Path(d)/"schema.json"; op=Path(d)/"out.json"
            sp.write_text(json.dumps(schema))
            cmd=["codex","--ask-for-approval","never","-c","model_reasoning_effort=low","exec","--sandbox","read-only","--skip-git-repo-check","--output-schema",str(sp),"--json","-o",str(op),"--model",a.model,"-"]
            res=subprocess.run(cmd,input=instruction,text=True,capture_output=True,timeout=300)
            if res.returncode or not op.exists():
                print("Interrompido; lotes válidos preservados.",job,res.stderr[-1000:]); return 1
            qs=json.loads(op.read_text())["questions"]
        if not isinstance(qs,list) or any(not isinstance(q,str) for q in qs):
            print("Formato inválido:",job); return 1
        keys=[key(q) for q in qs]
        if len(qs)!=20 or len(set(keys))!=20 or any(k in seen for k in keys) or any(not q.strip() or "\n" in q or len(q)>400 for q in qs):
            print("Lote rejeitado; repetir execução:",job); return 1
        rows=[{"question":q,"label":c,"group":"%s_%s_%03d"%job} for q in qs]
        tmp=path(job).with_suffix(".tmp")
        tmp.write_text(json.dumps(rows,ensure_ascii=False,indent=2),encoding="utf-8")
        tmp.replace(path(job)); seen.update(keys); new+=1
        print("OK",job,"novos:",new,flush=True)
    if all(path(job).exists() for job in jobs):
        for split in TARGETS:
            dest=root/(split+".jsonl")
            tmp=dest.with_suffix(".tmp")
            with tmp.open("w",encoding="utf-8") as f:
                for job in jobs:
                    if job[0]==split:
                        for r in json.loads(path(job).read_text()): f.write(json.dumps(r,ensure_ascii=False)+"\n")
            tmp.replace(dest)
        print("Dataset completo; falta auditoria semântica e de similaridade entre partições.")
    else:
        print("Lotes concluídos:",sum(path(j).exists() for j in jobs),"/",len(jobs))
    return 0
if __name__=="__main__":
    raise SystemExit(main())
