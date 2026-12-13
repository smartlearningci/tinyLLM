#!/usr/bin/env python3
"""Consolidar M6C candidato, corrigindo fuga de ação pelo título sintético.
Preserva o M6B e os testes originais. Sem chamadas Codex, sem treino.
Triagem conservadora de exemplos identificados nesta execução específica.
"""
import argparse,hashlib,json,re,unicodedata,random
from pathlib import Path
from copy import deepcopy
from collections import Counter,defaultdict
import preparar_m6c_acoes_v1 as seed

PARENT="a8f3d5ef223d194d236f7d28ec2a31a915f86c54a1e4600ad11d69ac8326abe7"
TOKEN="e7da31235ce7a28f52d45797ed68fd453072b904ab6d755844f50fe9cdfb550b"
LEGACY="fbd1cd07cf9ea066a00d8dd834e7fae9ca24c2bd95dc45a16b5f307b95aed9a6"
SEED="a249a2563eff4660311a48dfeffc4568522677a08bb3ba26381addd8c6fb9a79"
HOLD="32eb44a044014a1c8f9a28fde610643acbb5bede701c1e5a1e45c916e2a22ba5"
SOURCE={"train_candidate.jsonl":"4d99cc2aeb8e7a2ef63084840e1c4fb4ea1fbefad4a4afa905c89ec40433970f",
"validation_candidate.jsonl":"76b647a6750697d21d9a16cdffe4e6c3a675ed555ed901f9ab7053298156ab34",
"replay_candidate.jsonl":"5fe6a77a4751e1d7041d34b01c0b0d5e008ebb0250ef798e1504111104f6f146",
"candidates_all.jsonl":"0967fbf195b1cf5aa8b8bccfba64956ebdce7c6beab76771f127c5dfb7b6960b"}
# Seleção manual assistida dos IDs desta execução. Não são regras de produção.
KEEP_C={"train":{112,104,53,14,68,28,105,6,81,96,67,118,49,16,79,114,87,111,73,76,30,116,119,61,23,95,97,62,54},
"validation":{7,6,12,2,23,9,1,4}}
RESERVE_K={f"train-esclarecer-{i:04d}" for i in [64,21,93,15,101,43,74,52,22,72,34,8,50,5,92,83,109,51,63]}|{f"validation-esclarecer-{i:04d}" for i in [8,23,12,17,14]}
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def load(p):return [json.loads(l) for l in Path(p).read_text(encoding="utf-8").splitlines() if l.strip()]
def read(p):return json.loads(Path(p).read_text(encoding="utf-8"))
def norm(s):return " ".join(re.findall(r"\w+",unicodedata.normalize("NFKC",s).casefold()))
def q(r):return r.get("question",r.get("q",""))
def key(r):return norm(q(r))
def checked(root,s,manifest):
    p=root/(s+".jsonl");m=manifest["splits"][s]
    assert sha(p)==m["sha256"],p
    rr=load(p);assert len(rr)==m["rows"],p
    return rr
class Near:
    """Jaccard de trigramas: apenas triagem lexical, não auditoria semântica."""
    def __init__(self,rr=()):
        self.keys=set();self.items=[];self.post=defaultdict(list)
        for r in rr:self.add(q(r))
    @staticmethod
    def grams(k):return {k[i:i+3] for i in range(len(k)-2)}
    def add(self,s):
        k=norm(s)
        if not k or k in self.keys:return
        self.keys.add(k)
        g=self.grams(k);i=len(self.items);self.items.append((k,len(g)))
        for t in g:self.post[t].append(i)
    def hit(self,s,threshold=.85):
        k=norm(s)
        if k in self.keys:return True
        if len(k)<12:return False
        g=self.grams(k);counts=Counter()
        for t in g:counts.update(self.post.get(t,()))
        for i,n in counts.items():
            size=self.items[i][1]
            if n/(len(g)+size-n)>=threshold:return True
        return False

def clean_action(r):
    r=deepcopy(r)
    # Não ensinar ao modelo nomes de ações, partições ou IDs artificiais no título.
    # O contexto de execução deverá usar título real ou esta mesma indicação neutra.
    r["context"]["receita"]="Receita selecionada"
    r["prompt"]=seed.prompt(r["context"],r["question"])
    assert seed.valid(json.loads(r["completion"]),r["context"])
    return r
def contrast():
    """Mesma pergunta, contextos diferentes, ações diferentes.
    Grupos exclusivamente no treino; não separar versões de um par.
    Dados artificiais, sem factos de receitas ou técnicas reais.
    """
    rr=[]
    for j,(title,ing,other) in enumerate(seed.FIXTURES["train"]):
        ctx={"receita":"Receita selecionada","doses_originais":4,"doses_atuais":6,
             "etapas":5,"etapa":2,"ingredientes":[{"id":0,"nome":ing},{"id":1,"nome":other}],"foco":None,"tecnicas":[]}
        cases=[
            ("foco","E de quanto desse mesmo ingrediente é que preciso?",[({"foco":0},{"a":"quantidade","i":0}),({"foco":1},{"a":"quantidade","i":1}),({"foco":None},{"a":"esclarecer","campo":"ingrediente"})]),
            ("stock","Só disponho de 200 g desse ingrediente; será que chega?",[({"foco":0},{"a":"disponibilidade","i":0,"q":200,"u":"g"}),({"foco":1},{"a":"disponibilidade","i":1,"q":200,"u":"g"}),({"foco":None},{"a":"esclarecer","campo":"ingrediente"})]),
            ("next","Depois da etapa que acabei de consultar, qual vem a seguir?",[({"etapa":1},{"a":"seguinte"}),({"etapa":3},{"a":"seguinte"}),({"etapa":None},{"a":"esclarecer","campo":"etapa"})]),
            ("repeat","Mostra outra vez a instrução que está ativa, se faz favor.",[({"etapa":2},{"a":"repetir"}),({"etapa":4},{"a":"repetir"}),({"etapa":None},{"a":"esclarecer","campo":"etapa"})])]
        for family,question,variants in cases:
            for n,(change,expected) in enumerate(variants):
                state={**ctx,**change};assert seed.valid(expected,state)
                group=f"m6c-contrast-{j:02d}-{family}"
                rr.append(dict(id=f"{group}-{n}",task="action",question=question,context=state,
                    group=group,prompt=seed.prompt(state,question),completion=seed.compact(expected),
                    action=expected["a"],origin="synthetic_contrast_v1"))
    return rr

def write(p,rr):
    with p.open("x",encoding="utf-8") as f:
        for r in rr:f.write(seed.compact(r)+"\n")

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--work",type=Path,default=Path("relatorios_locais/m6c_codex_v1"))
    p.add_argument("--seed",type=Path,default=Path("dados/culinaria/m6c_acoes_semente_v1"))
    p.add_argument("--legacy",type=Path,default=Path("dados/culinaria/m6_dataset_v3"))
    p.add_argument("--holdout",type=Path,default=Path("relatorios_locais/m6b_holdout_v1/congelado.jsonl"))
    p.add_argument("--model",type=Path,default=Path("modelos/m6b_abc"))
    p.add_argument("--out",type=Path,default=Path("dados/culinaria/m6c_dataset_candidato_v1"))
    p.add_argument("--check-only",action="store_true")
    a=p.parse_args()
    for name,d in SOURCE.items():assert sha(a.work/name)==d,name
    assert sha(a.legacy/"manifest.json")==LEGACY and sha(a.seed/"manifest.json")==SEED
    assert sha(a.holdout)==HOLD and sha(a.model/"model.safetensors")==PARENT and sha(a.model/"tokenizer.json")==TOKEN
    lm=read(a.legacy/"manifest.json");sm=read(a.seed/"manifest.json")
    old={s:checked(a.legacy,s,lm) for s in ("train","validation","test","legacy_validation","legacy_test","qualifier_probe")}
    initial={s:checked(a.seed,s,sm) for s in ("train","validation","test")}
    replay=load(a.work/"replay_candidate.jsonl")
    assert replay==old["train"] and len(replay)==13011
    all_candidates={r["id"]:r for r in load(a.work/"candidates_all.jsonl")}
    assert len(all_candidates)==3312
    new={s:load(a.work/(s+"_candidate.jsonl")) for s in ("train","validation")}
    assert [len(new[s]) for s in new]==[2170,403]
    reserve=[];counts=Counter()
    def reject(s,r,reason):
        counts[s+":"+reason]+=1;reserve.append({"split":s,"reason":reason,"row":r})
    clean={}
    for s,rr in new.items():
        clean[s]=[]
        for r in rr:
            raw=all_candidates[r["id"]]
            assert raw["split"]==s and raw["question"]==r["question"] and raw["context"]==r["context"]
            assert raw["expected"]==json.loads(r["completion"])==json.loads(raw["audit"]["action_json"])
            assert raw["audit"]["certain"] and raw["audit"]["natural"]
            if re.search(r"\b(?:train|validation|fictíci[oa])\b",r["question"],re.I):
                reject(s,r,"synthetic_identifier_in_question");continue
            if r["action"]=="disponibilidade" and int(r["id"].split("-")[-1]) not in KEEP_C[s]:
                reject(s,r,"availability_conservative_review");continue
            if r["id"] in RESERVE_K:
                reject(s,r,"clarification_conservative_review");continue
            clean[s].append(clean_action(r))
    print("Após triagem de títulos e casos revistos:",{s:len(rr) for s,rr in clean.items()},flush=True)
    # Avaliação histórica intacta. A validação/teste semente continuam separados.
    fixed=initial["validation"]+initial["test"]+[r for s in old if s!="train" for r in old[s]]+load(a.holdout)
    forbidden=Near(fixed)
    # Preservar a avaliação histórica e remover apenas novas amostras próximas.
    for r in clean["validation"]:forbidden.add(q(r))
    action_train=[]
    groups=defaultdict(list)
    for r in [clean_action(r) for r in initial["train"]]+clean["train"]+contrast():
        groups[r["group"]].append(r)
    # No grupo contrastivo, nunca preservar só um lado de um par.
    prompts=set()
    for group,rr in groups.items():
        if any(forbidden.hit(q(r)) for r in rr):
            for r in rr:reject("train",r,"near_reserved_question")
            continue
        if len({r["prompt"] for r in rr})!=len(rr) or any(r["prompt"] in prompts for r in rr):
            for r in rr:reject("train",r,"duplicate_prompt")
            continue
        action_train.extend(rr);prompts.update(r["prompt"] for r in rr)
    train_index=Near(replay+action_train)
    action_validation=[]
    for r in clean["validation"]:
        if train_index.hit(q(r)) or Near(initial["test"]).hit(q(r)):
            reject("validation",r,"near_train_or_seed_test");continue
        action_validation.append(r)
    # Keep seed evaluation untouched to compare the original seed protocol.
    seed_near={s:sum(train_index.hit(q(r)) for r in initial[s]) for s in ("validation","test")}
    assert not ({key(r) for r in action_train+replay}&{key(r) for r in initial["validation"]+initial["test"]+action_validation})
    assert not ({key(r) for r in action_train+replay}&{key(r) for s in old if s!="train" for r in old[s]})
    assert not ({key(r) for r in action_train+replay}&{key(r) for r in load(a.holdout)})
    train=replay+action_train;random.Random(42).shuffle(train)
    splits={"train":train,"validation_action":initial["validation"]+action_validation,
            "test_action_seed":initial["test"],"validation_legacy":old["validation"],
            "test_legacy_v3":old["test"],"legacy_test":old["legacy_test"],
            "legacy_validation":old["legacy_validation"],"qualifier_probe":old["qualifier_probe"]}
    # Exact same legacy encoding as M6B; JSON action completion must round-trip exactly.
    from transformers import AutoTokenizer
    tok=AutoTokenizer.from_pretrained(a.model,local_files_only=True)
    assert len(tok)==8000 and tok.eos_token_id is not None
    def lengths(r):
        prefix=tok.encode(r["prompt"],add_special_tokens=False)
        full=tok.encode(r["prompt"]+" "+r["completion"],add_special_tokens=False)
        if r["task"]=="classify":
            assert full[:-1]==prefix and len(full)==len(prefix)+1
            return len(full)
        suffix=full[len(prefix):] if full[:len(prefix)]==prefix else tok.encode(" "+r["completion"],add_special_tokens=False)
        decoded=tok.decode(suffix,skip_special_tokens=True).strip()
        assert (decoded==r["completion"] if r["task"]=="action" else " ".join(decoded.casefold().split())==" ".join(r["completion"].casefold().split())),r.get("id",r["question"])
        assert tok.eos_token_id not in suffix and len(prefix)+128<=512 and len(suffix)+1<=128,r.get("id",r["question"])
        if r["task"]=="action":
            assert seed.valid(json.loads(r["completion"]),r["context"])
        return len(prefix)+len(suffix)+1
    summary={"protocol":"M6C-actions-pilot-v1","status":"CANDIDATE_NOT_TRAINED","parent_model_sha256":PARENT,
             "tokenizer_sha256":TOKEN,"legacy_manifest_sha256":LEGACY,"seed_manifest_sha256":SEED,
             "source_hashes":SOURCE,"actions":list(seed.SPECS),"rejected":dict(counts),
             "seed_eval_lexical_near_train_rows":seed_near,"splits":{},
             "limitations":["Synthetic same-family Codex review; not human-reviewed gold.",
                "Context title neutralized for training candidates; seed evaluation preserved as originally generated.",
                "Integer availability only; limited units; F/D knowledge still pending.",
                "No full semantic audit; no multi-turn execution or independent evaluation yet."]}
    for s,rr in splits.items():
        summary["splits"][s]={"rows":len(rr),"tasks":dict(Counter(r["task"] for r in rr)),
            "actions":dict(Counter(r["action"] for r in rr if r["task"]=="action")),
            "max_tokens":max(lengths(r) for r in rr)}
    assert len({r["prompt"] for r in train})==len(train)
    print(json.dumps(summary,ensure_ascii=False,indent=2),flush=True)
    if a.check_only:return
    if a.out.exists():p.error("Pasta existente; usar outro --out")
    a.out.mkdir(parents=True)
    for s,rr in splits.items():
        path=a.out/(s+".jsonl");write(path,rr);summary["splits"][s]["sha256"]=sha(path)
    write(a.out/"reserved.jsonl",reserve)
    (a.out/"manifest.json").write_text(json.dumps(summary,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print("[OK] Candidato consolidado:",a.out,flush=True)
if __name__=="__main__":main()
