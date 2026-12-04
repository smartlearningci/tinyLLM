#!/usr/bin/env python3
"""Empacota o dataset piloto local e o código de treino para o Kaggle."""
import argparse
from pathlib import Path
import zipfile
import json
from classificador_c0 import load_data, CLASSES

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--data",type=Path,default=Path("dados/culinaria/classificador_c0/dataset_piloto"))
    p.add_argument("--output",type=Path,default=Path.home()/"c0_piloto_kaggle.zip")
    a=p.parse_args()
    expected={"train":20,"validation":5,"test":5}
    data=load_data(a.data,expected)
    for split,n in expected.items():
        counts={c:sum(r["label"]==c for r in data[split]) for c in CLASSES}
        if any(v!=n for v in counts.values()):
            raise ValueError(f"{split}: esperava exatamente {n} exemplos por classe: {counts}")
    script=Path(__file__).with_name("classificador_c0.py")
    a.output.parent.mkdir(parents=True,exist_ok=True)
    tmp=a.output.with_suffix(".tmp")
    with zipfile.ZipFile(tmp,"w",compression=zipfile.ZIP_DEFLATED) as z:
        z.write(script,"classificador_c0.py")
        for split in expected:
            z.write(a.data/(split+".jsonl"),"dataset_piloto/"+split+".jsonl")
    with zipfile.ZipFile(tmp) as z:
        if z.testzip() is not None: raise ValueError("ZIP corrompido")
    tmp.replace(a.output)
    print("PRONTO:",a.output.resolve())
    print("220 treino + 55 validação + 55 teste; código de treino incluído.")
    print("Carrega este ZIP num dataset privado no Kaggle.")
if __name__=="__main__":
    main()
