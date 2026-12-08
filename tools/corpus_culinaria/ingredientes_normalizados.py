"""Índice local de ingredientes: aliases conservadores, fonte intacta.
Sem dependências externas; não infere substituições nem converte massa em volume.
"""
import re
import unicodedata
import tools_c1 as tools

UNITS=r"kg|mg|g|ml|dl|cl|l"
BRANDS=("go active pingo doce","pingo doce")
ALIASES={
    "cebola em cubos congelada":("cebola","cebola congelada","cebola em cubos"),
    "milho cozido em conserva":("milho","milho em conserva","milho cozido"),
    "clara de ovo":("claras de ovo","clara de ovos","claras de ovos"),
    "marmelo":("marmelos",),
    "marmelos":("marmelo",),
    "ovo":("ovos",),
    "ovos":("ovo",),
}
def key(s):
    return " ".join(unicodedata.normalize("NFKC",s).casefold().split())

def name_aliases(name):
    name=key(name)
    base=name
    brand=None
    for b in BRANDS:
        if base.endswith(" "+b):
            base=base[:-len(b)-1].strip()
            brand=b
            break
    aliases={name,base,*ALIASES.get(base,())}
    return sorted(aliases),base,brand

def index_recipe(recipe):
    result=[]
    for i,e in enumerate(recipe.get("ingredient_entries") or [{"text":t,"kind":"ingredient"} for t in recipe.get("ingredients",[])]):
        if e.get("kind") in {"section","equipment","extraction_artifact","duplicate_heading_candidate"}:continue
        original=e["text"]
        q=tools.quantidade(original)
        if q:
            tail=q[1]
        else:
            tail=re.sub(r"\s+(?:quanto baste|a gosto)$","",original,flags=re.I)
        m=re.fullmatch(r"("+UNITS+r")\s+(?:de\s+)?(.+)",tail,re.I)
        if m:
            unit=m[1].casefold();name=m[2]
        else:
            unit=None;name=re.sub(r"^(?:unidades?|unid\.)\s+(?:de\s+)?","",tail,flags=re.I)
        aliases,base,brand=name_aliases(name)
        result.append(dict(index=i,original=original,name=key(name),base=base,brand=brand,
                           aliases=aliases,unit=unit,quantity=str(q[0]) if q else None,
                           pending=tools.pendente(e)))
    return result

def resolve_mass_volume(question, parameter, recipe):
    """Return canonical parameter only when the original question proves it.
    None means no safe resolution; caller retains old conservative guard.
    An ambiguous match must never be silently resolved.
    """
    q=key(tools.normalizar(question))
    p=re.fullmatch(r"Tenho ("+tools.NUM+r") ("+UNITS+r")\s+(?:de\s+)?(.+)\.",tools.normalizar(parameter),re.I)
    if not p:return None
    nums=re.findall(tools.NUM,q)
    if len(nums)!=1 or re.search(r"[-−+]\s*\d",q):return None
    try:
        if tools.numero(nums[0])!=tools.numero(p[1]):return None
    except (ValueError,ZeroDivisionError):return None
    # Match the ingredient explicitly after the available quantity and unit.
    # Require the phrase to end at punctuation or an allowed conversational suffix.
    prefix=r"(?<![\w.,/])"+re.escape(nums[0])+r"\s+"+re.escape(p[2].casefold())+r"\s+(?:de\s+)?"
    end=r"(?=\s*(?:[.?!,;]|$)|\s+(?:em casa|no armário|na despensa|no frigorífico|chega|chegam|é suficiente|dá para|consigo fazer|para esta receita|para isto)\b)"
    catalog=index_recipe(recipe)
    matches=[]
    for item in catalog:
        if any(re.search(prefix+re.escape(a)+end,q) for a in item["aliases"] if a):
            matches.append(item)
    if len(matches)!=1:return None
    item=matches[0]
    if item["pending"] or not item["unit"] or not item["quantity"]:return None
    # Check the model's ingredient independently. Allow a corrupted/truncated
    # generation only when the original question names the exact full source
    # ingredient, or a known alias, unambiguously. Never allow a conflicting
    # recognized ingredient from the same recipe.
    generated=key(p[3])
    others=[x for x in catalog if x["index"]!=item["index"]]
    if any(generated in x["aliases"] for x in others):return None
    return "Tenho "+p[1]+" "+p[2].casefold()+" de "+item["name"]+"."

def self_test():
    r={"ingredients":["100 g marmelo","100 g clara de ovo Go Active Pingo Doce","200 g cebola em cubos congelada Pingo Doce","150 g milho cozido em conserva Pingo Doce"]}
    cases=[
        ("plural", "Tenho 50 g de marmelo. Chega?", "Tenho 50 g de marmelos.", "Tenho 50 g de marmelo."),
        ("marca", "Tenho 50 g de clara de ovo. Chega?", "Tenho 50 g de clara de ovo.", "Tenho 50 g de clara de ovo go active pingo doce."),
        ("cebola", "Tenho 100 g de cebola. Chega?", "Tenho 100 g de cebola.", "Tenho 100 g de cebola em cubos congelada pingo doce."),
        ("nome corrompido", "Tenho 75 g de milho cozido em conserva pingo doce. Chega?", "Tenho 75 g de milho cozido em conserva queijo cozido.", "Tenho 75 g de milho cozido em conserva pingo doce."),
        ("quantidade alterada", "Tenho 50 g de marmelo.", "Tenho 500 g de marmelo.", None),
        ("unidade alterada", "Tenho 50 ml de marmelo.", "Tenho 50 g de marmelo.", None),
        ("ingrediente conflitante", "Tenho 50 g de marmelo.", "Tenho 50 g de cebola.", None),
        ("qualificador desconhecido", "Tenho 50 g de cebola frita.", "Tenho 50 g de cebola.", None),
        ("ambiguidade", "Tenho 50 g de cebola.", "Tenho 50 g de cebola.", None),
    ]
    for label,q,p,want in cases:
        recipe={"ingredients":r["ingredients"]+["100 g cebola"]} if label=="ambiguidade" else r
        got=resolve_mass_volume(q,p,recipe)
        print("[OK]" if got==want else "[FALHOU]",label,repr(got),flush=True)
        assert got==want,(label,got,want)
    print("Normalização:",len(cases),"/",len(cases),flush=True)

if __name__=="__main__":self_test()
