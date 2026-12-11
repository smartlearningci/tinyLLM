"""Regressão controlada M6B sobre os mesmos 1889 casos do MVP ABC V3.
Apenas pesos e espaço de classificação A–L mudam. Todas as ferramentas,
guardas e respostas V3 ficam intactas. K, tal como D–L, é recusada nesta
primeira experiência para conservar o contrato anterior. Sem limiar novo.
Não usar como substituto do MVP validado antes de analisar os resultados.
"""
import argparse,json,sqlite3
from pathlib import Path
from contextlib import closing
from statistics import median
import mvp_abc_integrado_v3 as v3
from mvp_abc_integrado_v3 import old,tools,cm,c3,NO,UNSUPPORTED,sha,M5B,parameter_eq

M6B="a8f3d5ef223d194d236f7d28ec2a31a915f86c54a1e4600ad11d69ac8326abe7"
TOKENIZER="e7da31235ce7a28f52d45797ed68fd453072b904ab6d755844f50fe9cdfb550b"
CONFIG="5ae22fe37051ade52344d30b12bdad75081179791c24366d0f2380de931a8405"
V3_SHA="4d5f0a0f5c9ae4221d418680c322d703162f8f608fce1ae3e5175355dd5d9624"
C3_SHA="6d237f7e26256a0bddb6cb7d8206ee00ced2fcfd6339a824dfed58d205ebedce"

def self_test():
    assert len(M6B)==64
    assert len(TOKENIZER)==64
    assert len(CONFIG)==64
    assert len(V3_SHA)==64
    assert len(C3_SHA)==64

def preflight(args):
    checks=[("pesos M6B",Path(args.model)/"model.safetensors",M6B),
            ("tokenizer",Path(args.model)/"tokenizer.json",TOKENIZER),
            ("MVP V3 original",Path(v3.__file__),V3_SHA),
            ("C3 original",Path(c3.__file__),C3_SHA)]
    if args.benchmark:checks.append(("configuração congelada",Path(args.config),CONFIG))
    for label,path,want in checks:
        if not path.is_file():raise SystemExit(f"Ficheiro em falta: {path}")
        got=sha(path)
        if got!=want:raise SystemExit(f"SHA diferente — {label}: {got} (esperado {want})")
        print("[OK]",label,got,flush=True)
    if args.benchmark:
        cfg=json.loads(Path(args.config).read_text())
        for label,path,key in [("base de dados",args.db,"db_sha"),("MVP original",old.__file__,"mvp_sha"),("ferramentas",tools.__file__,"tools_sha")]:
            if sha(path)!=cfg[key]:raise SystemExit("SHA diferente do benchmark: "+label)
        if cfg["model_sha"]!=M5B or cfg["tokenizer_sha"]!=TOKENIZER:
            raise SystemExit("Referência original incorreta")

class Assistant(v3.Assistant):
    def __init__(self,path,device,debug):
        super().__init__(path,device,debug)
        self.classes=list("ABCDEFGHIJKL")
        prefix="Tarefa: Classificar intenção.\nPergunta: Teste\nClasse:"
        base=self.tok.encode(prefix,add_special_tokens=False)
        self.ids=[]
        for c in self.classes:
            t=self.tok.encode(prefix+" "+c,add_special_tokens=False)
            assert t[:-1]==base and len(t)==len(base)+1,(c,t)
            self.ids.append(t[-1])
        assert len(set(self.ids))==12
        self.last_absolute=None
        print("[OK] Classes A–L:",dict(zip(self.classes,self.ids)),flush=True)

    def classify(self,q):
        x=self.inputs("Tarefa: Classificar intenção.\nPergunta: "+q+"\nClasse:")
        with self.torch.inference_mode():
            logits=self.model(input_ids=x).logits[0,-1].float()
            restricted=logits[self.ids].softmax(-1)
            i=restricted.argmax().item()
            self.last_absolute=logits.softmax(-1)[self.ids[i]].item()
        return self.classes[i],restricted[i].item()

    def evaluate(self,q,r,confirm_b=None):
        self.last_absolute=None
        trace=super().evaluate(q,r,confirm_b)
        trace["absolute_confidence"]=self.last_absolute
        return trace

def compare_baseline(results,path):
    p=Path(path)
    if not p.is_file():
        return dict(status="missing",path=str(p))
    prev=[json.loads(line) for line in p.read_text(encoding="utf-8").splitlines() if line.strip()]
    keys=("id","group","q","expected","expected_parameter")
    if len(prev)!=len(results) or any(any(a.get(k)!=b.get(k) for k in keys) for a,b in zip(prev,results)):
        return dict(status="incompatible",path=str(p),reason="Casos/oráculos/ordem diferentes")
    out=dict(status="matched_cases",path=str(p),sha256=sha(p),groups={})
    for g in ["all"]+sorted({r["group"] for r in results}):
        pairs=[(a,b) for a,b in zip(prev,results) if g=="all" or b["group"]==g]
        out["groups"][g]=dict(n=len(pairs),m5b_correct=sum(a["correct"] for a,b in pairs),
            m6b_correct=sum(b["correct"] for a,b in pairs),
            recovered=sum(not a["correct"] and b["correct"] for a,b in pairs),
            regressed=sum(a["correct"] and not b["correct"] for a,b in pairs))
    out["regressions"]=[{k:b.get(k) for k in ("id","group","q","observed","parameter","action","response","expected","error")} for a,b in zip(prev,results) if a["correct"] and not b["correct"]]
    return out

def benchmark(bot,args,con):
    cfg=json.loads(Path(args.config).read_text())
    for name,p in [("tokenizer_sha",Path(args.model)/"tokenizer.json"),("db_sha",args.db),("mvp_sha",old.__file__),("tools_sha",tools.__file__)]:
        if sha(p)!=cfg[name]:raise SystemExit("SHA diferente do V3: "+name)
    if cfg["model_sha"]!=M5B:raise SystemExit("Referência original não é M5B")
    if len(cfg["cases"])+len(cm.fixtures())!=1889:raise SystemExit("Número de casos diferente do benchmark original")
    recipes=[json.loads(con.execute("SELECT payload FROM recipes WHERE url=?",(u,)).fetchone()[0]) for u in cfg["recipes"]]
    cases=[dict(x) for x in cfg["cases"]]+cm.fixtures()
    root=Path(args.out);root.mkdir(parents=True,exist_ok=True)
    target=root/"resultados.jsonl"
    if target.exists():raise SystemExit("Usa outra pasta --out.")
    (root/"manifest.json").write_text(json.dumps(dict(config_sha=sha(args.config),implementation_sha=sha(__file__),c3_sha=sha(c3.__file__),cases=len(cases),model_sha=sha(Path(args.model)/"model.safetensors"),original_v3_sha=sha(v3.__file__),tokenizer_sha=sha(Path(args.model)/"tokenizer.json"),routing="A-L argmax; legacy ABC only; no threshold"),indent=2))
    results=[]
    print("[OK] Casos integrados:",len(cases),flush=True)
    with target.open("x",encoding="utf-8") as f:
        for i,x in enumerate(cases,1):
            r=x["fixture"] if "fixture" in x else recipes[x["recipe"]]
            c,k,p=x["cls"],x["kind"],x["p"]
            trace=bot.evaluate(x["q"],r)
            # Reference A/B uses existing deterministic tools; C original
            # and synthetic references are independent of new lack().
            if k=="negative":expected=UNSUPPORTED
            elif k=="limit":expected=old.REFUSE
            elif k in {"ambiguous","new_ambiguous"}:expected=NO
            elif c=="A":expected="Vais precisar de:\n"+tools.ingredientes(r)
            elif c=="B":
                z=tools.escala(r,p)
                expected=z if z.startswith(("Ajuste parcial","Não foi possível","Não existe","Não existem","O número")) else "As quantidades ajustadas são:\n"+z
            else:expected=x["oracle"]
            correct=not trace["error"] and trace["response"]==expected
            if c=="A" and k=="supported":correct=correct and trace["observed"]=="A" and trace["action"]=="list"
            if k not in {"negative","limit","ambiguous","new_ambiguous"} and c in {"B","C"}:
                correct=correct and parameter_eq(trace["parameter"],p) and trace["observed"]==c
            if k=="negative":correct=correct and trace["action"]=="unsupported"
            if k=="limit":correct=correct and trace["action"]=="limit"
            if k in {"ambiguous","new_ambiguous"}:correct=correct and trace["action"]=="clarify"
            group=c if k=="supported" else k
            row=dict(id=x["id"],group=group,expected=expected,expected_parameter=p,correct=correct,**trace)
            results.append(row);f.write(json.dumps(row,ensure_ascii=False)+"\n");f.flush()
            print(f"[{i}/{len(cases)}] {group} | {x['q']} | {trace['observed']} | {trace['parameter']} | correto={correct} | {trace['seconds']:.3f}s",flush=True)
    report=dict(config_sha=sha(args.config),implementation_sha=sha(__file__),c3_sha=sha(c3.__file__),cases=len(results),technical_errors=sum(bool(r["error"]) for r in results),groups={})
    for g in sorted({r["group"] for r in results}):
        rr=[r for r in results if r["group"]==g]
        report["groups"][g]=dict(n=len(rr),correct=sum(r["correct"] for r in rr),median_seconds=median(r["seconds"] for r in rr),incorrect_execution=sum(not r["correct"] and r["action"] in {"adjust","calculate","list"} for r in rr))
    report["total_correct"]=sum(r["correct"] for r in results)
    report["accuracy"]=report["total_correct"]/len(results)
    report["model_sha"]=sha(Path(args.model)/"model.safetensors")
    report["baseline_comparison"]=compare_baseline(results,args.baseline)
    report["failures"]=[{k:r[k] for k in ("id","group","q","observed","parameter","action","response","expected","error")} for r in results if not r["correct"]]
    (root/"resumo.json").write_text(json.dumps(report,ensure_ascii=False,indent=2))
    print("===== MVP ABC M6B — regressão V3 =====\n"+json.dumps(report,ensure_ascii=False,indent=2),flush=True)

def main():
    a=argparse.ArgumentParser()
    a.add_argument("--model",default="modelos/m6b_abc")
    a.add_argument("--db",default="dados/culinaria/culinaria.sqlite")
    a.add_argument("--config",default="relatorios_locais/mvp_abc_massivo_v3/config.json")
    a.add_argument("--out",default="relatorios_locais/mvp_abc_m6b_regressao_v1")
    a.add_argument("--baseline",default="relatorios_locais/mvp_abc_integrado_v3_exec2/resultados.jsonl")
    a.add_argument("--self-test",action="store_true")
    a.add_argument("--benchmark",action="store_true")
    args=a.parse_args();self_test()
    v3.self_test()
    if args.self_test:return
    preflight(args)
    bot=Assistant(args.model,"cpu",not args.benchmark)
    with closing(sqlite3.connect(Path(args.db).resolve().as_uri()+"?mode=ro",uri=True)) as con:
        if args.benchmark:benchmark(bot,args,con);return
        print("[AVISO] MVP M6B experimental. A, B e C; classificação A–L experimental; D–L sem ferramentas. Ajustes B não persistem entre perguntas.",flush=True)
        while True:
            term=input("\nPesquisar receita (ou sair): ").strip()
            if term.casefold()=="sair":return
            rows=con.execute("SELECT title,payload FROM recipes WHERE instr(lower(title),lower(?))>0 ORDER BY title LIMIT 30",(term,)).fetchall()
            if not rows:print("Sem resultados.");continue
            for i,(title,_) in enumerate(rows,1):print(i,title)
            try:
                n=int(input("Número da receita: "))
                if not 1<=n<=len(rows):raise ValueError()
            except ValueError:print("Seleção inválida.");continue
            title,payload=rows[n-1];r=json.loads(payload)
            print("[OK]",title,"| Doses originais:",r.get("servings"),flush=True)
            while True:
                q=input("\nTu (trocar / sair): ").strip()
                if q.casefold()=="sair":return
                if q.casefold()=="trocar":break
                def confirm(p):
                    return input(f"Confirmas o ajuste ({p})? [s/N] ").strip().casefold() in {"s","sim"}
                result=bot.evaluate(q,r,confirm_b=confirm)
                print("Assistente:",result["response"],flush=True)

if __name__=="__main__":main()
