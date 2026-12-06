#!/usr/bin/env python3
"""Preparar notas de revisão focalizada sem modificar os textos nem perder caches."""
import argparse,json
from pathlib import Path
from collections import defaultdict
from gerar_conhecimento_piloto_v1 import dump

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",default="dados/culinaria/conhecimento_v1")
    p.add_argument("--pilot-notes",required=True)
    a=p.parse_args()
    root=Path(a.root)
    report=json.loads((root/"auditoria_conjunta/relatorio.json").read_text())
    flags={x["id"]:x["flags"] for x in report["flags"]}
    prior=json.loads(Path(a.pilot_notes).read_text())
    messages={
      "ptbr_preparos":"Substituir «preparos» por «preparações» ou expressão natural PT-PT.",
      "ptbr_bolsoes":"Substituir «bolsões secos» por «zonas de farinha seca» ou equivalente natural.",
      "hot_spoon_finger":"Verificar se existe contacto com alimento quente; se existir, retirar essa instrução e propor observação sem contacto. Não assumir que a expressão representa risco se o contexto for frio.",
      "food_safety_topics":"Distinguir rigorosamente ponto culinário de segurança alimentar. Se houver orientação de segurança, conservação, cozedura insuficiente de ovos/carne ou leguminosas potencialmente tóxicas, não inventar correção: marcar verificar_externamente. A mera menção de um ingrediente não é motivo para excluir."
    }
    for folder in ("piloto_original","expansao_original"):
        d=root/folder
        rows=json.loads((d/"textos_piloto.json").read_text())
        previous={x["id"]:x for x in prior["documents"]} if folder=="piloto_original" else {}
        count=0
        for r in rows:
            if r["id"] not in flags:continue
            item=previous.get(r["id"],{"id":r["id"],"topic":r["topic"],"notes":""})
            note=item.get("notes","")
            previous[r["id"]]={**item,"notes":(note+"\n"+" ".join(messages[f] for f in flags[r["id"]])).strip()}
            count+=1
        dump(d/"notas_focalizadas.json",{"status":"REVIEW_ONLY","documents":list(previous.values()),"training_authorized":False})
        print(folder,"novas notas",count)
if __name__=="__main__":main()
