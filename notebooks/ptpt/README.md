# TinyLLM PT-PT — Pré-treino base no Kaggle

Esta pasta contém o primeiro notebook de pré-treino **de raiz** em português europeu, organizado separadamente dos treinos históricos em inglês e do ajuste culinário.

## Ficheiros

- [`00_pre_treino_base_kaggle_v01.ipynb`](00_pre_treino_base_kaggle_v01.ipynb) — notebook Kaggle com tokenizer BPE8K PT-PT, arquitetura Llama F (~51,3M parâmetros), contexto 512, treino por uma passagem, validação, checkpoints e retoma.
- [`02_continuacao_integral_400M_kaggle_v01.ipynb`](02_continuacao_integral_400M_kaggle_v01.ipynb) — treino integral do **mesmo modelo de ~51M parâmetros** até **400M tokens acumulados**, continuando pesos e tokenizer BPE8K das histórias; **sem testes intermédios**, apenas checkpoints de retoma e avaliação final.
- [`01_avaliacao_base_kaggle_v01.ipynb`](01_avaliacao_base_kaggle_v01.ipynb) — avaliação independente dos checkpoints (10M/20M/final, quando existirem), `validation_loss` e `perplexity` no mesmo conjunto de validação, prompts fixos PT-PT, alertas de repetição e CSV de revisão humana. **Não executa treino.**
- [`INSTRUCOES_KAGGLE_v01.md`](INSTRUCOES_KAGGLE_v01.md) — preparação do dataset privado, configuração Kaggle, execução e conservação dos resultados.

- [`PLANO_CONTINUACAO_400M.md`](PLANO_CONTINUACAO_400M.md) — continuação do pré-treino até 300–400M tokens reais, sem mudar os ~51M de parâmetros nem o tokenizer BPE8K do checkpoint.\n\n## Dataset de entrada (fora do GitHub)

O notebook espera um dataset **privado** no Kaggle com:

```text
train.jsonl.gz
validation.jsonl.gz
dataset_report.json
```

Origem: exportação V3 das 110.000 histórias convertidas (107.222 candidatas de treino, 2.253 de validação, 525 casos pendentes de revisão). Os ficheiros reais das histórias, o ZIP de ~59 MB e os pesos **não devem ser publicados neste repositório**, pois ainda falta confirmar licenças de origem, qualidade e autorização do uso dos dados.

As 109.475 candidatas passaram na auditoria automática V3, mas **não estão aprovadas por revisão humana**. O notebook bloqueia o treino por omissão: `RIGHTS_VERIFIED=False`, `QUALITY_REVIEW_APPROVED=False` e `RUN_TRAINING=False`. Não alterar esses valores sem concluir as verificações.

## Ordem de trabalho

1. Importar o notebook no Kaggle e adicionar o dataset privado.
2. Executar a preparação para verificar o corpus, criar o tokenizer e contar tokens, com `RUN_TRAINING=False`.
3. Concluir a revisão de qualidade e a verificação de licenças.
4. Executar o pré-treino de raiz do modelo F em PT-PT, com checkpoints e avaliação.
5. Só depois continuar com corpus geral PT-PT, técnicas/receitas e finalmente SFT de perguntas e respostas.

**Importante:** o treino inglês anterior não é usado como checkpoint inicial; apenas serviu de referência de arquitetura e metodologia. O tokenizer PT-PT é criado de novo. O corpus desta fase pode ter menos de 60M tokens e não deve ser repetido artificialmente para atingir esse número.

## Avaliar os checkpoints

Depois de guardar os checkpoints do pré-treino, importar `01_avaliacao_base_kaggle_v01.ipynb` num novo notebook Kaggle e adicionar como **Input** (i) o dataset privado de histórias V3 e (ii) os outputs/checkpoints do treino. Executar todas as células para gerar `metricas_checkpoint.csv`, `geracoes_ptpt.csv`, `revisao_humana.csv` e `tinyllm_ptpt_avaliacao_v01.zip`. Revisar os textos gerados manualmente; alertas automáticos não são um carimbo de aprovação. A avaliação pode ser repetida após cada treino para comparar progresso.

## Treino PT-PT completo sem ensaios intermédios

**Execução principal pretendida:** `00_pre_treino_base_kaggle_v01.ipynb` (histórias já em curso) e, logo que o corpus geral real esteja preparado, `02_continuacao_integral_400M_kaggle_v01.ipynb`. O segundo notebook não treina modelos pequenos, não reinicia o modelo F, não troca tokenizer, não avalia aos 10M/20M; usa checkpoints periódicos apenas para retoma da GPU e avalia **uma vez no final**.

O corpus geral tem de estar num dataset privado do Kaggle em `train.jsonl.gz` e `validation.jsonl.gz` (ou JSONL descomprimido) e conter **dados reais suficientes** para `400M - tokens_já_treinados`. A configuração `corpus_v1.json` contém metas, não prova que os dados foram descarregados. Antes de iniciar, confirmar `python tools/corpus_ptpt/pipeline_ptpt.py estado`, concluir limpeza e auditoria, verificar licenças e anexar output do treino das histórias. **Nunca utilizar o tokenizer 8192 gerado por defeito no pipeline geral para treinar este checkpoint de 8000 IDs.**

## Preparação integral PT-PT: executar agora

**Guia operacional atualizado:** [`GUIA_TREINO_400M_AGORA.md`](../../tools/corpus_ptpt/GUIA_TREINO_400M_AGORA.md).

O script [`preparar_continuacao_400m.py`](../../tools/corpus_ptpt/preparar_continuacao_400m.py) permite consultar estado, recolher Bagaço2 + ELTeC, processar CETEMPúblico/ParlaMint/Adamastor já no disco, combinar e equilibrar fontes com o BPE8K original, misturar documentos sem os carregar todos na RAM, auditar e preparar o upload privado. **Não cria outro tokenizer nem inventa/reutiliza histórias.** O notebook de continuação usa os mesmos pesos F de 51,295M parâmetros, guarda checkpoints de segurança a cada 50M tokens adicionais e avalia apenas no final.
