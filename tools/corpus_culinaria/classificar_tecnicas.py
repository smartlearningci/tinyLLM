import json
import re
from collections import Counter
from pathlib import Path

folder = Path("dados/culinaria/tecnicas_v1")
equipment = set("""tábua de corte|colher|faca de cozinha|papel vegetal|tabuleiro de forno|garfo|varinha mágica|frigideira|taça larga|faca afiada|tacho com tampa|prato|pano de cozinha|frigideira antiaderente|grelhador|taça grande|chef express|fio de cozinha|colher ou espátula|travessa|batedeira|colher de pau|taças|pilão|pincel de cozinha|pincel|copo|ralador|assadeira|coador|frasco e tampa|pinça de cozinha|vara de arames|jarro de servir|colher comprida|frascos esterilizados|raspador de citrinos|processador de alimentos|tabuleiros|taças ou copos para servir|embalagens com tampa|robot de cozinha (pode substituir por um ralador de queijo)|tabuleiro ou base de pizza|tábua firme|colher de chá|panela grande|escorregor|temporizador|taça de vidro temperado (bem seca)|termómetro|máquina de café pingo doce|faca bem afiada|frascos com tampa|esponja|pinça|forno|forma de chaminé|polvilhador|prato de servir|tábua limpa|picador de gelo|palhinhas curtas|rolo de massa|espremedor|raspador|concha da sopa|frigideira anti-aderente ou frigideira de crepes|chef express ou robot de cozinha|espetos de madeira|colher de sopa|liquidificadora|recipiente de vidro|frasco de vidro com tampa|rolo da massa|processador ou robot de cozinha|frasco com tampa|batedor de varas|saco de pasteleiro|frascos de vidro com tampa|papel de cozinha|saladeira|taças ou copos|rolo de cozinha|frigideira de forno (ou frigideira antiaderente e tabuleiro de forno)|folha de alumínio|papel vegetal de cozinha|travessa pequena de forno|palitos|faca pequena|pano|papel absorvente|colher com coador|frasco|pano fino|funil|frasco de vidro|grelha de arrefecimento|1 unid. saco hermético""".split("|"))
foods = set("""água|frutas|manteiga|azeite|cebola|abóbora|bolo|frango inteiro|bacalhau|amêijoas ou mexilhões|sal|laranja|pimentos|romã|peixe|natas|leite condensado|açúcar|folha de gelatina|carne|temperos|água corrente|tomate|limão|gelo|alho|legumes cortados em juliana|batata palha|ovo|salsa picada""".split("|"))
headings = {"utensílios de cozinha","utensílos de cozinha","utensílios","outros ingredientes","vai precisar de","crumble","base de frutos silvestres"}
nonfood = {"detergente para a louça","pastilhas de descalcificação flama","tintas (aguarelas, guaches...)","marcadores","folhas de jornal ou lençol velho","agulha grossa","pincéis","cesta","bases altas"}
counts = Counter()
review = []
def classify(m):
    k=m["text"].casefold().strip().rstrip(":")
    if not k:
        return "empty"
    if k in headings or re.match(r"^(para (?:o|a|os|as) |ingredientes para |para \\d+ pessoas)",k):
        return "heading"
    if k in nonfood:
        return "nonfood_material"
    if k in equipment or m["kind"]=="equipment":
        return "equipment"
    if k in foods:
        return "ingredient"
    # Quantity alone is not proof of food: keep numeric candidates reviewable.
    if re.match(r"^(?:[0-9¼½¾⅓⅔]|q\\.b\\.|a gosto)",k) or re.search(r"\\b(?:q\\.?b\\.?|\\d+(?:/\\d+)?|½)$",k):
        return "ingredient_candidate"
    return "unclassified"

with (folder/"tecnicas_classificadas.jsonl").open("w",encoding="utf-8") as out:
    for line in (folder/"tecnicas.jsonl").read_text(encoding="utf-8").splitlines():
        r=json.loads(line)
        counts["techniques"]+=1
        pending=False
        for i,m in enumerate(r["materials"]):
            old=m["kind"]
            m["previous_kind"]=old
            m["kind"]=classify(m)
            counts[m["kind"]]+=1
            if m["kind"] in {"ingredient_candidate","unclassified","empty","nonfood_material"}:
                review.append(dict(url=r["url"],title=r["title"],index=i,text=m["text"],kind=m["kind"]))
                pending=True
        r["status"]="review" if pending else "classified"
        counts[r["status"]]+=1
        out.write(json.dumps(r,ensure_ascii=False)+"\n")
(folder/"revisao_classificacao.json").write_text(json.dumps(review,ensure_ascii=False,indent=2),encoding="utf-8")
(folder/"relatorio_classificacao.json").write_text(json.dumps(dict(counts),ensure_ascii=False,indent=2),encoding="utf-8")
print(json.dumps(dict(counts),ensure_ascii=False,indent=2))
