"""Audita aliases de todas as receitas sem alterar o SQLite nem publicar dados."""
import argparse
import hashlib
import json
import sqlite3
from pathlib import Path
from contextlib import closing
from collections import Counter, defaultdict
from ingredientes_normalizados import index_recipe, self_test

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--db",default="dados/culinaria/culinaria.sqlite")
    p.add_argument("--out",default="relatorios_locais/ingredientes_normalizados_v1")
    a=p.parse_args()
    self_test()
    db=Path(a.db).resolve()
    if not db.is_file():raise SystemExit("Base de dados inexistente.")
    root=Path(a.out);root.mkdir(parents=True,exist_ok=True)
    stats=Counter();names=Counter();aliases=Counter()
    digest=hashlib.sha256(db.read_bytes()).hexdigest()
    print("[CONTROLO] SQLite (só leitura):",db,"| SHA256:",digest,flush=True)
    with closing(sqlite3.connect(db.as_uri()+"?mode=ro",uri=True)) as con, (root/"indice_local.jsonl").open("w",encoding="utf-8") as f, (root/"ambiguidades_local.jsonl").open("w",encoding="utf-8") as amb:
        for url,title,payload in con.execute("SELECT url,title,payload FROM recipes ORDER BY url"):
            recipe=json.loads(payload)
            entries=index_recipe(recipe)
            stats["receitas"]+=1
            by_alias=defaultdict(list)
            for e in entries:
                stats["entradas"]+=1
                stats["entradas_pendentes"]+=bool(e["pending"])
                stats["entradas_massa_volume"]+=bool(e["unit"] and e["quantity"] and not e["pending"])
                stats["marca_reconhecida"]+=bool(e["brand"])
                stats["com_alias_adicional"]+=len(e["aliases"])>1
                names[e["name"]]+=1
                for alias in e["aliases"]:
                    aliases[alias]+=1
                    by_alias[alias].append(e["original"])
            collisions={k:v for k,v in by_alias.items() if len(v)>1}
            stats["receitas_com_alias_ambiguo"]+=bool(collisions)
            stats["aliases_ambiguos_por_receita"]+=len(collisions)
            f.write(json.dumps(dict(url=url,title=title,servings=recipe.get("servings"),entries=entries),ensure_ascii=False)+"\n")
            if collisions:amb.write(json.dumps(dict(url=url,title=title,collisions=collisions),ensure_ascii=False)+"\n")
            if stats["receitas"]%500==0:print("[PROGRESSO]",stats["receitas"],"receitas",flush=True)
    report=dict(db_sha256=digest,counts=dict(stats),nomes_distintos=len(names),aliases_distintos=len(aliases))
    (root/"resumo.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
    print("===== RESUMO =====",flush=True)
    print(json.dumps(report,ensure_ascii=False,indent=2),flush=True)
    print("[OK] Relatórios locais:",root,flush=True)
    print("A cobertura contabiliza aliases, não equivalência culinária validada. Não publicar os índices de origem no GitHub público.",flush=True)
if __name__=="__main__":main()
