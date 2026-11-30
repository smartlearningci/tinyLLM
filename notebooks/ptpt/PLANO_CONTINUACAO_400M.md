# TinyLLM PT-PT — plano de continuação do pré-treino até 300–400M tokens

**Data:** 2026-11-30. **Objetivo:** manter o modelo `F_h512_L12` (~51M parâmetros) e prolongar o pré-treino em português europeu; **não** repetir a grid A nem treinar um modelo menor.

## Situação da fase 1
- O notebook `00_pre_treino_base_kaggle_v01.ipynb` treinou *do zero* o modelo F com tokenizer PT-PT ByteLevel BPE de **8.000 IDs** e contexto de 512 tokens, exclusivamente com histórias V3.
- Esta passagem contém aproximadamente 28,5M tokens; o número exato consta dos logs e de `ptpt_train_meta.json`.
- Checkpoints completos do modelo (pesos e `training_state.pt`) estão em `/kaggle/working/tinyllm_ptpt_base_v01/runs/F_h512_L12/checkpoints/`.
- **Não interromper a execução já iniciada:** guardar os outputs e reutilizar o último checkpoint.

## Antes de criar o treino longo
Na máquina local, atualizar o repositório e inspecionar quais os corpora gerais que realmente existem:

```bash
git pull --ff-only
python tools/corpus_ptpt/pipeline_ptpt.py estado
```

As metas do ficheiro `tools/corpus_ptpt/corpus_v1.json` são **planeadas**, não dados já recolhidos; as fontes só contam quando presentes, limpas e auditadas. Fontes candidatas: Bagaço2 (até 200M tokens), CETEMPúblico (até 150M), ParlaMint-PT (até 20M), ELTeC-por + Adamastor (até 30M), respeitando as licenças de cada origem. As histórias V3 já treinadas contam para o total de tokens vistos.

Não inventar tokens para perfazer uma meta. Contar os **tokens reais** com o tokenizer BPE8K do checkpoint de treino; não usar estimativas por palavras para fixar o número de passos. Evitar duplicados e fuga entre treino/validação e reservar a avaliação independente.

## Compatibilidade do tokenizer — regra obrigatória
O pipeline de corpus geral existente (`pipeline_ptpt.py finalizar-geral`) cria por omissão **um tokenizer novo de 8.192 tokens**. **Não o utilizar para continuar este modelo.** A passagem atual utiliza tokenizer de 8.000 IDs. Reutilizar exatamente o `tokenizer.json` guardado com o checkpoint `F_h512_L12` (verificar SHA-256); a mudança de vocabulário alteraria a correspondência entre IDs, embeddings e saídas do modelo.

O notebook `00_pre_treino_base_kaggle_v01.ipynb` também verifica o hash dos ficheiros de treino no modo `RESUME_CHECKPOINT_DIR`. Por isso, **não se deve substituir o input por corpus geral e usar simplesmente essa opção**; ela serve apenas para retomar o *mesmo* dataset. O corpus geral exige **um notebook de continuação próprio**: carregar os pesos do checkpoint de histórias, iniciar uma *nova fase* de optimizer/scheduler, manter tokenizer e arquitetura, preparar e validar nova sequência packed de `text + EOS`, treinar por uma passagem nos novos dados, avaliar e guardar checkpoints com posição e estado para retoma.

## Sequência recomendada
1. Deixar acabar a fase atual (histórias) e preservar checkpoints e métricas no Kaggle.
2. Inspecionar `pipeline_ptpt.py estado`, completar recolha/processamento do corpus geral e verificar licenças antes de treino.
3. Preparar um release geral imutável, auditar PT-PT e duplicados, e separar `train` / `validation` por grupos.
4. Publicar apenas num **Dataset privado do Kaggle**, com report, hashes e os ficheiros `train.jsonl.gz` / `validation.jsonl.gz` do corpus geral limpo.
5. Criar/usar o **notebook de continuação do pré-treino** (não o notebook inicial). Carregar checkpoint F do fim das histórias e tokenizer **BPE8K idêntico**. Medir a quantidade real de tokens e usar a quantidade disponível em vez de um valor fictício.
6. Treinar o mesmo modelo até perfazer o objetivo de ~300–400M tokens processados totais (sujeito à oferta real de dados). Guardar checkpoints e avaliar loss/perplexity e geração PT-PT.
7. Receitas/técnicas **depois**, como adaptação de domínio; perguntas/respostas **só no SFT**.

## Bloqueadores atualmente conhecidos
- O estado local real das cinco fontes gerais precisa de ser confirmado pelo comando `estado`; a documentação do repositório ainda não certifica corpora completos.
- A classificação automática de histórias V3 não substitui aprovação humana e validação de licenças.
- A nova fase de treino requer um notebook de continuação que preserve o BPE8K atual.
