"""Experiência C3: cálculo conservador com índice de ingredientes.
Não altera os ficheiros congelados V3. Executar primeiro --self-test.
"""
import re
from fractions import Fraction
import tools_c1 as tools
import ingredientes_normalizados as ix

original_falta = tools.falta
REFUSAL = "Não foi possível confirmar uma quantidade comparável para esse ingrediente."
AMBIGUOUS = "É necessário esclarecer a quantidade desse ingrediente."
MEASURES = r"colher(?:es)?|chávenas?|cháv\.|copos?|embalage(?:m|ns)|emb\.|latas?|pitadas?|ramos?|dentes?|fatias?|folhas?|frascos?|saquetas?|molhos?|postas?|pedaços?|gotas?|cm"
FACTORS = {"kg":1000,"g":1,"mg":Fraction(1,1000),"l":1000,"dl":100,"cl":10,"ml":1}

def falta(r, param):
    m = re.fullmatch(r"Tenho ("+tools.NUM+r") (.+)\.", tools.normalizar(param))
    if not r or not m:
        return original_falta(r,param)
    try:
        available = tools.numero(m[1])
    except (ValueError, ZeroDivisionError):
        return REFUSAL
    tail = ix.key(m[2])
    u = re.fullmatch(r"("+ix.UNITS+r")\s+(?:de\s+)?(.+)",tail)
    unit, name = (u[1],u[2]) if u else (None,re.sub(r"^(?:unidades?|unid\.)\s+(?:de\s+)?","",tail))
    catalog = ix.index_recipe(r)
    matches = [item for item in catalog if name in item["aliases"]]
    if len(matches) != 1:
        return AMBIGUOUS if matches else REFUSAL
    item = matches[0]
    if item["pending"] or not item["quantity"] or available < 0:
        return REFUSAL
    # Pending lines may have a nonstandard quantity prefix; preserve caution.
    for other in catalog:
        if other["index"] != item["index"] and other["pending"] and name in ix.key(other["original"]):
            return AMBIGUOUS
    # An unquantified duplicate with a trailing qualifier must not be ignored.
    for other in catalog:
        if other["index"] != item["index"] and not other["quantity"] and name in ix.key(other["original"]):
            return AMBIGUOUS
    if re.search(r"\+|\(\s*\d",tools.normalizar(item["original"])):
        return REFUSAL
    source_unit = item["unit"]
    if unit is None:
        if source_unit is not None or not re.fullmatch(r"\d+",item["quantity"]) or available.denominator != 1:
            return REFUSAL
        if re.match(r"(?:"+MEASURES+r")\b",item["name"]) or re.search(r"[^\w\s-]",item["name"]):
            return REFUSAL
        # Reject numeric modifiers and compound measures.
        if re.search(r"\d",item["name"]):
            return REFUSAL
        delta = Fraction(item["quantity"]) - available
        suffix = " " + item["name"]
    else:
        if source_unit not in FACTORS or (unit in {"g","kg","mg"}) != (source_unit in {"g","kg","mg"}):
            return REFUSAL
        if tools.ajustar_linha(item["original"],Fraction(1)) is None:
            return REFUSAL
        delta = Fraction(item["quantity"])*FACTORS[source_unit] - available*FACTORS[unit]
        suffix = (" g de " if unit in {"g","kg","mg"} else " ml de ") + item["name"]
    return "A quantidade disponível é suficiente." if delta <= 0 else "Quantidade em falta: "+tools.formatar(delta)+suffix+"."

def self_test():
    r={"ingredients":["4 maçãs","300 g cebola","200 g cebola roxa"]}
    for p,expected in [
        ("Tenho 2 maçãs.","Quantidade em falta: 2 maçãs."),
        ("Tenho 4 maçãs.","A quantidade disponível é suficiente."),
        ("Tenho 8 maçãs.","A quantidade disponível é suficiente."),
        ("Tenho 100 g de cebola.","Quantidade em falta: 200 g de cebola."),
        ("Tenho 100 g de cebola roxa.","Quantidade em falta: 100 g de cebola roxa."),
        ("Tenho 100 ml de cebola.",REFUSAL),
        ("Tenho 2 peras.",REFUSAL),
    ]:
        assert falta(r,p)==expected,(p,falta(r,p),expected)
    assert falta({"ingredients":["200 g farinha","300 g farinha"]},"Tenho 100 g de farinha.")==AMBIGUOUS
    assert falta({"ingredients":["2 colheres de sopa de sal"]},"Tenho 1 colheres de sopa de sal.")==REFUSAL
    print("[OK] Controlos C3")

if __name__=="__main__":
    self_test()
    import experimentar_c_massivo_v2 as experiment
    tools.falta = falta
    experiment.main()
