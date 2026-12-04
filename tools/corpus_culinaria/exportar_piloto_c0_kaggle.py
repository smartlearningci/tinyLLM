#!/usr/bin/env python3
"""Empacota o dataset piloto local e o código de treino para o Kaggle."""
import argparse
from pathlib import Path
import zipfile
import json
from classificador_c0 import load_data, CLASSES

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--stage2",action="store_true",help="Exportar experiência intermédia")
    p.add_argument("--data",type=Path)
    p.add_argument("--output",type=Path)
    a=p.parse_args()
    name="dataset_stage2" if a.stage2 else "dataset_piloto"
    a.data=a.data or Path("dados/culinaria/classificador_c0")/name
    a.output=a.output or Path.home()/("c0_stage2_kaggle.zip" if a.stage2 else "c0_piloto_kaggle.zip")
    expected={"train":100,"validation":10,"test":20} if a.stage2 else {"train":20,"validation":5,"test":5}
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
            z.write(a.data/(split+".jsonl"),name+"/"+split+".jsonl")
    with zipfile.ZipFile(tmp) as z:
        if z.testzip() is not None: raise ValueError("ZIP corrompido")
    tmp.replace(a.output)
    print("PRONTO:",a.output.resolve())
    print({split:n*len(CLASSES) for split,n in expected.items()},"; código de treino incluído.")
    print("Carrega este ZIP num dataset privado no Kaggle.")
if __name__=="__main__":
    main()
