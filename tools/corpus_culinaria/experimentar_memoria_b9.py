"""B9: piloto de memória com árvore exata e batch limitado.
Cada variante corre num processo novo; não modifica o MVP.
"""
import argparse,copy,json,math,resource,subprocess,sys,time
from pathlib import Path
from statistics import median
from collections import defaultdict
import mvp_abc as mvp
import experimentar_otimizacao_b7 as b7
import experimentar_candidatos_b6 as b6
from avaliar_mvp_abc_massivo import sha,M5B

QUESTIONS=["Tenho 9 pessoas para jantar. Ajustas?","Vamos jantar a sete.","Vamos jantar às sete.","Quanto tempo demora para 4 pessoas?","Somos 2 adultos e uma criança.","Faz para 8, por favor."]

def rss():
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024

def limited_trie(bot,q,cap):
    torch=bot.torch
    prefix=b7.prompt(q)
    base=bot.tok.encode(prefix,add_special_tokens=False)
    eos=bot.tok.eos_token_id
    sequences={}
    for p,forms in b6.variants().items():
        for form in forms:
            for space in (" ",""):
                whole=bot.tok.encode(prefix+space+form,add_special_tokens=False)
                if whole[:len(base)]!=base:continue
                suffix=tuple(whole[len(base):]+[eos])
                if len(suffix)<=1 or eos in suffix[:-1]:continue
                if suffix in sequences and sequences[suffix][0]!=p:raise ValueError("Sobreposição")
                sequences[suffix]=(p,space+form)
    if {p for p,_ in sequences.values()}!=set(b6.variants()):raise ValueError("Candidato ausente")
    if len(base)+max(map(len,sequences))-1>512:raise ValueError("Contexto excedido")
    children=defaultdict(set)
    for seq in sequences:
        for i,tok in enumerate(seq):children[seq[:i]].add(tok)
    forms=[];calls=1;processed=len(base);peak=1
    def visit(active,cache,logits):
        nonlocal calls,processed,peak
        pending=[]
        for i,(path,lp,history) in enumerate(active):
            for tok in sorted(children[path]):
                v=float(logits[i,tok]);seq=path+(tok,);total=lp+v;h=history+[v]
                if seq in sequences:
                    p,form=sequences[seq]
                    forms.append(dict(parameter=p,form=form,ids=list(seq),logp=total,token_logp=h))
                if seq in children:pending.append((i,tok,(seq,total,h)))
        for start in range(0,len(pending),cap):
            chunk=pending[start:start+cap]
            parents,tokens,nxt=zip(*chunk)
            # Preserve parent while processing each branch group. This bounds
            # forward batch, not total live cache across recursion levels.
            child_cache=copy.deepcopy(cache)
            child_cache.batch_select_indices(torch.tensor(parents,device=bot.device,dtype=torch.long))
            x=torch.tensor(tokens,device=bot.device,dtype=torch.long).unsqueeze(1)
            mask=torch.ones((len(nxt),len(base)+len(nxt[0][0])),device=bot.device,dtype=torch.long)
            out=bot.model(input_ids=x,attention_mask=mask,past_key_values=child_cache,use_cache=True)
            child_cache=out.past_key_values
            next_logits=out.logits[:,-1,:].float().log_softmax(-1)
            del out
            calls+=1;processed+=len(nxt);peak=max(peak,len(nxt))
            visit(nxt,child_cache,next_logits)
            del child_cache,next_logits,x,mask
    with torch.inference_mode():
        out=bot.model(input_ids=torch.tensor([base],device=bot.device),use_cache=True)
        cache=out.past_key_values
        logits=out.logits[:,-1,:].float().log_softmax(-1)
        del out
        visit([((),0.,[])],cache,logits)
    if len(forms)!=len(sequences):raise ValueError("Trie incompleta")
    ranking,mass=b7.aggregate(forms)
    return dict(ranking=ranking,forms=forms,mass=mass,forward_calls=calls,processed_tokens=processed,peak_batch=peak)

def worker(args):
    cfg=json.loads(Path(args.config).read_text())
    for name,p in [("model_sha",Path(args.model)/"model.safetensors"),("tokenizer_sha",Path(args.model)/"tokenizer.json"),("mvp_sha",mvp.__file__)]:
        if sha(p)!=cfg[name]:raise SystemExit("SHA diferente: "+name)
    if cfg["model_sha"]!=M5B:raise SystemExit("Checkpoint errado")
    refs={r["q"]:r for r in map(json.loads,Path(args.reference).read_text().splitlines())}
    before=rss();bot=mvp.Assistant(args.model,"cpu",True);loaded=rss()
    cap=args.worker
    fn=(lambda q:b7.trie(bot,q)) if cap==0 else (lambda q:limited_trie(bot,q,cap))
    fn(QUESTIONS[0])
    rows=[]
    for q in QUESTIONS:
        ref=refs[q];t=time.perf_counter();z=fn(q);elapsed=time.perf_counter()-t
        expected={x["parameter"]:x["mass"] for x in ref["ranking"]}
        delta=max(abs(x["mass"]-expected[x["parameter"]]) for x in z["ranking"])
        old={tuple(x["ids"]):x["logp"] for x in ref["forms"]}
        new={tuple(x["ids"]):x["logp"] for x in z["forms"]}
        if set(old)!=set(new):raise ValueError("Formas diferentes da B8")
        logdelta=max(abs(old[k]-new[k]) for k in old)
        top2=[x["parameter"] for x in z["ranking"][:2]]==[x["parameter"] for x in ref["ranking"][:2]]
        row=dict(q=q,seconds=elapsed,peak_rss_mib=rss(),peak_batch=z["peak_batch"],forward_calls=z["forward_calls"],mass_delta=delta,form_logp_delta=logdelta,top2_equal=top2)
        rows.append(row)
        print("[B9]",cap,q,json.dumps(row,ensure_ascii=False),flush=True)
    report=dict(cap=cap,loaded_peak_mib=loaded,before_peak_mib=before,peak_rss_mib=rss(),median_seconds=median(r["seconds"] for r in rows),peak_batch=max(r["peak_batch"] for r in rows),equivalent=all(r["top2_equal"] and r["mass_delta"]<1e-4 and r["form_logp_delta"]<.01 for r in rows),rows=rows)
    (Path(args.out)/f"batch_{cap}.json").write_text(json.dumps(report,ensure_ascii=False,indent=2))

def main():
    a=argparse.ArgumentParser()
    a.add_argument("--model",default="modelos/m5b_abc")
    a.add_argument("--config",default="relatorios_locais/mvp_abc_massivo_v3/config.json")
    a.add_argument("--reference",default="relatorios_locais/experiencia_b_v8/resultados.jsonl")
    a.add_argument("--out",default="relatorios_locais/experiencia_b_v9")
    a.add_argument("--worker",type=int,default=None)
    args=a.parse_args()
    root=Path(args.out)
    if args.worker is not None:
        worker(args);return
    root.mkdir(parents=True,exist_ok=True)
    if any(root.iterdir()):raise SystemExit("Usa outra pasta --out.")
    results=[]
    for cap in (0,16,8,4,2,1):
        print("\n===== BATCH",cap or "B8 sem limite","=====",flush=True)
        cmd=[sys.executable,"-u",__file__,"--model",args.model,"--config",args.config,"--reference",args.reference,"--out",args.out,"--worker",str(cap)]
        status=subprocess.run(cmd).returncode
        path=root/f"batch_{cap}.json"
        results.append(json.loads(path.read_text()) if status==0 and path.exists() else dict(cap=cap,error=f"Processo terminou com código {status}"))
    (root/"resumo.json").write_text(json.dumps(results,ensure_ascii=False,indent=2))
    print("===== RESUMO B9 =====",flush=True)
    for r in results:print(json.dumps({k:v for k,v in r.items() if k!="rows"},ensure_ascii=False),flush=True)
    print("[AVISO] Pico RSS por processo inclui runtime e carregamento. Batch limitado não garante limite da memória total. Piloto CPU, não Raspberry Pi. Sem alterações semânticas.",flush=True)
if __name__=="__main__":main()
