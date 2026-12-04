"""Experiência C0: classificar intenções com o próximo token do Tiny LLM."""
import argparse
import json
from pathlib import Path
import unicodedata

CLASSES = dict(zip("ABCDEFGHIJK", [
    "INGREDIENTS", "SCALE_QUANTITIES", "MISSING_QUANTITY", "SUBSTITUTION",
    "RECIPE_STEP", "TECHNIQUE", "TIME", "TEMPERATURE",
    "OUT_OF_DOMAIN", "UNSUPPORTED", "UNCLEAR"
]))
TARGETS = {"train":1000, "validation":100, "test":200}

def prompt(q):
    return "Tarefa: Classificar intenção.\nPergunta: "+q.strip()+"\nClasse:"

def key(q):
    return " ".join(unicodedata.normalize("NFKC",q).casefold().split())

def label_ids(tok):
    ids=[]
    for c in CLASSES:
        p=prompt("Quantos ovos preciso?")
        base=tok.encode(p,add_special_tokens=False)
        full=tok.encode(p+" "+c,add_special_tokens=False)
        if full[:-1]!=base or len(full)!=len(base)+1:
            raise ValueError("Identificador não é um único token após o prompt: "+c)
        ids.append(full[-1])
    if len(set(ids))!=len(ids) or set(ids)&set(tok.all_special_ids):
        raise ValueError("Identificadores não distintos ou especiais")
    return ids

def load_data(root, targets=None):
    seen=set()
    groups={}
    data={}
    for split,minimum in (targets or TARGETS).items():
        rows=[]
        counts=dict.fromkeys(CLASSES,0)
        with (Path(root)/(split+".jsonl")).open(encoding="utf-8") as f:
            for line in f:
                r=json.loads(line)
                q,c,g=r["question"],r["label"],r["group"]
                if not isinstance(q,str) or not q.strip() or "\n" in q or c not in CLASSES or not isinstance(g,str) or not g.strip():
                    raise ValueError("Exemplo inválido: "+repr(r))
                k=key(q)
                if k in seen or groups.setdefault(g,split)!=split:
                    raise ValueError("Duplicação ou fuga entre partições: "+repr(r))
                seen.add(k)
                counts[c]+=1
                rows.append(r)
        if min(counts.values())<minimum:
            raise ValueError(f"{split}: dados insuficientes: {counts}")
        data[split]=rows
        print(split,counts)
    return data

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--model",required=True)
    p.add_argument("--data")
    p.add_argument("--output",default="classificador_c0")
    p.add_argument("--check-only",action="store_true")
    p.add_argument("--epochs",type=int,default=3)
    p.add_argument("--batch",type=int,default=16)
    stages=p.add_mutually_exclusive_group()
    stages.add_argument("--pilot",action="store_true",help="Microtreino: 20/5/5 exemplos por classe")
    stages.add_argument("--stage2",action="store_true",help="Experiência intermédia: 100/10/20 exemplos por classe")
    p.add_argument("--lr",type=float,default=2e-5)
    a=p.parse_args()
    if a.epochs<1 or a.batch<1 or a.lr<=0: p.error("Parâmetros inválidos")
    from transformers import AutoTokenizer
    tok=AutoTokenizer.from_pretrained(a.model)
    labels=label_ids(tok)
    print(dict(zip(CLASSES,labels)))
    if a.check_only:
        return
    if not a.data:
        p.error("--data obrigatório para treino")
    import torch
    from transformers import AutoModelForCausalLM
    from torch.utils.data import DataLoader
    from collections import Counter
    import random
    random.seed(42)
    torch.manual_seed(42)
    data=load_data(a.data,{"train":20,"validation":5,"test":5} if a.pilot else {"train":100,"validation":10,"test":20} if a.stage2 else None)
    dev=torch.device("cuda" if torch.cuda.is_available() else "cpu")
    model=AutoModelForCausalLM.from_pretrained(a.model).to(dev)
    model.config.use_cache=False
    if model.config.vocab_size!=len(tok):
        raise ValueError("Vocabulário diferente do checkpoint")
    label_tensor=torch.tensor(labels,device=dev)
    pad=tok.pad_token_id if tok.pad_token_id is not None else tok.eos_token_id
    if pad is None: raise ValueError("Tokenizer sem pad/eos")
    def collate(rows):
        seqs=[]
        ys=[]
        for r in rows:
            text=prompt(r["question"])
            x=tok.encode(text,add_special_tokens=False)
            j=list(CLASSES).index(r["label"])
            if len(x)>511 or tok.encode(text+" "+r["label"],add_special_tokens=False)!=x+[labels[j]]:
                raise ValueError("Prompt demasiado longo ou token incompatível")
            seqs.append(x)
            ys.append(j)
        n=max(map(len,seqs))
        return (torch.tensor([x+[pad]*(n-len(x)) for x in seqs],device=dev),
                torch.tensor([[1]*len(x)+[0]*(n-len(x)) for x in seqs],device=dev),
                torch.tensor(ys,device=dev))
    def logits(batch):
        x,m,y=batch
        z=model(input_ids=x,attention_mask=m).logits
        return z[torch.arange(len(x),device=dev),m.sum(1)-1],y
    def evaluate(rows):
        model.eval()
        cm=[[0]*11 for _ in range(11)]
        with torch.no_grad():
            for batch in DataLoader(rows,batch_size=a.batch,collate_fn=collate):
                z,y=logits(batch)
                pred=z[:,label_tensor].argmax(1)
                for t,k in zip(y.tolist(),pred.tolist()): cm[t][k]+=1
        f1={}
        for i,c in enumerate(CLASSES):
            tp=cm[i][i]
            den=sum(cm[i])+sum(row[i] for row in cm)
            f1[c]=2*tp/den if den else 0
        return {"accuracy":sum(cm[i][i] for i in range(11))/len(rows),
                "macro_f1":sum(f1.values())/11,"f1":f1,"confusion":cm}
    out=Path(a.output)
    if out.resolve()==Path(a.model).resolve() or out.exists():
        raise ValueError("Usa um diretório de saída novo; não sobrescrever checkpoint")
    opt=torch.optim.AdamW(model.parameters(),lr=a.lr)
    baseline=evaluate(data["validation"])
    print("BASELINE validation",json.dumps(baseline),flush=True)
    best=-1
    out.mkdir(parents=True)
    for epoch in range(a.epochs):
        model.train()
        losses=[]
        for batch in DataLoader(data["train"],batch_size=a.batch,shuffle=True,collate_fn=collate):
            z,y=logits(batch)
            # Cross-entropy sobre todo o vocabulário; só o token alvo recebe supervisão.
            loss=torch.nn.functional.cross_entropy(z.float(),label_tensor[y])
            opt.zero_grad(set_to_none=True)
            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(),1.)
            opt.step()
            losses.append(loss.item())
        m=evaluate(data["validation"])
        print("epoch",epoch+1,"loss",sum(losses)/len(losses),"validation",m,flush=True)
        if m["macro_f1"]>best:
            best=m["macro_f1"]
            model.save_pretrained(out/"best")
            tok.save_pretrained(out/"best")
    model=AutoModelForCausalLM.from_pretrained(out/"best").to(dev)
    report=evaluate(data["test"])
    report["baseline_validation"]=baseline
    report["best_validation_macro_f1"]=best
    report["pilot"]=a.pilot
    report["stage2"]=a.stage2
    (out/"report.json").write_text(json.dumps(report,indent=2))
    print("TEST",json.dumps(report))
if __name__=="__main__":
    main()
