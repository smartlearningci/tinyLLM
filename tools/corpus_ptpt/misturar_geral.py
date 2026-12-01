#!/usr/bin/env python3
"""Mistura documentos do corpus geral PT-PT num percurso reprodutível e limitado em RAM.

Evita que a truncagem a 400M acumulados preserve apenas as primeiras fontes.
Usa 64 shards temporários e embaralhamento determinístico (sem duplicar textos).
Não altera o split de validação nem mistura histórias.
"""
from __future__ import annotations

import argparse
import contextlib
import gzip
import hashlib
import json
import random
import tempfile
from pathlib import Path


def misturar(entrada: Path, saida: Path, *, seed: int = 42, shards: int = 64):
    if not entrada.is_file(): raise FileNotFoundError(entrada)
    if saida.exists(): raise FileExistsError(saida)
    if not 8 <= shards <= 128: raise ValueError("Número de shards deve estar entre 8 e 128.")
    saida.parent.mkdir(parents=True, exist_ok=True)
    total_entrada = 0
    por_fonte = {}
    with tempfile.TemporaryDirectory(prefix="mistura_ptpt_",dir=saida.parent) as tmp:
        base=Path(tmp)
        paths=[base / f"{i:03d}.jsonl" for i in range(shards)]
        with contextlib.ExitStack() as stack:
            outputs=[stack.enter_context(p.open("w",encoding="utf-8")) for p in paths]
            with gzip.open(entrada,"rt",encoding="utf-8") as src:
                for line in src:
                    if not line.strip(): continue
                    reg=json.loads(line)
                    src_name=str(reg.get("source",""))
                    if src_name not in {"bagaco2","cetempublico","eltec_por",
                                        "parlamint_pt","adamastor"}:
                        raise ValueError("Fonte geral inesperada: " + src_name)
                    ident=f"{seed}|{src_name}|{reg.get('id','')}"
                    ix=int.from_bytes(hashlib.sha256(ident.encode()).digest()[:8],"big")%shards
                    outputs[ix].write(line if line.endswith("\n") else line+"\n")
                    total_entrada+=1
                    por_fonte[src_name]=por_fonte.get(src_name,0)+1
                    if total_entrada%250_000==0:
                        print("Separados",f"{total_entrada:,}","documentos",flush=True)
        indexes=list(range(shards))
        random.Random(seed).shuffle(indexes)
        total_saida=0
        with gzip.open(saida,"xt",encoding="utf-8") as dst:
            for index in indexes:
                with paths[index].open("r",encoding="utf-8") as f:
                    lines=f.readlines()
                random.Random(seed+index*7919).shuffle(lines)
                dst.writelines(lines)
                total_saida+=len(lines)
                del lines
        if total_saida != total_entrada:
            raise RuntimeError(f"Mistura perdeu documentos: {total_entrada} vs {total_saida}")
    result={"origem":str(entrada),"destino":str(saida),"seed":seed,
            "shards":shards,"documentos":total_saida,"fontes":por_fonte}
    (saida.parent/"mistura_report.json").write_text(
        json.dumps(result,ensure_ascii=False,indent=2),encoding="utf-8")
    print("MISTURA CONCLUÍDA:",f"{total_saida:,}","documentos")
    return result


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--train",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True)
    p.add_argument("--seed",type=int,default=42)
    a=p.parse_args()
    misturar(a.train,a.out,seed=a.seed)


if __name__=="__main__":main()
