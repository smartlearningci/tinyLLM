#!/usr/bin/env python3
"""Piloto de textos culinários originais PT-PT, sem usar textos de terceiros."""
import argparse, hashlib, json, subprocess, tempfile, re, unicodedata
from pathlib import Path
from collections import Counter
from tokenizers import Tokenizer
from workers_conhecimento import run_batches, record_usage
import time

TOPICS={
"tecnicas":["Refogar cebola","Saltear legumes","Estufar","Guisar","Assar no forno","Gratinar","Escalfar ovos","Cozer a vapor","Banho-maria","Branquear legumes","Reduzir um molho","Emulsionar","Bater claras em castelo","Envolver claras numa massa","Amassar pão","Levedar massa","Estender massa","Peneirar farinha","Incorporar farinha","Desfazer grumos"],
"ingredientes":["Farinha de trigo","Fermento de padeiro e fermento químico","Ovos inteiros, claras e gemas","Natas","Manteiga e azeite","Arroz carolino e agulha","Leguminosas secas","Batata","Cebola e alho","Ervas aromáticas","Amido de milho","Chocolate"],
"utensilios":["Tacho e frigideira","Varinha mágica","Passe-vite","Batedor de arames","Balança de cozinha","Peneira","Espátula","Rolo da massa"],
"medidas_tempos":["Massa e volume","Colheres e chávenas","Dobro e metade de uma receita","Tempo de preparação e cozedura","Pré-aquecimento do forno","Temperatura ambiente","Repouso da massa","Diferença entre lume e temperatura do forno"],
"processos":["Preparar uma sopa de legumes","Preparar um bolo simples","Preparar arroz branco","Preparar uma salada","Preparar uma omelete","Preparar um molho de tomate","Preparar panquecas","Preparar massa de pão"]
}
HASH="e7da31235ce7a28f52d45797ed68fd453072b904ab6d755844f50fe9cdfb550b"
RULES="""Escreve textos didáticos ORIGINAIS de culinária em português europeu, para pré-treino causal de um modelo pequeno. Não são perguntas/respostas nem instruções para um assistente. Usa conhecimento geral, sem consultar, copiar ou parafrasear fontes específicas, receitas comerciais ou páginas web. Cada texto deve ser autónomo, rigoroso, fluido, concreto, com exemplos simples e vocabulário de cozinha de Portugal. Evita introduções vazias, listas artificiais, repetições, números desnecessários e linguagem de marketing. Explica o que é, como se faz, sinais observáveis, erros comuns e distinções relevantes quando fizer sentido. Não inventes regras universais de tempos, temperaturas ou substituições. Não dês instruções de conservação, segurança alimentar, alergias, alimentação infantil ou temperaturas internas de segurança sem validação externa; se o tema exigir isso, limita-te a explicar o conceito. Não confundas quantidades de uma receita com regras gerais. Cerca de 100 a 170 palavras por texto. Cada variação deve abordar uma perspetiva realmente distinta, não ser uma paráfrase da anterior. Devolve exatamente um texto por ID."""
def key(s):return " ".join(unicodedata.normalize("NFKC",s).casefold().split())
def dump(p,x):
    t=p.with_suffix(".tmp");t.write_text(json.dumps(x,ensure_ascii=False,indent=2)+"\n",encoding="utf-8");t.replace(p)
def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--tokenizer",default="modelos/ptpt_400m_final/tokenizer.json")
    p.add_argument("--out",default="dados/culinaria/conhecimento_v1/piloto_original")
    p.add_argument("--model",default="gpt-6-luna")
    p.add_argument("--batch",type=int,default=5)
    p.add_argument("--limit",type=int,default=4,help="Novos lotes; 0 todos")
    p.add_argument("--workers",type=int,default=8)
    a=p.parse_args()
    if a.batch<1 or a.limit<0 or a.workers<1:p.error("Parâmetros inválidos")
    path=Path(a.tokenizer)
    if hashlib.sha256(path.read_bytes()).hexdigest()!=HASH:raise ValueError("Tokenizer incorreto")
    tok=Tokenizer.from_file(str(path))
    if tok.get_vocab_size()!=8000:raise ValueError("Vocabulário incorreto")
    root=Path(a.out);root.mkdir(parents=True,exist_ok=True)
    spec={"tokenizer_sha256":HASH,"model":a.model,"batch":a.batch,"rules_sha256":hashlib.sha256(RULES.encode()).hexdigest(),"topics":TOPICS}
    conf=root/"config.json"
    if conf.exists() and json.loads(conf.read_text())!=spec:raise ValueError("Configuração alterada; usar nova pasta")
    dump(conf,spec)
    queue=[]
    for i in range(max(map(len,TOPICS.values()))):
        for area,topics in TOPICS.items():
            if i<len(topics):
                topic=topics[i];queue.append({"id":hashlib.sha256((area+"\0"+topic).encode()).hexdigest(),"area":area,"topic":topic})
    batches=[queue[i:i+a.batch] for i in range(0,len(queue),a.batch)]
    def validate(items,b):
        ids={r["id"] for r in b}
        if len(items)!=len(ids) or {r["id"] for r in items}!=ids:raise ValueError("IDs inválidos")
        for r in items:
            text=r["text"].strip()
            n=len(tok.encode(text,add_special_tokens=False).ids)
            if not 60<=len(text.split())<=230 or not 80<=n<=511:raise ValueError("Comprimento inválido")
            if r["tokens"]!=n:raise ValueError("Contagem divergente")
        return items
    jobs=[]
    for i,b in enumerate(batches):
        f=root/f"batch_{i:04d}.json"
        if f.exists():validate(json.loads(f.read_text()),b);continue
        jobs.append((i,b))
    if a.limit:jobs=jobs[:a.limit]
    def worker(i,b):
        f=root/f"batch_{i:04d}.json"
        short={str(j+1):r for j,r in enumerate(b)}
        payload=[{"id":j,"area":r["area"],"topic":r["topic"]} for j,r in short.items()]
        schema={"type":"object","properties":{"texts":{"type":"array","minItems":len(b),"maxItems":len(b),"items":{"type":"object","properties":{"id":{"type":"string","enum":list(short)},"text":{"type":"string"}},"required":["id","text"],"additionalProperties":False}}},"required":["texts"],"additionalProperties":False}
        result=None
        for attempt in range(3):
            with tempfile.TemporaryDirectory() as d:
                sp=Path(d)/"schema.json";op=Path(d)/"result.json";sp.write_text(json.dumps(schema))
                cmd=["codex","--ask-for-approval","never","-c","model_reasoning_effort=medium","exec","--sandbox","read-only","--skip-git-repo-check","--output-schema",str(sp),"--json","-o",str(op),"--model",a.model,"-"]
                started=time.monotonic()
                try:res=subprocess.run(cmd,input=RULES+"\n"+json.dumps(payload,ensure_ascii=False),text=True,capture_output=True,timeout=300,cwd=d)
                except subprocess.TimeoutExpired:print("Timeout; progresso preservado");break
                record_usage(root,"generate_"+str(i)+"_"+str(attempt),res.stdout,time.monotonic()-started,res.returncode==0 and op.exists())
                if res.returncode or not op.exists():print(res.stderr[-1500:]);break
                try:
                    items=json.loads(op.read_text())["texts"]
                    if len(items)!=len(short) or {r["id"] for r in items}!=set(short):raise ValueError("IDs inválidos")
                    converted=[]
                    for r in items:
                        t=r["text"].strip();converted.append({**short[r["id"]],"text":t,"tokens":len(tok.encode(t,add_special_tokens=False).ids),"origin":"original_generated","model":a.model,"review_status":"pending"})
                    result=validate(converted,b);break
                except (ValueError,TypeError,KeyError,AttributeError) as e:
                    print("Tentativa inválida",attempt+1,e)
                    (root/f"invalid_{i:04d}_{attempt}.txt").write_text(op.read_text())
        if result is None:return False
        dump(f,result);print("Lote",i+1,"/",len(batches),sum(r["tokens"] for r in result),"tokens",flush=True)
        return True
    execution=run_batches(jobs,worker,a.workers)
    rows=[];seen=set();duplicates=0
    for i,b in enumerate(batches):
        f=root/f"batch_{i:04d}.json"
        if not f.exists():continue
        for r in validate(json.loads(f.read_text()),b):
            k=key(r["text"])
            if k in seen:duplicates+=1;continue
            seen.add(k);rows.append(r)
    dump(root/"textos_piloto.json",rows)
    summary={"execution":execution,"status":"REVIEW_ONLY","topics_total":len(queue),"documents":len(rows),"tokens":sum(r["tokens"] for r in rows),"duplicates_removed":duplicates,"areas":dict(Counter(r["area"] for r in rows)),"training_authorized":False}
    dump(root/"resumo_piloto.json",summary);print(json.dumps(summary,ensure_ascii=False,indent=2))
    print("Textos originais gerados, ainda não aprovados para treino.")
if __name__=="__main__":main()
