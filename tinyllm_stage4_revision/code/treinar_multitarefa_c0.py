#!/usr/bin/env python3
"""C0/C1 multitarefa: classificar, extrair e responder com o mesmo CausalLM."""
import argparse
from collections import Counter
import gc
import hashlib
import json
from pathlib import Path
import random
import time
from classificador_c0 import CLASSES, label_ids, key

TASKS=("classify","extract_B","extract_C","answer_A","answer_B","answer_C")
SPLITS=("train","validation","test")
MAX_CONTEXT=512

def clean(s):
    return " ".join(s.split())

def read_data(root):
    root=Path(root)
    manifest=json.loads((root/"manifest.json").read_text(encoding="utf-8"))
    data={}; seen=set(); groups={}; questions={}
    for s in SPLITS:
        f=root/(s+".jsonl")
        if hashlib.sha256(f.read_bytes()).hexdigest()!=manifest["splits"][s]["sha256"]:
            raise ValueError(f"{s}: hash diferente do manifesto")
        rows=[json.loads(line) for line in f.read_text(encoding="utf-8").splitlines() if line.strip()]
        counts=Counter(r["task"] for r in rows)
        if set(counts)!=set(TASKS) or counts!=manifest["splits"][s]["tasks"]:
            raise ValueError(f"{s}: contagens divergentes")
        for r in rows:
            k=key(r["prompt"])
            if k in seen or groups.setdefault(r["group"],s)!=s or questions.setdefault(key(r["question"]),s)!=s:
                raise ValueError(f"Duplicação ou fuga entre partições: {r['question']}")
            seen.add(k)
            if r["task"]=="classify" and r["completion"] not in CLASSES:
                raise ValueError("Classe inválida")
        data[s]=rows
        print(s,len(rows),dict(counts),flush=True)
    return data

def encode_row(tok,r,ids):
    prefix=tok.encode(r["prompt"],add_special_tokens=False)
    if not prefix: raise ValueError("Prompt vazio")
    if r["task"]=="classify":
        target=[ids[list(CLASSES).index(r["completion"])]]
        if tok.encode(r["prompt"]+" "+r["completion"],add_special_tokens=False)!=prefix+target:
            raise ValueError("Token de classe incompatível: "+r["question"])
    else:
        combined=tok.encode(r["prompt"]+" "+r["completion"],add_special_tokens=False)
        # Preservar exatamente a tokenização do prompt de inferência.
        target=combined[len(prefix):] if combined[:len(prefix)]==prefix else tok.encode(" "+r["completion"],add_special_tokens=False)
        if not target or clean(tok.decode(target,skip_special_tokens=True))!=clean(r["completion"]):
            raise ValueError("Tokenização da resposta incompatível: "+repr(r["completion"]))
        if tok.eos_token_id is None or tok.eos_token_id in target:
            raise ValueError("EOS inválido na resposta")
        target=target+[tok.eos_token_id]
    if len(prefix)+len(target)>MAX_CONTEXT:
        raise ValueError("Exemplo excede contexto: "+r["question"])
    return {**r,"prefix_ids":prefix,"target_ids":target}

def macro_f1(cm):
    scores=[]
    for i in range(len(CLASSES)):
        den=sum(cm[i])+sum(row[i] for row in cm)
        scores.append(2*cm[i][i]/den if den else 0.)
    return sum(scores)/len(scores)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--model",required=True)
    p.add_argument("--data",required=True)
    p.add_argument("--output",required=True)
    p.add_argument("--epochs",type=int,default=8)
    p.add_argument("--patience",type=int,default=2,help="Épocas sem melhoria; 0 desativa a paragem antecipada")
    p.add_argument("--batch",type=int,default=16)
    p.add_argument("--eval-batch",type=int,default=16)
    p.add_argument("--lr",type=float,default=1e-4)
    p.add_argument("--max-new-tokens",type=int,default=80)
    a=p.parse_args()
    if min(a.epochs,a.batch,a.eval_batch,a.max_new_tokens)<1 or a.lr<=0 or a.patience<0:
        p.error("Parâmetros inválidos")
    import torch
    import torch.nn.functional as F
    from torch.utils.data import DataLoader
    from transformers import AutoTokenizer,AutoModelForCausalLM
    if not torch.cuda.is_available(): raise RuntimeError("Ativa a GPU do Kaggle")
    dev=torch.device("cuda")
    random.seed(42); torch.manual_seed(42); torch.cuda.manual_seed_all(42)
    out=Path(a.output)
    if out.exists() or out.resolve()==Path(a.model).resolve():
        raise ValueError("Usa um diretório de saída novo")
    tok=AutoTokenizer.from_pretrained(a.model)
    ids=label_ids(tok)
    if len(tok)!=8000 or tok.eos_token_id is None:
        raise ValueError("Tokenizer diferente do checkpoint esperado")
    eos=tok.eos_token_id
    pad=tok.pad_token_id if tok.pad_token_id is not None else eos
    label_tensor=torch.tensor(ids,device=dev)
    data={s:[encode_row(tok,r,ids) for r in rows] for s,rows in read_data(a.data).items()}
    for rows in data.values():
        for r in rows:
            if r["task"]!="classify" and (len(r["target_ids"])>a.max_new_tokens or len(r["prefix_ids"])+a.max_new_tokens>MAX_CONTEXT):
                raise ValueError("Limite de geração insuficiente ou contexto excedido: "+r["question"])
    model=AutoModelForCausalLM.from_pretrained(a.model).to(dev)
    if model.config.vocab_size!=len(tok) or sum(p.numel() for p in model.parameters())!=51294720:
        raise ValueError("Checkpoint diferente de F_h512_L12")
    model.config.use_cache=False
    def collate(rows):
        seqs=[r["prefix_ids"]+r["target_ids"] for r in rows]
        n=max(map(len,seqs))
        x=torch.tensor([v+[pad]*(n-len(v)) for v in seqs],device=dev)
        m=torch.tensor([[1]*len(v)+[0]*(n-len(v)) for v in seqs],device=dev)
        y=torch.tensor([[-100]*len(r["prefix_ids"])+r["target_ids"]+[-100]*(n-len(v))
                        for r,v in zip(rows,seqs)],device=dev)
        return x,m,y
    @torch.inference_mode()
    def evaluate(current,rows,details=False):
        current.eval()
        cm=[[0]*len(CLASSES) for _ in CLASSES]
        pred_rows=[]; stats={}
        for task in TASKS:
            items=[r for r in rows if r["task"]==task]
            correct=0; ended=0
            for i in range(0,len(items),a.eval_batch):
                b=items[i:i+a.eval_batch]
                seqs=[r["prefix_ids"] for r in b]
                width=max(map(len,seqs))
                if task=="classify":
                    x=torch.tensor([v+[pad]*(width-len(v)) for v in seqs],device=dev)
                    m=torch.tensor([[1]*len(v)+[0]*(width-len(v)) for v in seqs],device=dev)
                    z=current(input_ids=x,attention_mask=m,use_cache=False).logits
                    selected=z[torch.arange(len(b),device=dev),m.sum(1)-1][:,label_tensor]
                    ps=selected.float().softmax(-1)
                    conf,preds=ps.max(-1)
                    for r,pred,prob in zip(b,preds.tolist(),conf.tolist()):
                        label=list(CLASSES)[pred]
                        actual=list(CLASSES).index(r["completion"])
                        cm[actual][pred]+=1
                        ok=label==r["completion"]
                        correct+=ok
                        if details: pred_rows.append({"task":task,"question":r["question"],"expected":r["completion"],"predicted":label,"correct":ok,"relative_probability":prob})
                else:
                    # Left padding apenas durante a geração em lote.
                    x=torch.tensor([[pad]*(width-len(v))+v for v in seqs],device=dev)
                    m=torch.tensor([[0]*(width-len(v))+[1]*len(v) for v in seqs],device=dev)
                    generated=current.generate(input_ids=x,attention_mask=m,max_new_tokens=a.max_new_tokens,
                        do_sample=False,pad_token_id=pad,eos_token_id=eos,use_cache=True)
                    for r,seq in zip(b,generated[:,width:].tolist()):
                        stop=eos in seq
                        if stop: seq=seq[:seq.index(eos)]
                        text=tok.decode(seq,skip_special_tokens=True).strip()
                        ok=stop and clean(text)==clean(r["completion"])
                        correct+=ok; ended+=stop
                        if details: pred_rows.append({"task":task,"question":r["question"],"expected":r["completion"],"predicted":text,"correct":ok,"eos":stop,"tool_result":r.get("tool_result")})
            stats[task]={"n":len(items),"correct":correct,"score":correct/len(items)}
            if task!="classify": stats[task]["eos_rate"]=ended/len(items)
        f1=macro_f1(cm)
        extract=(stats["extract_B"]["score"]+stats["extract_C"]["score"])/2
        answer=sum(stats["answer_"+c]["score"] for c in "ABC")/3
        return {"tasks":stats,"classification_macro_f1":f1,"classification_confusion":cm,
                "extraction_exact":extract,"answer_exact":answer,
                "selection_score":(f1+extract+answer)/3},pred_rows
    def print_metrics(title,m):
        print(title,"score",round(m["selection_score"],4),"class_F1",round(m["classification_macro_f1"],4),
              "extract",round(m["extraction_exact"],4),"answer",round(m["answer_exact"],4),
              {t:f"{v['correct']}/{v['n']}" for t,v in m["tasks"].items()},flush=True)
    out.mkdir(parents=True)
    (out/"config_run.json").write_text(json.dumps(vars(a),indent=2),encoding="utf-8")
    print("BASELINE: avaliar as três tarefas antes do treino...",flush=True)
    baseline,_=evaluate(model,data["validation"])
    print_metrics("BASELINE validation",baseline)
    opt=torch.optim.AdamW(model.parameters(),lr=a.lr)
    best=-1.; history=[]; stale=0
    for epoch in range(1,a.epochs+1):
        model.train()
        losses=[]; start=time.monotonic()
        loader=DataLoader(data["train"],batch_size=a.batch,shuffle=True,collate_fn=collate)
        for step,(x,m,y) in enumerate(loader,1):
            logits=model(input_ids=x,attention_mask=m,use_cache=False).logits
            z=logits[:,:-1].float()
            target=y[:,1:]
            per_token=F.cross_entropy(z.reshape(-1,z.shape[-1]),target.reshape(-1),ignore_index=-100,reduction="none").view_as(target)
            # Cada exemplo tem o mesmo peso, independentemente do tamanho da resposta.
            # Assim a classificação de 1 token não é abafada pelas listas longas.
            loss=(per_token.sum(1)/(target!=-100).sum(1).clamp_min(1)).mean()
            opt.zero_grad(set_to_none=True)
            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(),1.)
            opt.step(); losses.append(loss.item())
            if step==1 or step%25==0 or step==len(loader):
                print(f"Época {epoch}/{a.epochs} | passo {step}/{len(loader)} | loss média {sum(losses)/len(losses):.4f}",flush=True)
        metrics,_=evaluate(model,data["validation"])
        print_metrics(f"EPOCH {epoch} validation",metrics)
        history.append({"epoch":epoch,"train_loss":sum(losses)/len(losses),"seconds":round(time.monotonic()-start,1),"validation":metrics})
        if metrics["selection_score"]>best:
            best=metrics["selection_score"]
            stale=0
            model.save_pretrained(out/"best")
            tok.save_pretrained(out/"best")
            print("NOVO MELHOR CHECKPOINT:",out/"best",flush=True)
        else:
            stale+=1
        (out/"history.json").write_text(json.dumps(history,indent=2),encoding="utf-8")
        if a.patience and stale>=a.patience:
            print("EARLY STOP: sem melhoria na validação",flush=True)
            break
    # Libertar o otimizador e o modelo antes de carregar os dois checkpoints.
    del opt,model
    gc.collect(); torch.cuda.empty_cache()
    final=AutoModelForCausalLM.from_pretrained(out/"best").to(dev)
    test,after=evaluate(final,data["test"],True)
    print_metrics("TEST multitarefa",test)
    del final
    gc.collect(); torch.cuda.empty_cache()
    base=AutoModelForCausalLM.from_pretrained(a.model).to(dev)
    before_test,before=evaluate(base,data["test"],True)
    print_metrics("TEST modelo-base",before_test)
    del base
    (out/"report.json").write_text(json.dumps({"baseline_validation":baseline,"best_validation_score":best,
          "test":test,"baseline_test":before_test,"note":"Multitarefa V2; exact match de geração não mede toda a equivalência semântica. A seleção usa apenas validação."},indent=2),encoding="utf-8")
    for name,rows in [("predictions_before",before),("predictions_after",after)]:
        (out/(name+".jsonl")).write_text("".join(json.dumps(r,ensure_ascii=False)+"\n" for r in rows),encoding="utf-8")
    print("PRONTO:",out,flush=True)
if __name__=="__main__":
    main()
