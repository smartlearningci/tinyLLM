"""Primeiras ferramentas L/E/G/H/F/D, com argumentos estruturados.
Sem classificação por regex de perguntas; sem chamada ao modelo; sem mudar ABC.
As funções devolvem dados e estados para uma futura camada de diálogo.
F e D requerem conhecimento aprovado, não sugestões geradas sem fonte.
"""
import argparse,json,re,sqlite3
from pathlib import Path
from fractions import Fraction
from collections import Counter
from contextlib import closing
import tools_c1 as tools
import ingredientes_normalizados as ix

def result(status,**data):
    return {"status":status,**data}

def ingredient_catalog(recipe):
    """IDs locais ao contexto de uma receita, nunca identificadores globais."""
    return [{"id":x["index"],"name":x["name"],"original":x["original"],"pending":x["pending"]}
            for x in ix.index_recipe(recipe)]

def quantity(recipe,ingredient_id,factor=Fraction(1)):
    """L: consultar uma entrada identificada pelo modelo/utilizador.
    Não somar entradas distintas nem escolher outra entrada automaticamente.
    """
    if type(ingredient_id) is not int:return result("clarify",message="Qual é o ingrediente?")
    matches=[x for x in ix.index_recipe(recipe) if x["index"]==ingredient_id]
    if len(matches)!=1:return result("clarify",message="Qual é o ingrediente?")
    x=matches[0]
    if x["pending"]:
        return result("unavailable",message="A quantidade deste ingrediente precisa de confirmação.",original=x["original"])
    if not isinstance(factor,Fraction) or factor<=0:return result("clarify",message="Para quantas pessoas?")
    if factor==1:
        return result("ok",ingredient_id=ingredient_id,text=tools.corrigir_unidade(x["original"]))
    try: adjusted=tools.ajustar_linha(x["original"],factor)
    except (ValueError,ZeroDivisionError):adjusted=None
    if adjusted is None:
        return result("unavailable",message="Não consegui confirmar a quantidade ajustada.",original=x["original"])
    return result("ok",ingredient_id=ingredient_id,text=adjusted)

def step(recipe,index):
    """E: consulta de etapa 1..n; navegação por estado será externa à ferramenta."""
    steps=recipe.get("steps")
    if not isinstance(steps,list) or not steps or not all(isinstance(s,str) and s.strip() for s in steps):
        return result("unavailable",message="Não tenho etapas de preparação confirmadas.")
    if type(index) is not int or not 1<=index<=len(steps):
        return result("clarify",message="Que etapa pretendes consultar?",total=len(steps))
    return result("ok",index=index,total=len(steps),text=steps[index-1])

def times(recipe,kind="all"):
    """G: devolver só tempos existentes, nunca somar ou extrapolar por doses."""
    fields={"prep":"prep_minutes","cook":"cook_minutes","total":"total_minutes"}
    if kind not in (*fields,"all"):return result("clarify",message="Queres o tempo de preparação, de cozedura ou total?")
    selected=fields if kind=="all" else {kind:fields[kind]}
    values={k:recipe.get(field) for k,field in selected.items()}
    values={k:v for k,v in values.items() if type(v) is int and v>0}
    missing=[k for k in selected if k not in values]
    if not values:return result("unavailable",message="Não tenho esse tempo confirmado.",missing=missing)
    return result("ok",minutes=values,missing=missing)

# A expressão regular abaixo EXTRAI evidência da fonte; não interpreta
# a intenção do utilizador, nem deduz temperaturas que não estão na receita.
TEMP=re.compile(r"(?<![\d.,])\d+(?:[.,]\d+)?\s*(?:[º°]\s*C\b|graus(?:\s+Celsius)?\b)",re.I)
def temperatures(recipe,index=None):
    """H: passos que contêm referências explícitas a temperatura.
    Mantém o texto da etapa; não escolhe arbitrariamente entre forno/óleo/etc.
    """
    steps=recipe.get("steps")
    if not isinstance(steps,list):return result("unavailable",message="Não tenho temperatura confirmada.")
    if index is not None and (type(index) is not int or not 1<=index<=len(steps)):
        return result("clarify",message="A que etapa te referes?")
    evidence=[]
    for i,s in enumerate(steps,1):
        if not isinstance(s,str) or (index is not None and i!=index):continue
        values=[m.group() for m in TEMP.finditer(s)]
        if values:evidence.append({"step":i,"mentions":values,"text":s})
    if not evidence:return result("unavailable",message="Não encontrei uma temperatura explícita nessa informação.")
    return result("ok",evidence=evidence)

def technique(con,url):
    """F: consulta por ID explícito, não pesquisa semântica por palavras-chave.
    Exige aprovação de qualidade e segurança antes de apresentar instruções;
    autorização de utilização da fonte deve ser validada fora desta função.
    """
    if not isinstance(url,str) or not url:return result("clarify",message="Que técnica pretendes consultar?")
    row=con.execute("SELECT title,quality_status,safety_status,payload FROM techniques WHERE url=?",(url,)).fetchone()
    if not row:return result("unavailable",message="Não tenho essa técnica confirmada.")
    title,quality,safety,raw=row
    if quality!="approved" or safety!="approved":
        return result("unavailable",message="Ainda não tenho instruções validadas para essa técnica.")
    r=json.loads(raw);steps=r.get("steps")
    if not isinstance(steps,list) or not steps or not all(isinstance(s,str) and s.strip() for s in steps):
        return result("unavailable",message="Não tenho instruções confirmadas para essa técnica.")
    return result("ok",title=title,source=url,steps=steps)

def substitution(recipe,ingredient_id,approved_records=()):
    """D: só devolver alternativas com evidência aprovada explícita.
    Não inferir equivalência, propor rácios ou garantir ausência de alergénios.
    approved_records é uma coleção curada; ainda não existe ligação a dados reais.
    """
    catalog=ingredient_catalog(recipe)
    matches=[x for x in catalog if type(ingredient_id) is int and x["id"]==ingredient_id]
    if len(matches)!=1:return result("clarify",message="Que ingrediente pretendes substituir?")
    x=matches[0]
    if x["pending"]:return result("unavailable",message="O ingrediente precisa de confirmação.")
    # Registos específicos da receita, não regras gerais de substituição.
    # O adaptador futuro deve fornecer identidade de receita verificada.
    identity=recipe.get("verified_recipe_id")
    alternatives=[{"text":r["text"],"source":r["source"]} for r in approved_records
        if identity and r.get("recipe_id")==identity and r.get("ingredient_id")==ingredient_id
        and r.get("quality_status")=="approved" and r.get("safety_status")=="approved"
        and isinstance(r.get("text"),str) and r["text"].strip()
        and isinstance(r.get("source"),str) and r["source"].strip()]
    if not alternatives:return result("unavailable",message="Não tenho uma substituição confirmada para esse ingrediente.")
    return result("ok",alternatives=alternatives)

def inventory(db):
    """Apenas agregados sobre cobertura das fontes, sem exportar receitas."""
    counts=Counter()
    with closing(sqlite3.connect(Path(db).resolve().as_uri()+"?mode=ro",uri=True)) as con:
        for raw, in con.execute("SELECT payload FROM recipes"):
            r=json.loads(raw);counts["recipes"]+=1
            if ingredient_catalog(r):counts["L_ingredients"]+=1
            if step(r,1)["status"]=="ok":counts["E_steps"]+=1
            t=times(r)
            if t["status"]=="ok":
                counts["G_any_time"]+=1
                for k in t["minutes"]:counts["G_"+k]+=1
            if temperatures(r)["status"]=="ok":counts["H_explicit_mentions"]+=1
        counts["F_techniques"]=con.execute("SELECT count(*) FROM techniques").fetchone()[0]
        counts["F_approved_quality_and_safety"]=con.execute("SELECT count(*) FROM techniques WHERE quality_status='approved' AND safety_status='approved'").fetchone()[0]
        counts["D_verified_records_connected"]=0
    return dict(counts)

def self_test():
    r=dict(ingredients=["400 g de batata","2 ovos"],servings=4,steps=["Aquece o forno a 180 °C.","Mistura os ingredientes."],prep_minutes=10,cook_minutes=20,total_minutes=None,verified_recipe_id="fixture")
    assert quantity(r,0)["text"]=="400 g de batata"
    assert quantity(r,0,Fraction(2))["text"]=="800 g de batata"
    assert quantity(r,1,Fraction(2))["text"]=="4 ovos"
    assert quantity(r,99)["status"]=="clarify"
    assert quantity(r,0,Fraction(-1))["status"]=="clarify"
    assert step(r,1)["index"]==1 and step(r,2)["total"]==2
    assert step(r,3)["status"]=="clarify" and step({},1)["status"]=="unavailable"
    assert times(r)["minutes"]=={"prep":10,"cook":20}
    assert times(r,"total")["status"]=="unavailable"
    assert temperatures(r)["evidence"][0]["mentions"]==["180 °C"]
    assert temperatures(r,2)["status"]=="unavailable"
    assert substitution(r,0)["status"]=="unavailable"
    assert substitution(r,0,[dict(recipe_id="other",ingredient_id=0,quality_status="approved",safety_status="approved",text="Exemplo fictício",source="fixture")])["status"]=="unavailable"
    record=dict(recipe_id="fixture",ingredient_id=0,quality_status="approved",safety_status="approved",text="Exemplo fictício de interface",source="fixture")
    assert substitution(r,0,[record])["status"]=="ok"
    with closing(sqlite3.connect(":memory:")) as con:
        con.execute("CREATE TABLE techniques(url,title,quality_status,safety_status,payload)")
        con.execute("INSERT INTO techniques VALUES(?,?,?,?,?)",("fixture","Técnica fictícia","approved","pending",json.dumps({"steps":["Etapa fictícia."]})))
        assert technique(con,"fixture")["status"]=="unavailable"
        con.execute("UPDATE techniques SET safety_status='approved'")
        assert technique(con,"fixture")["status"]=="ok"
    print("[OK] Testes de contrato L/E/G/H/F/D (fixtures; não inferência do modelo)",flush=True)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--self-test",action="store_true")
    p.add_argument("--inventory",action="store_true")
    p.add_argument("--db",default="dados/culinaria/culinaria.sqlite")
    p.add_argument("--out",default="relatorios_locais/competencias_m6b_v1/inventario.json")
    a=p.parse_args()
    if not (a.self_test or a.inventory):p.error("Seleciona --self-test ou --inventory")
    if a.self_test:self_test()
    if a.inventory:
        data=inventory(a.db);out=Path(a.out);out.parent.mkdir(parents=True,exist_ok=True)
        out.write_text(json.dumps(data,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
        print(json.dumps(data,ensure_ascii=False,indent=2))
if __name__=="__main__":main()
