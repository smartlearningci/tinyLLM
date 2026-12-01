#!/usr/bin/env python3
"""Preparação do corpus PT-PT para continuar o modelo F (51,295M) até 400M tokens.

Não cria tokenizer novo, não treina modelos e não publica textos automaticamente.
Usar a partir da raiz do repositório, com o ambiente tinyslm-ptpt.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
ROOT = REPO / "dados/corpus_ptpt"
PROCESSED = ROOT / "processed"
SCRIPTS = REPO / "tools/corpus_ptpt"
DEFAULT_BASE = (REPO / "modelos/ptpt_base_v01/tinyllm_ptpt_base_v01"
                / "runs/F_h512_L12/checkpoints/tokens_028454603")
DEFAULT_RELEASE = ROOT / "release/geral_400m_v01"
DEFAULT_KAGGLE = ROOT / "kaggle_geral_400m_v01"
TARGET = 400_000_000
ORIGINS = {
    "bagaco2": PROCESSED / "bagaco.jsonl.gz",
    "cetempublico": PROCESSED / "cetem.jsonl.gz",
    "parlamint_pt": PROCESSED / "parlamint.jsonl.gz",
    "eltec_por": PROCESSED / "eltec.jsonl.gz",
    "adamastor": PROCESSED / "adamastor.jsonl.gz",
}


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def info_checkpoint(base: Path) -> dict:
    conf = base / "config.json"
    tok = base / "tokenizer.json"
    if not conf.is_file() or not tok.is_file():
        raise FileNotFoundError("Faltam config.json/tokenizer.json no checkpoint: " + str(base))
    model = json.loads(conf.read_text(encoding="utf-8"))
    if (model.get("hidden_size"), model.get("num_hidden_layers"),
        model.get("vocab_size"), model.get("max_position_embeddings")) != (512, 12, 8000, 512):
        raise RuntimeError("Checkpoint diferente do F_h512_L12, vocab 8K e contexto 512.")
    if not base.name.startswith("tokens_") or not base.name[7:].isdigit():
        raise RuntimeError("Indica o checkpoint final de histórias: tokens_028454603.")
    if not (base / "model.safetensors").is_file() or not (base / "training_state.pt").is_file():
        raise FileNotFoundError("Checkpoint incompleto: faltam pesos ou training_state.pt.")
    already = int(base.name[7:])
    if not 0 < already < TARGET:
        raise RuntimeError("Contagem de tokens do checkpoint incompatível com o objetivo.")
    return {"base": str(base), "tokens_ja_treinados": already,
            "tokens_gerais_necessarios": TARGET - already,
            "tokenizer_sha256": sha256(tok), "tokenizer_path": str(tok)}


def estado(args):
    print("ESTADO DO CORPUS GERAL PT-PT\n")
    try:
        base = info_checkpoint(args.base)
        print("Checkpoint:", base["base"])
        print("Tokens já treinados:", f'{base["tokens_ja_treinados"]:,}')
        print("Tokens gerais necessários:", f'{base["tokens_gerais_necessarios"]:,}')
        print("Tokenizer BPE8K SHA-256:", base["tokenizer_sha256"])
    except (RuntimeError, FileNotFoundError) as err:
        print("CHECKPOINT NÃO ENCONTRADO/INVÁLIDO:", err)
    for origem, path in ORIGINS.items():
        presente = path.is_file()
        print(f'{origem:16} {"PRONTO" if presente else "EM FALTA":9}  {path.relative_to(REPO)}' +
              (f" ({path.stat().st_size/1024**2:,.1f} MiB)" if presente else ""))
    raw = {
        "CETEMPúblico": ROOT / "raw/CETEMPublico1.7.gz",
        "ELTeC": ROOT / "raw/eltec_level1",
        "ParlaMint": ROOT / "raw/parlamint_xml",
        "Adamastor": ROOT / "raw/adamastor_epub",
    }
    print("\nFontes brutas locais:")
    for k, p in raw.items():
        print(f'{k:16} {"sim" if p.exists() else "não"}  {p.relative_to(REPO)}')
    print("\nNota: ficheiros existentes NÃO significam 400M tokens nem licenças confirmadas.")


def executar(*params):
    cmd = [sys.executable, str(SCRIPTS / params[0]), *map(str, params[1:])]
    print("\nCOMANDO:", " ".join(cmd), flush=True)
    subprocess.run(cmd, cwd=REPO, check=True)


def coletar(args):
    PROCESSED.mkdir(parents=True, exist_ok=True)
    selected = args.bagaco or args.eltec or args.fontes_locais
    if not selected:
        raise RuntimeError("Seleciona --bagaco e/ou --eltec e/ou --fontes-locais.")
    if args.bagaco:
        output = ORIGINS["bagaco2"]
        if output.exists():
            print("Bagaço2 já processado; não substituir:", output)
        else:
            executar("build_ptpt.py", "bagaco", "--config", "all",
                     "--ptpt-min", args.ptpt_min, "--edu-min", args.edu_min,
                     "--palavras-alvo", args.palavras_alvo)
    if args.eltec:
        raw = ROOT / "raw/eltec_level1"
        executar("fontes_literarias.py", "obter-eltec", "--input-dir", raw)
        output = ORIGINS["eltec_por"]
        if output.exists():
            print("ELTeC já processado; não substituir:", output)
        else:
            executar("fontes_literarias.py", "eltec", "--input-dir", raw, "--out", output)
    if args.fontes_locais:
        cetem_raw = ROOT / "raw/CETEMPublico1.7.gz"
        if cetem_raw.is_file() and not ORIGINS["cetempublico"].exists():
            executar("build_ptpt.py", "cetem", "--input", cetem_raw,
                     "--out", ORIGINS["cetempublico"])
        parla_raw = ROOT / "raw/parlamint_xml"
        if parla_raw.is_dir() and any(parla_raw.rglob("*.xml")) \
                and not ORIGINS["parlamint_pt"].exists():
            executar("fontes_literarias.py", "parlamint", "--input-dir", parla_raw,
                     "--out", ORIGINS["parlamint_pt"])
        ada_raw = ROOT / "raw/adamastor_epub"
        if ada_raw.is_dir() and any(ada_raw.rglob("*.epub")) \
                and not ORIGINS["adamastor"].exists():
            executar("fontes_literarias.py", "adamastor", "--input-dir", ada_raw,
                     "--out", ORIGINS["adamastor"])
    estado(args)


def preparar(args):
    base = info_checkpoint(args.base)
    entradas = [v for v in ORIGINS.values() if v.is_file()]
    if not entradas:
        raise RuntimeError("Não existem corpora gerais processados. Usa a opção recolher.")
    if args.release.exists() and any(args.release.iterdir()):
        raise FileExistsError("Release já existe; para nova composição indica --release noutra pasta: "
                              + str(args.release))
    sys.path.insert(0, str(SCRIPTS))
    from tokenizers import Tokenizer
    from build_ptpt import merge
    from equilibrar_corpus import preparar as equilibrar
    from finalizar_dataset import auditar_pretrain
    from misturar_geral import misturar

    tok = Tokenizer.from_file(str(args.base / "tokenizer.json"))
    if tok.get_vocab_size() != 8000 or tuple(tok.token_to_id(t)
                                              for t in ("<pad>", "<s>", "</s>")) != (0, 1, 2):
        raise RuntimeError("Tokenizador BPE8K incompatível. Não treinar outro tokenizer.")
    print("FONTES DETETADAS:", [p.name for p in entradas], flush=True)
    print("A juntar documentos, deduplicar hashes e separar grupos...", flush=True)
    merged = args.release / "unificado"
    merge_info = merge(merged, entradas, val_permille=5)
    print("A aplicar tetos por origem, com o BPE8K do checkpoint...", flush=True)
    balanced = args.release / "equilibrado"
    quota_info = equilibrar(merged / "train.jsonl.gz",
                            merged / "validation.jsonl.gz",
                            tok, balanced)
    print("A misturar documentos das fontes de modo reprodutível...", flush=True)
    shuffled = args.release / "misturado" / "train.jsonl.gz"
    misturar(balanced / "train.jsonl.gz", shuffled, seed=42)
    audit = auditar_pretrain(
        shuffled,
        balanced / "validation.jsonl.gz",
        args.release / "auditoria_report.json",
        meta_tokens=base["tokens_gerais_necessarios"]
    )
    train_n = sum(quota_info["por_split"]["train"]["tokens_por_fonte"].values())
    val_n = sum(quota_info["por_split"]["validation"]["tokens_por_fonte"].values())
    result = {
        "modelo": "F_h512_L12",
        "objetivo_total": TARGET,
        "tokens_historias": base["tokens_ja_treinados"],
        "tokens_gerais_necessarios": base["tokens_gerais_necessarios"],
        "tokens_gerais_train_disponiveis": train_n,
        "tokens_gerais_validation_disponiveis": val_n,
        "tokens_acumulados_possiveis": base["tokens_ja_treinados"] + train_n,
        "fontes": [p.name for p in entradas],
        "tokenizer_sha256": base["tokenizer_sha256"],
        "merge": merge_info, "quotas": quota_info,
        "auditoria_estrutural": audit,
        "treino_integral_possivel": train_n >= base["tokens_gerais_necessarios"] and
                                  audit["status"] == "passou_verificacoes_estruturais"
    }
    (args.release / "preparacao_400m.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print("\nRESULTADO:", json.dumps({
        k:v for k,v in result.items() if k not in ("merge","quotas","auditoria_estrutural")},
        ensure_ascii=False, indent=2))
    if not result["treino_integral_possivel"]:
        raise RuntimeError(
            "NÃO ARRANCAR O KAGGLE: faltam tokens de treino ou há bloqueios estruturais. "
            "Acrescenta fontes e cria uma release NOVA (--release). "
            "A release incompleta não é apagada."
        )
    print("\nCORPUS GERAL SUFICIENTE PARA 400M ACUMULADOS. Verificar licenças e qualidade.")


def hardlink_or_copy(src: Path, dst: Path):
    if dst.exists():
        raise FileExistsError("Ficheiro já existe: "+str(dst))
    try:
        os.link(src, dst)
    except OSError:
        shutil.copy2(src, dst)


def kaggle(args):
    base=info_checkpoint(args.base)
    if not args.direitos_confirmados:
        raise RuntimeError(
            "Para preparar o upload privado, confirma primeiro que os termos de CADA origem "
            "permitem disponibilizar o corpus a esse fornecedor. "
            "Depois utiliza --direitos-confirmados."
        )
    rel = args.release
    manifest = rel / "preparacao_400m.json"
    if not manifest.is_file(): raise FileNotFoundError("Executa primeiro preparar: " + str(manifest))
    report = json.loads(manifest.read_text(encoding="utf-8"))
    if not report.get("treino_integral_possivel"):
        raise RuntimeError("Release insuficiente ou com bloqueios; não publicar.")
    if report["tokenizer_sha256"] != base["tokenizer_sha256"]:
        raise RuntimeError("Tokenizer da release não corresponde ao checkpoint indicado.")
    if args.destino.exists() and any(args.destino.iterdir()):
        raise FileExistsError("Diretório do dataset Kaggle já contém ficheiros: "+str(args.destino))
    args.destino.mkdir(parents=True, exist_ok=True)
    sources = {
        "train.jsonl.gz": rel / "misturado/train.jsonl.gz",
        "validation.jsonl.gz": rel / "equilibrado/validation.jsonl.gz",
        "preparacao_400m.json": manifest,
        "auditoria_report.json": rel / "auditoria_report.json",
        "quota_report.json": rel / "equilibrado/quota_report.json",
        "mistura_report.json": rel / "misturado/mistura_report.json",
    }
    for name,p in sources.items():
        if not p.is_file(): raise FileNotFoundError(p)
        hardlink_or_copy(p,args.destino / name)
    metadata = {
        "title":"TinyLLM PT-PT - Corpus Geral 400M v01",
        "id":"eduardocatarino/tinyllm-ptpt-geral-400m-v01",
        "licenses":[{"name":"other"}],
        "description":"Dataset privado do corpus geral PT-PT, auditado localmente; consultar proveniência e restrições nas fontes."
    }
    (args.destino / "dataset-metadata.json").write_text(
        json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8")
    print("\nPACOTE PRIVADO PREPARADO:", args.destino)
    print("Antes de fazer upload, confirmar as condições das fontes, incluindo CETEMPúblico.")
    print("Upload privado: kaggle datasets create -p", args.destino)
    print("Os ficheiros de origem ficam FORA do GitHub e não são publicados automaticamente.")


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--base",type=Path,default=DEFAULT_BASE)
    p.add_argument("--release",type=Path,default=DEFAULT_RELEASE)
    cmd=p.add_subparsers(dest="cmd",required=True)
    cmd.add_parser("estado")
    c=cmd.add_parser("recolher")
    c.add_argument("--bagaco",action="store_true")
    c.add_argument("--eltec",action="store_true")
    c.add_argument("--fontes-locais",action="store_true",
                   help="Processa CETEMPúblico, ParlaMint e Adamastor SE já estiverem no disco")
    c.add_argument("--palavras-alvo",type=int,default=170_000_000,
                   help="Meta de palavras do Bagaço2; não é contagem de tokens BPE.")
    c.add_argument("--ptpt-min",type=float,default=.90)
    c.add_argument("--edu-min",type=int,default=2)
    cmd.add_parser("preparar")
    k=cmd.add_parser("kaggle")
    k.add_argument("--destino",type=Path,default=DEFAULT_KAGGLE)
    k.add_argument("--direitos-confirmados",action="store_true")
    args=p.parse_args()
    args.base=(REPO / args.base).resolve() if not args.base.is_absolute() else args.base
    args.release=(REPO / args.release).resolve() if not args.release.is_absolute() else args.release
    if args.cmd=="estado": estado(args)
    elif args.cmd=="recolher": coletar(args)
    elif args.cmd=="preparar": preparar(args)
    else: kaggle(args)


if __name__=="__main__":
    main()
