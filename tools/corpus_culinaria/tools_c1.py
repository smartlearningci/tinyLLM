"""C1: tools de consulta e cálculo, sem dependências externas."""
import json
import sqlite3
import re
from fractions import Fraction
from pathlib import Path
from contextlib import closing

def receita(url, db="dados/culinaria/culinaria.sqlite"):
    with closing(sqlite3.connect(Path(db).resolve().as_uri()+"?mode=ro", uri=True)) as con:
        row=con.execute("SELECT payload FROM recipes WHERE url=?", (url,)).fetchone()
    return json.loads(row[0]) if row else None

def pendente(e):
    return e.get("c1_quantity_review")=="pending" or e.get("review_decision")=="unknown" or e.get("kind") in {"duplicate_heading_candidate","uncertain","missing_numeric","quantity_at_end","unspecified","recipe_reference"}

def ingredientes(r):
    if not r or not r.get("ingredients"):
        return "Não existe informação sobre os ingredientes."
    entries=r.get("ingredient_entries", [])
    if not entries:
        return "\n".join(corrigir_unidade(t) for t in r["ingredients"])
    return "\n".join((e["text"]+" (quantidade por confirmar)" if pendente(e) else corrigir_unidade(e["text"])) for e in entries if e["kind"] not in
                     {"equipment","extraction_artifact","duplicate_heading_candidate"})

def fallback(intent):
    return {"OUT_OF_DOMAIN":"A pergunta está fora do âmbito da preparação da receita.",
            "UNSUPPORTED":"Esta funcionalidade ainda não está disponível.",
            "UNCLEAR":"É necessário esclarecer a pergunta."}.get(intent,"É necessário esclarecer a pergunta.")

FRACOES={"½":"1/2","¼":"1/4","¾":"3/4","⅓":"1/3","⅔":"2/3","⅛":"1/8","⅜":"3/8","⅝":"5/8","⅞":"7/8","⅕":"1/5","⅖":"2/5","⅗":"3/5","⅘":"4/5","⅙":"1/6","⅚":"5/6"}
# Regras de correção aprovadas pelo utilizador; não alteram a fonte.
def embalagem_explicita(t):
    # Uma embalagem: peso total e peso por embalagem coincidem.
    m=re.fullmatch(r"1\s+(?:emb\.|embalagem)\s*\(\s*(\d+(?:[.,]\d+)?)\s*(kg|g|ml|dl|cl|l)\s*\)\s+(.+)",t.strip(),re.I)
    if m:
        return "1 embalagem de "+m[1]+" "+m[2]+" de "+m[3]
    return t

def corrigir_unidade(t):
    t=embalagem_explicita(t)
    if re.match(r"^sobras de\s+",t.strip(),re.I) and not re.search(r"\d|quanto baste|a gosto",t,re.I):
        return t.strip()+" quanto baste"
    m=re.fullmatch(r"([1-9]\d*)\s+(sal|azeite(?: virgem extra)?|açúcar mascavado|mostarda|colorau|mel|vinagre(?: balsâmico| de sidra| de framboesa)?|açúcar(?: em pó)?|manteiga(?: \(para untar\)| para untar)?|sementes(?: de [\wçãéêóú -]+)?|farinha|pimentão[- ]doce|caril(?: em pó)?|orégãos?(?: secos?)?|açafrão-da-índia|curcuma|cúrcuma|paprika|mostarda em grão|alho em pó|fermento em pó|canela em pó|tomilho(?: seco)?)(?:\s+Pingo Doce)?",t.strip(),re.I)
    if not m:
        return t
    n,nome=m.groups()
    colher="colher" if n=="1" else "colheres"
    tipo="sopa" if nome.casefold() in {"azeite","mel","vinagre","açúcar","manteiga","farinha"} or nome.casefold().startswith(("sementes","azeite","vinagre","açúcar em pó","manteiga")) else "chá"
    return f"{n} {colher} de {tipo} de {nome}"

def normalizar(t):
    t=t.replace("⁄","/")
    for char,valor in FRACOES.items():
        t=re.sub(r"(?<=\d)"+char," "+valor,t)
        t=t.replace(char,valor)
    return re.sub(r"(?<=\d)(?=(?:kg|mg|g|ml|dl|cl|l)\b)"," ",t,flags=re.I)

NUM=r"(?:\d+\s+\d+/\d+|\d+/\d+|\d+(?:[.,]\d+)?)"
def numero(s):
    partes=s.replace(",",".").split()
    return sum((Fraction(p) for p in partes),Fraction(0))

def quantidade(text):
    m=re.fullmatch(r"("+NUM+r")\s+(.+)",normalizar(corrigir_unidade(text.strip())))
    if not m:
        return None
    try:
        n=numero(m[1])
        if n<=0 or re.match(r"^(?:\d|a\s+\d|[-–+]|e mei[oa])",m[2]):
            return None
        return n,m[2]
    except (ValueError,ZeroDivisionError):
        return None

def formatar(n):
    if n.denominator==1:
        return str(n.numerator)
    d=n.denominator
    while d%2==0:
        d//=2
    while d%5==0:
        d//=5
    if d!=1:
        return str(n)
    from decimal import Decimal, localcontext
    with localcontext() as ctx:
        ctx.prec=len(str(abs(n.numerator)))+len(str(n.denominator))+10
        return format(Decimal(n.numerator)/Decimal(n.denominator),"f").replace(".",",")

def ajustar_linha(t,fator):
    t=normalizar(corrigir_unidade(t))
    pacote=re.fullmatch(r"("+NUM+r")\s+embalage(?:m|ns) de ("+NUM+r")\s*(kg|g|ml|dl|cl|l) de (.+)",t,re.I)
    if pacote:
        n=numero(pacote[1])*fator
        if n<=0 or numero(pacote[2])<=0: return None
        return formatar(n)+" "+("embalagem" if n==1 else "embalagens")+" de "+pacote[2]+" "+pacote[3]+" de "+pacote[4]
    t=re.sub(r"^(\d+)\s+e\s+(\d+/\d+)\s+",r"\1 \2 ",t)
    t=re.sub(r"^("+NUM+r")\s+tsp\s+salt$",r"\1 colher de chá de sal",t,flags=re.I)
    t=re.sub(r"\s*\(\s*\+\s*("+NUM+r"\s+(?:kg|g|ml|dl|cl|l|colher(?:es)? de (?:sopa|chá|café|sobremesa)|cháv\.|chav\.))\s*\)",r" + \1",t,flags=re.I)
    t=re.sub(r"\bc\.\s*(?:de\s+)?(sopa|chá|café|sobremesa)\b",r"colher de \1",t)
    t=re.sub(r"\bchav\.", "cháv.",t)
    t=re.sub(r"(?<=\d),\s+(?=\d)",",",t)
    ovos=re.fullmatch(r"("+NUM+r")\s+(unidades?\s+ovos?(?:\s+(?:XL|L|M|S))?)\s*\(("+NUM+r")\s+(gemas?|claras?|ovos?(?: inteiros?)?)\s*(\+|e)\s*("+NUM+r")\s+(gemas?|claras?|ovos?(?: inteiros?)?)\)",t,re.I)
    if ovos:
        a,b,c=numero(ovos[1]),numero(ovos[3]),numero(ovos[6])
        if min(a,b,c)<=0 or max(b,c)>a: return None
        return formatar(a*fator)+" "+ovos[2]+" ("+formatar(b*fator)+" "+ovos[4]+" "+ovos[5]+" "+formatar(c*fator)+" "+ovos[7]+")"
    t=re.sub(r"^(\d+)\s*[x×]\s*("+NUM+r")\s*(kg|g|ml|dl|cl|l)\s+(.+)$",r"\1 unidades (\2 \3 cada) \4",t,flags=re.I)
    t=re.sub(r"^("+NUM+r")\s+(?:a|ou)\s+("+NUM+r")\s+",r"\1-\2 ",t)
    t=re.sub(r"^(\d+),\s+(?=g\s)",r"\1 ",t)
    t=re.sub(r"(?<=\s)unid\s+", "unidade ",t,flags=re.I)
    cada=re.fullmatch(r"("+NUM+r")\s+(unidades?|latas?|postas?|fatias?|emb\.)\s*\(("+NUM+r")\s*(kg|g|ml|dl|cl|l)\s+cada\)\s+(.+)",t,re.I)
    if cada:
        n=numero(cada[1])*fator
        if n<=0: return None
        return formatar(n)+" "+cada[2]+" ("+cada[3]+" "+cada[4]+" cada) "+cada[5]
    if re.search(r"quanto baste|a gosto",t,re.I):
        return t
    # Somar apenas parcelas numéricas que partilham a mesma unidade.
    m_soma=re.fullmatch(r"("+NUM+r")\s*\+\s*("+NUM+r")\s+([^+]+)",t)
    if m_soma:
        return ajustar_linha(formatar(numero(m_soma[1])+numero(m_soma[2]))+" "+m_soma[3],fator)
    # Preservar parcelas com unidades explícitas e distintas.
    m_parcelas=re.fullmatch(r"("+NUM+r")\s+(colher(?:es)? de (?:sopa|chá|café|sobremesa)|cháv\.|chávenas?|kg|g|ml|dl|cl|l)\s*\+\s*(.+)",t,re.I)
    if m_parcelas:
        segunda=ajustar_linha(m_parcelas[3],fator)
        if segunda is None:
            return None
        return formatar(numero(m_parcelas[1])*fator)+" "+m_parcelas[2]+" + "+segunda
    # Várias embalagens sem indicação de peso individual: preservar ambiguidade.
    if re.match(r"^"+NUM+r"\s+(?:emb\.|embalage(?:m|ns))\s*\(\s*\d",t,re.I):
        return None
    # Usar a medida principal, sem interpretar a medida secundária.
    t=re.sub(r"^("+NUM+r"\s+(?:unidades?|unid\.|emb\.|embalage(?:m|ns)|latas?|frascos?|molhos?|cabeças?|postas?|nacos?|lombos?|ramos?|fatias?|saquetas?|cháv\.|chávenas?|colher(?:es)? de (?:sopa|chá|café|sobremesa)|kg|g|ml|dl|cl|l))\s*\(\s*"+NUM+r"\s*(?:kg|g|ml|dl|cl|l|unidades?|unid\.|uni\.|emb\.|latas?|postas?|nacos?|lombos?|fatias?)\s*(?:escorrido)?\s*\)(?=\s+\S)",r"\1",t,flags=re.I)
    m=re.fullmatch(r"(±\s*|aproximadamente\s+)?("+NUM+r")(?:\s*[-–]\s*("+NUM+r"))?\s+(.+)",t,re.I)
    if not m:
        return None
    a,b=numero(m[2]),numero(m[3]) if m[3] else None
    resto=m[4]
    if a<=0 or (b is not None and b<a) or re.match(r"^(?:\d|[-–+]|a\s+\d|e mei[oa])",resto) or re.search(r"\+\s*\d",resto):
        return None
    # Parenthetical quantities may describe package size or total weight.
    # Do not infer which meaning is intended.
    if re.search(r"\(\s*\d",resto) and not re.fullmatch(r"[^()]+\(\s*"+NUM+r"\s*(?:cm\s+de\s+altura|(?:kg|g|ml|dl|cl|l)\s+cada\s+um[a]?)\s*\)",resto,re.I):
        return None
    # Require explicit units or a small set of unambiguous count nouns.
    if not re.match(r"^(?:kg|mg|g|ml|dl|cl|l|unid\.|unidades?|colher(?:es)?|cháv\.|chávenas?|emb\.|embalage(?:m|ns)|dentes?|folhas?|ramos?|molhos?|latas?|frascos?|saquetas?|copos?|vagem|vagens|fatias?|hastes?|rodelas?|grãos|grão|cubos?|pétalas?|tiras?|talos?|cabeças?|flores|flor|bolas?|pés|pé|garrafas?|cápsulas?|porções|porção|postas?|nacos?|cálices?|gotas?|bagos?|bagas?|conchas?|gemas?|tabletes?|pedaços?|filetes?|bifes?|bananas?|kiwis?|placas?|claras?|lombos?|quadrados?|litros?|cm|ovos?|cebolas?|limões|limão)\b|^(?:unid\.|emb\.|cháv\.)\s",resto,re.I):
        return None
    prefixo="aproximadamente " if m[1] else ""
    return prefixo+formatar(a*fator)+("-"+formatar(b*fator) if b is not None else "")+" "+resto

def escala(r, extraido):
    if not r:
        return "Não existe informação sobre a receita."
    try:
        if extraido=="Dobro da receita":
            fator=Fraction(2)
        elif extraido=="Metade da receita":
            fator=Fraction(1,2)
        else:
            # Aceitar o singular natural e preservar compatibilidade com o formato anterior.
            m=re.fullmatch(r"(\d+) pessoas","1 pessoas" if extraido=="1 pessoa" else extraido)
            if not m or not re.fullmatch(r"[1-9]\d*",str(r.get("servings",""))):
                return "Não foi possível confirmar o número de doses."
            fator=Fraction(int(m[1]),int(r["servings"]))
        if fator<=0:
            return "O número de doses deve ser positivo."
        linhas=[]
        pendentes=[]
        ajustadas=0
        for e in r.get("ingredient_entries") or [{"text":x,"kind":"ingredient"} for x in r["ingredients"]]:
            t=corrigir_unidade(e["text"])
            if e["kind"] in {"equipment","extraction_artifact"}:
                continue
            if e["kind"]=="section":
                linhas.append(t)
                continue
            if pendente(e):
                pendentes.append(e["text"])
                linhas.append(e["text"]+" (quantidade original; por confirmar, não ajustada)")
                continue
            if re.search(r"quanto baste|a gosto",t,re.I):
                linhas.append(t)
                continue
            try:
                ajustada=ajustar_linha(t,fator)
            except (ValueError,ZeroDivisionError):
                ajustada=None
            if ajustada is None:
                pendentes.append(e["text"])
                linhas.append(e["text"]+" (quantidade original; por confirmar, não ajustada)")
                continue
            linhas.append(ajustada)
            ajustadas+=1
        if pendentes:
            aviso="Ajuste parcial: confirma as quantidades assinaladas antes de preparar a receita." if ajustadas else "Não foi possível ajustar as quantidades numéricas; confirma os valores assinalados."
            return aviso+"\n"+"\n".join(linhas)
        return "\n".join(linhas) or "Não existem ingredientes disponíveis."
    except (ValueError,ZeroDivisionError,KeyError):
        return "Não foi possível ajustar as quantidades."

def falta(r, extraido):
    # Contrato controlado: Tenho 2 ovos. / Tenho 100 g de açúcar.
    m=re.fullmatch(r"Tenho ("+NUM+r") (.+)\.",normalizar(extraido))
    if not r or not m:
        return "É necessário confirmar o ingrediente e a quantidade disponível."
    try:
        disponivel=numero(m[1])
    except (ValueError,ZeroDivisionError):
        return "É necessário confirmar a quantidade disponível."
    def separar(s):
        m=re.fullmatch(r"(kg|g|mg|l|dl|cl|ml)\s+(?:de\s+)?(.+)",s.casefold())
        if m:
            u,n=m.groups()
            f={"kg":1000,"g":1,"mg":Fraction(1,1000),"l":1000,"dl":100,"cl":10,"ml":1}[u]
            return ("massa" if u in {"kg","g","mg"} else "volume",f,n)
        return ("unidade",1,re.sub(r"^(?:unidades?|unid\.)\s+(?:de\s+)?","",s.casefold()))
    tipo,f,nome=separar(m[2])
    candidatos=[]
    for e in r.get("ingredient_entries") or [{"text":t,"kind":"ingredient"} for t in r.get("ingredients",[])]:
        if pendente(e) or e.get("kind") in {"section","equipment","extraction_artifact"}:
            continue
        t=e["text"]
        q=quantidade(t)
        if q and not re.search(r"\+|\(\s*\d",normalizar(t)) and ajustar_linha(t,Fraction(1)) is not None:
            tp,fp,np=separar(q[1])
            if np==nome:
                candidatos.append((tp,q[0]*fp))
    if len(candidatos)!=1 or candidatos[0][0]!=tipo:
        return "Não foi possível confirmar uma quantidade comparável para esse ingrediente."
    # Não somar ocorrências repetidas ou ignorar entradas sem quantidade.
    if any(pendente(e) and nome in e["text"].casefold() for e in r.get("ingredient_entries",[])) or sum(nome in t.casefold() for t in r.get("ingredients",[]))!=1:
        return "É necessário esclarecer a quantidade desse ingrediente."
    delta=candidatos[0][1]-disponivel*f
    if delta<=0:
        return "A quantidade disponível é suficiente."
    unidade={"massa":" g de ","volume":" ml de ","unidade":" "}[tipo]
    return "Quantidade em falta: "+formatar(delta)+unidade+nome+"."

def executar(intent,r=None,pergunta="",extrair=None):
    if intent=="INGREDIENTS":
        return ingredientes(r)
    if intent in {"SCALE_QUANTITIES","MISSING_QUANTITY"}:
        if extrair is None:
            return "É necessário extrair os parâmetros da pergunta."
        instrucao=("Extrai apenas o número pretendido de pessoas, ou Dobro da receita, ou Metade da receita. Usa algarismos."
                   if intent=="SCALE_QUANTITIES" else
                   "Extrai apenas a quantidade disponível e o ingrediente. Usa a frase Tenho 2 ovos. com algarismos e unidade quando aplicável. Se não souberes, diz Quantidade desconhecida.")
        resultado=extrair(instrucao,pergunta)
        if not isinstance(resultado,str):
            return fallback("UNCLEAR")
        return (escala if intent=="SCALE_QUANTITIES" else falta)(r,resultado.strip())
    return fallback(intent)
