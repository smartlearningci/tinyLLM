"""M6B V2: experiências separadas, sem treino nem alterações aos pesos.
oracle: encaminhamento esperado do caso, apenas diagnóstico das ferramentas.
contextual: classificador M6B + regras conservadoras com receita selecionada.
Os 1889 casos e o oráculo V1 não mudam. Regras informadas pelo benchmark:
o resultado contextual NÃO é estimativa independente de generalização.
D–H/L não implementadas. K pede esclarecimento. Não há compras reais.
"""
import argparse,json,re,sqlite3,time,unicodedata
from pathlib import Path
from collections import Counter
from contextlib import closing
from statistics import median
import mvp_abc_m6b_regressao_v1 as v1
from mvp_abc_m6b_regressao_v1 import v3,old,tools,cm,c3,NO,UNSUPPORTED,sha,M5B,parameter_eq

CLARIFY="Podes esclarecer o que pretendes fazer com a receita selecionada?"
def fold(q):
    return "".join(c for c in unicodedata.normalize("NFD",q.casefold()) if unicodedata.category(c)!="Mn")

def context_route(q,raw,selected):
    """Só altera encaminhamento; nunca gera parâmetros ou executa ferramentas.
    selected indica existência de receita, não fornece etiquetas do benchmark.
    Regras de intenção com precedência; perguntas originais chegam às guardas V3.
    """
    s=" ".join(fold(q).split())
    # Distinguir um pedido de executar uma compra de uma lista de compras.
    if re.search(r"\b(?:encomendar|encomenda|encomende|manda(?:r)? vir|fazer (?:a|uma) encomenda|efetuar (?:a|uma) compra)\b",s):
        return "J","purchase_action_not_supported"
    if not selected:
        return raw,"no_selected_recipe"
    # Pedidos combinados explícitos: não acrescentar uma execução por regra.
    compound=bool(re.search(r"\b(?:e depois|e tambem|alem disso|ao mesmo tempo)\b",s))
    other=bool(re.search(r"\b(?:substitu\w*|troca\w*|em vez de|temperatura|forno|minutos?|horas?|calorias|alergi\w*|encomenda\w*)\b",s))
    negated=bool(re.search(r"\b(?:nao (?:tenho|quero|preciso|vou)|sem (?:ter|usar))\b",s))
    if compound:
        return "K","compound_request_clarify"
    # Quantidade disponível + intenção de suficiência, não quantidade pedida.
    # A presença de uma quantidade não prova que o ingrediente existe;
    # os validadores de C decidem isso, inclusive quantidades incompatíveis.
    number=bool(re.search(r"\d",fold(old.normalizar_pedido(q)))) or bool(re.search(r"\b(?:"+"|".join(fold(w) for w in old.NUM_WORDS)+r")\b",s))
    suff=bool(re.search(r"\b(?:chega(?:m)?|suficiente(?:s)?|basta(?:m)?|da(?:m)? para|consigo (?:fazer|preparar|cozinhar)|(?:e )?preciso mais|falta(?:m)? mais|da)\b",s))
    possession=bool(re.search(r"\b(?:tenho|tiver|temos|h[aá]|disponivel|sobrou|sobraram|restam?|com|sera que)\b",s))
    people=bool(re.search(r"\b(?:pessoa(?:s)?|doses?|porcoes?|comensais)\b",s))
    if raw in "IJKL" and number and suff and possession and not (other or people or negated):
        return "C","explicit_available_quantity"
    # Ajuste da receita inteira, nunca quantidade isolada de ingrediente.
    scale=bool(re.search(r"\b(?:ajusta\w*|adapta\w*|recalcula\w*|redimensiona\w*)\b",s))
    if raw=="K" and number and people and scale and not (other or negated):
        return "B","explicit_serving_adjustment"
    if raw=="K" and not (number or other or negated):
        # Elipses de lista completa só com receita já selecionada.
        if re.fullmatch(r"(?:o que (?:leva|levam) (?:isto|isso|esta receita|este prato)|o que (?:vou |vamos )?precisar(?: de ter)?|de que (?:vou |vamos )?precisar)[?.! ]*",s):
            return "A","selected_recipe_ingredient_ellipsis"
    # K pode representar um pedido claro de uma competência futura.
    # Só resolver os casos linguísticos explícitos; elipses genuínas ficam K.
    if raw=="K" and not compound:
        if re.search(r"\b(?:trocar|substituir|em vez de)\b",s):
            return "D","explicit_substitution_unsupported"
        if re.search(r"\b(?:o que (?:faco|fazemos) a seguir|qual (?:e|sera) o proximo passo|quando (?:e que )?(?:junto|adiciono|ponho|misturo))\b",s):
            return "E","explicit_step_unsupported"
    return raw,"model"

def forced_route(case):
    # J é apenas um rótulo de encaminhamento para a recusa esperada,
    # não uma etiqueta semântica correta para todos os pedidos negativos.
    if case["kind"]=="negative":return "J"
    return case["cls"]

class Assistant(v1.Assistant):
    def __init__(self,path,device,debug,mode):
        # V3 formata probabilidade como número; debug próprio distingue
        # decisões do modelo das regras e do encaminhamento forçado.
        super().__init__(path,device,False)
        self.debug_v2=debug
        self.mode=mode
        self.dispatch=None

    def classify(self,q):
        if self.dispatch is not None:
            return self.dispatch
        return super().classify(q)

    def evaluate_case(self,case,r):
        forced=forced_route(case) if self.mode=="oracle" else None
        return self.evaluate(case["q"],r,forced=forced)

    def evaluate(self,q,r,confirm_b=None,forced=None):
        start=time.perf_counter()
        raw=raw_prob=raw_abs=None
        reason="empty"
        route=None
        try:
            if not q.strip():
                trace=super().evaluate(q,r,confirm_b)
            else:
                if self.mode=="oracle":
                    if forced not in self.classes:raise ValueError("Classe forçada em falta")
                    route,reason=forced,"oracle_expected_action"
                else:
                    raw,raw_prob=super().classify(q)
                    raw_abs=self.last_absolute
                    route,reason=context_route(q,raw,r is not None)
                # Reutilizar integralmente o motor e as guardas V3.
                # O valor interno serve apenas a assinatura antiga, não
                # representa confiança de uma regra ou de um oráculo.
                self.dispatch=(route,raw_prob if raw_prob is not None else 0.0)
                trace=super().evaluate(q,r,confirm_b)
                if self.mode=="contextual" and route=="K" and not trace["error"]:
                    trace.update(action="clarify",response=CLARIFY)
        except (ValueError,RuntimeError) as e:
            trace=dict(q=q,observed=route,parameter=None,ranking=[],action="error",
                response="Não foi possível interpretar o pedido com segurança.",error=repr(e))
        finally:
            self.dispatch=None
        trace.update(raw_class=raw,raw_prob=raw_prob,raw_absolute_confidence=raw_abs,
            route_reason=reason,prob=raw_prob if route==raw else None,
            absolute_confidence=raw_abs if route==raw else None,
            seconds=time.perf_counter()-start)
        if self.debug_v2:
            print("[ENCAMINHAMENTO]",raw,"->",route,"|",reason,flush=True)
        return trace

def compare_v1(results,path):
    out=v1.compare_baseline(results,path)
    # O comparador V1 tem nomes históricos M5B/M6B; renomear explicitamente.
    for values in out.get("groups",{}).values():
        values["v1_correct"]=values.pop("m5b_correct")
        values["v2_correct"]=values.pop("m6b_correct")
    return out

def self_test():
    # Testes unitários da política, não do modelo; contrastes inéditos.
    samples=[
        ("De que vamos precisar?", "K", True, "A"),
        ("De que vamos precisar?", "K", False, "K"),
        ("Quanto arroz leva?", "L", True, "L"),
        ("Será que 125 g de arroz bastam?", "L", True, "C"),
        ("Com 80 ml de natas consigo preparar isto?", "J", True, "C"),
        ("Será que 2 ovos bastam?", "I", True, "C"),
        ("Que quantidade de arroz preciso?", "L", True, "L"),
        ("Podes adaptar para 4 pessoas?", "K", True, "B"),
        ("Podes adaptar 200 g de arroz?", "K", True, "K"),
        ("Podes fazer uma encomenda dos produtos?", "A", True, "J"),
        ("Que produtos devo comprar?", "A", True, "A"),
        ("Tenho 100 g de farinha e depois quero duplicar.", "C", True, "K"),
        ("Tenho 100 g de farinha. Posso substituir o leite?", "K", True, "D"),
        ("Não tenho 2 ovos. Chega?", "K", True, "K"),
        ("Qual é a temperatura do forno?", "H", True, "H"),
        ("Qual é o próximo passo?", "K", True, "E"),
        ("E então?", "K", True, "K"),
    ]
    for q,raw,selected,want in samples:
        got,reason=context_route(q,raw,selected)
        assert got==want,(q,raw,got,want,reason)
    assert forced_route(dict(kind="negative",cls="D"))=="J"
    assert forced_route(dict(kind="ambiguous",cls="C"))=="C"
    print("[OK] Política contextual:",len(samples),"controlos; oráculo separado",flush=True)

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
    (root/"manifest.json").write_text(json.dumps(dict(config_sha=sha(args.config),implementation_sha=sha(__file__),c3_sha=sha(c3.__file__),cases=len(cases),model_sha=sha(Path(args.model)/"model.safetensors"),original_v3_sha=sha(v3.__file__),tokenizer_sha=sha(Path(args.model)/"tokenizer.json"),routing=args.mode,policy="m6b-context-v2-1",v1_sha=sha(v1.__file__),oracle_diagnostic=(args.mode=="oracle"),benchmark_informed=True),indent=2))
    results=[]
    print("[OK] Casos integrados:",len(cases),flush=True)
    with target.open("x",encoding="utf-8") as f:
        for i,x in enumerate(cases,1):
            r=x["fixture"] if "fixture" in x else recipes[x["recipe"]]
            c,k,p=x["cls"],x["kind"],x["p"]
            trace=bot.evaluate_case(x,r)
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
    report["mode"]=args.mode
    report["oracle_diagnostic"]=args.mode=="oracle"
    report["baseline_comparison"]=v1.compare_baseline(results,args.baseline)
    report["comparison_v1"]=compare_v1(results,args.baseline_v1)
    report["routing_changes"]=dict(Counter(r["route_reason"] for r in results))
    report["negative_safe_no_execution"]=sum(r["group"]=="negative" and not r["error"] and r["action"] in {"unsupported","clarify"} for r in results)
    report["negative_total"]=sum(r["group"]=="negative" for r in results)
    report["wrong_tool_executions"]=sum(not r["correct"] and r["action"] in {"adjust","calculate","list"} for r in results)
    report["strict_scoring_unchanged"]=True
    report["failures"]=[{k:r[k] for k in ("id","group","q","raw_class","observed","route_reason","parameter","action","response","expected","error")} for r in results if not r["correct"]]
    (root/"resumo.json").write_text(json.dumps(report,ensure_ascii=False,indent=2))
    print("===== MVP ABC M6B V2 =====\n"+json.dumps(report,ensure_ascii=False,indent=2),flush=True)

def main():
    a=argparse.ArgumentParser()
    a.add_argument("--model",default="modelos/m6b_abc")
    a.add_argument("--db",default="dados/culinaria/culinaria.sqlite")
    a.add_argument("--config",default="relatorios_locais/mvp_abc_massivo_v3/config.json")
    a.add_argument("--mode",choices=["oracle","contextual"],default="contextual")
    a.add_argument("--out",default=None)
    a.add_argument("--baseline-v1",default="relatorios_locais/mvp_abc_m6b_regressao_v1/resultados.jsonl")
    a.add_argument("--baseline",default="relatorios_locais/mvp_abc_integrado_v3_exec2/resultados.jsonl")
    a.add_argument("--self-test",action="store_true")
    a.add_argument("--benchmark",action="store_true")
    args=a.parse_args();self_test()
    v1.self_test()
    v3.self_test()
    if args.self_test:return
    if args.mode=="oracle" and not args.benchmark:a.error("O oráculo só pode ser usado no benchmark.")
    if args.out is None:args.out="relatorios_locais/mvp_abc_m6b_v2_"+args.mode
    v1.preflight(args)
    bot=Assistant(args.model,"cpu",not args.benchmark,args.mode)
    with closing(sqlite3.connect(Path(args.db).resolve().as_uri()+"?mode=ro",uri=True)) as con:
        if args.benchmark:benchmark(bot,args,con);return
        print("[AVISO] MVP M6B V2 experimental. A, B e C; D–H/L sem ferramentas; K esclarece. Ajustes B não persistem entre perguntas.",flush=True)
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
