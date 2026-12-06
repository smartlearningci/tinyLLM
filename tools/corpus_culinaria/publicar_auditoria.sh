#!/usr/bin/env bash
set -euo pipefail
ROOT="$(git -C "$(dirname "${BASH_SOURCE[0]}")" rev-parse --show-toplevel)"
DEST="${TINYLLM_DATA_REPO:-$ROOT/../tinyLLM-data}"
SRC="${1:-$ROOT/dados/culinaria/auditoria_naturalidade_v3_r2}"
[[ -f "$SRC/config.json" && -f "$SRC/propostas_train.json" ]] || { echo "Auditoria ainda sem relatório: $SRC"; exit 1; }
[[ -d "$DEST/.git" ]] || { echo "Clona primeiro tinyLLM-data em $DEST"; exit 1; }
REMOTE="$(git -C "$DEST" remote get-url origin)"
case "$REMOTE" in
  https://github.com/smartlearningci/tinyLLM-data.git|git@github.com:smartlearningci/tinyLLM-data.git|https://github.com/smartlearningci/tinyLLM-data) ;;
  *) echo "Destino inesperado: $REMOTE"; exit 1;;
esac
# Confirma a visibilidade em cada publicação; falha se gh não estiver autenticado.
[[ "$(gh repo view smartlearningci/tinyLLM-data --json visibility --jq .visibility)" == PRIVATE ]] || { echo "Destino não confirmado como privado"; exit 1; }
[[ -z "$(git -C "$DEST" status --porcelain)" ]] || { echo "Repositório de dados com alterações locais; revê antes de publicar"; exit 1; }
git -C "$DEST" pull --ff-only
NAME="$(basename "$SRC")"
[[ "$NAME" =~ ^auditoria_naturalidade_v3(_r[0-9]+)?$ ]] || { echo "Nome de auditoria inesperado"; exit 1; }
TARGET="$DEST/auditorias/$NAME"
mkdir -p "$TARGET"
cp "$SRC/config.json" "$TARGET/"
for SPLIT in train validation test; do
  if [[ -f "$SRC/propostas_$SPLIT.json" ]]; then
    cp "$SRC/propostas_$SPLIT.json" "$TARGET/"
  fi
done
git -C "$DEST" add -- "auditorias/$NAME/config.json"
for SPLIT in train validation test; do
  if [[ -f "$TARGET/propostas_$SPLIT.json" ]]; then
    git -C "$DEST" add -- "auditorias/$NAME/propostas_$SPLIT.json"
  fi
done
if ! git -C "$DEST" diff --cached --quiet; then
  git -C "$DEST" commit -m "Atualizar relatório $NAME"
fi
git -C "$DEST" push origin HEAD
echo "Relatórios publicados no repositório privado."
