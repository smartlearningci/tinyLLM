# Tiny LLM PT-PT · Guia de execução no Kaggle (versão 01)

## Decisão de arquitetura

Repete o método inglês: modelo Llama F com cerca de 51,3M de parâmetros (hidden 512, 12 camadas, 8 attention heads, GQA 4, FFN 2048), BPE8K especial `PAD=0/BOS=1/EOS=2`, contexto 512, seed 42, packing contínuo com EOS, AdamW LR 3e-4, weight decay 0.1, warmup 2%, FP16 T4.

**Diferença deliberada:** o Grid A inglês comparou seis modelos no mesmo prefixo de 60M. O corpus PT-PT desta etapa contém 107.222 histórias candidatas de treino, aproximadamente 19,9M palavras (~30M tokens, estimativa). Fazemos **uma passagem sem repetição**, pelo que há checkpoints em 10M, 20M e fim se existirem esses tokens. O notebook contém as configurações A–F, mas treina **F apenas por defeito**, evitando gastar a quota de GPU com cinco modelos experimentais não necessários.

## Preparar dados

1. Descarrega `tinyllm_ptpt_kaggle_dados_v01.zip` e **extrai-o no computador**. Contém `train.jsonl.gz`, `validation.jsonl.gz`, `dataset_report.json` e um LEIA-ME.
2. Verifica as condições e obrigações de licença dos dois datasets de origem (`DominuZ/TinyStories-pt-BR` e `Boakpe/historinhas`) e a permissão de uso das adaptações, bem como a amostra de revisão de 2.200 histórias e as 525 pendências. Não assumir que um filtro automático é revisão humana.
3. No [Kaggle](https://www.kaggle.com/), cria um **Dataset privado** `tinyllm-ptpt-historias-v3` e adiciona **os três ficheiros** de dados extraídos. Mantém os conjuntos treino/validação separados. Podes, em alternativa, adicionar o ZIP como único input: o notebook sabe extrair um único ZIP.

## Criar o notebook no Kaggle

4. Abre Kaggle > Code > New Notebook e importa `TinyLLM_PTPT_00_Kaggle_PreTreino_v01.ipynb`.
5. Nas definições da sessão, ativa **Accelerator = GPU T4 ×2** (ou outra GPU disponível). O código usa uma GPU. Verifica quota disponível.
6. Na lateral do notebook escolhe **Add Input** e anexa o Dataset privado criado no passo 3.
7. Primeiro executa **todas as células** mantendo `RUN_TRAINING=False`: o notebook localiza os inputs, valida contagens e splits, treina o tokenizer BPE PT-PT e cria ficheiros `.uint16`. Guarda o SHA-256 dos inputs.
8. Confirma no resumo os ~51,3M parâmetros, os tokens de treino reais e os checkpoints previstos. **Não há objetivo artificial de 60M:** uma passagem é usada mesmo que o corpus seja menor.
9. Depois de verificar direitos e aprovação de qualidade, muda na célula de configuração `RIGHTS_VERIFIED=True`, `QUALITY_REVIEW_APPROVED=True` e `RUN_TRAINING=True`, e volta a executar por ordem. O treino corre em primeiro plano no notebook com logs.

## Resultados e retoma

10. Em `/kaggle/working/tinyllm_ptpt_base_v01/runs/F_h512_L12/checkpoints/` encontrarás `model.safetensors`, tokenizer, `training_state.pt` (optimizer/scheduler/scaler/RNG/posição) e `metrics.json`.
11. Usa **Save Version → Save & Run All** para guardar outputs. O Kaggle preserva os ficheiros em `/kaggle/working` no output da versão executada. Para uma continuação noutra sessão, anexa o output anterior como input e define `RESUME_CHECKPOINT_DIR` ao diretório do checkpoint completo; **mantém RUN_NAME e os mesmos parâmetros e inputs**.
12. Se um treino exceder o tempo de sessão do Kaggle, os checkpoints só são recuperáveis se tiverem sido persistidos numa versão ou descarregados. Guarda-os regularmente.

## Ordem após o primeiro pré-treino

- Etapa A: **histórias PT-PT** (este notebook), sem receitas nem instruções.
- Etapa B: **continuação de pré-treino** com corpus geral PT-PT licenciado, sem trocar tokenizer; evitar reutilizar dados de validação no treino.
- Etapa C: **continuação no domínio culinário** com receitas/técnicas estruturadas, se a licença permitir.
- Etapa D: **SFT pergunta/resposta** sobre receitas e avaliação de extração/qualidade. O dataset de perguntas/respostas preparado noutra conversa pertence a esta fase.

### Notas de interpretação

O valor de perplexidade usa o tokenizer PT-PT e **não é comparável diretamente** ao do modelo inglês. Os ficheiros fornecidos são candidatos automáticos V3, ainda não um corpus formalmente aprovado para uso comercial, distribuição ou treino definitivo. Antes de promover o checkpoint a modelo base, avaliar risco de fuga semântica entre treino e validação e a coerência narrativa.