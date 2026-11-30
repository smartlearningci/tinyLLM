import json
import re
import sqlite3
import unicodedata
from collections import Counter
from html.parser import HTMLParser
from pathlib import Path

class Plain(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts=[]
    def handle_data(self,data):
        self.parts.append(data)
    def handle_starttag(self,tag,attrs):
        if tag in {"br","p","li","div"}:
            self.parts.append(" ")

def clean(s):
    p=Plain()
    p.feed(s)
    return unicodedata.normalize("NFC"," ".join("".join(p.parts).split()))

def nodes(x):
    if isinstance(x,list):
        for v in x:
            yield from nodes(v)
    elif isinstance(x,dict):
        yield x
        yield from nodes(x.get("@graph",[]))

def steps(x):
    if isinstance(x,list):
        for v in x:
            yield from steps(v)
    elif isinstance(x,str):
        if clean(x):
            yield clean(x)
    elif isinstance(x,dict):
        if isinstance(x.get("text"),str) and clean(x["text"]):
            yield clean(x["text"])
        elif "itemListElement" in x:
            yield from steps(x["itemListElement"])

folder=Path("dados/culinaria/tecnicas_v1")
folder.mkdir(parents=True,exist_ok=True)
source=Path("dados/culinaria/pingodoce.sqlite")
counts=Counter()
issues=[]
equipment={"faca","cordel","chapa ou grelhador","tenaz","tigela","película aderente","tábua","espátula","tabuleiro","esteira","taça","escorredor","panela","tacho"}
with sqlite3.connect(source.resolve().as_uri()+"?mode=ro",uri=True) as db, (folder/"tecnicas.jsonl").open("w",encoding="utf-8") as out:
    for url,raw in db.execute("SELECT url,raw FROM pages WHERE kind='technique' ORDER BY url"):
        counts["pages"]+=1
        try:
            candidates=[n for n in nodes(json.loads(raw)) if n.get("@type") in ("Recipe","HowTo")]
            if len(candidates)!=1:
                raise ValueError("missing or ambiguous technique node")
            n=candidates[0]
            title=clean(n.get("name",""))
            instructions=list(steps(n.get("recipeInstructions",n.get("step",[]))))
            if not title or not instructions:
                raise ValueError("missing title or instructions")
            materials=[]
            for original in n.get("recipeIngredient",[]):
                value=clean(original)
                k=value.casefold().rstrip(":")
                kind="heading" if k=="vai precisar de" else "equipment" if k in equipment else "unclassified"
                materials.append(dict(original=original,text=value,kind=kind))
                counts[kind]+=1
                if kind=="unclassified":
                    issues.append(dict(url=url,title=title,material=value))
            evidence=[]
            for i,step in enumerate(instructions,1):
                times=re.findall(r"\b\d+(?:\s*(?:a|–|-)\s*\d+)?\s*(?:segundos?|minutos?|horas?)\b",step,re.I)
                if times:
                    evidence.append(dict(step=i,expressions=times))
            record=dict(url=url,title=title,description=clean(n.get("description","")),keywords=n.get("keywords"),materials=materials,steps=instructions,time_evidence=evidence,status="review" if any(m["kind"]=="unclassified" for m in materials) else "structurally_valid")
            out.write(json.dumps(record,ensure_ascii=False)+"\n")
            counts["extracted"]+=1
            counts[record["status"]]+=1
            counts["steps"]+=len(instructions)
        except (ValueError,TypeError,AttributeError) as exc:
            counts["failed"]+=1
            issues.append(dict(url=url,error=str(exc)))
(folder/"revisao.json").write_text(json.dumps(issues,ensure_ascii=False,indent=2),encoding="utf-8")
(folder/"relatorio.json").write_text(json.dumps(dict(counts),ensure_ascii=False,indent=2),encoding="utf-8")
print(json.dumps(dict(counts),ensure_ascii=False,indent=2))
