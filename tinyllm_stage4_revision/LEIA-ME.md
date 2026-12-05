# Tiny LLM PT-PT — revisão Stage 4 / ferramentas C1 V2

## Objetivo
Manter F_h512_L12 (51 294 720 parâmetros, tokenizer 8000, contexto 512) e o pré-treino original de 400 milhões de tokens. Alargar B a fatores positivos e ajuste por um ingrediente. C compara o que existe com o que a receita exige, podendo sugerir uma redução proporcional. Sem histórico de conversa: «sim» isolado não permite inferir um ajuste. A adaptação de vários ingredientes limitantes em simultâneo ainda não é suportada.

## Executar no computador local
Guarda o ZIP na tua pasta pessoal. Na raiz do projeto:

```bash
cd ~/Documentos/Alunos/SmartLearning/tiny_v3/tinyLLM
unzip -n ~/tinyllm_stage4_revision.zip
python3 tinyllm_stage4_revision/code/rever_stage4.py \
  --model gpt-6-luna \
  --workers 8 \
  --batch-size 80 \
  --timeout 1200 \
  --attempts 3 \
  --max-new-calls 0
```

A pasta é nova e não modifica o Stage 3 nem substitui as ferramentas do repositório. Os originais estão também guardados no pacote. Precisas do Codex CLI autenticado, Python 3 e, para repetir a auditoria TF-IDF final, numpy e scikit-learn (se indisponíveis, o relatório sinaliza a falta dessa verificação; não aprova automaticamente o treino). A revisão inicial tem 5910 perguntas únicas (aproximadamente 74 lotes de 80), além de eventuais reposições. Não é uma revisão humana.

Para interromper, Ctrl+C; as chamadas em curso podem demorar a concluir. Não apagar `revisao_v2`. Retomar executando novamente o mesmo comando Python, sem extrair de novo o ZIP. As decisões válidas e os candidatos adicionais ficam guardados; a execução não deve duplicar o trabalho já aceite. Limites de utilização do Codex podem provocar uma pausa.

## Resultados
- `revisao_v2/relatorio_revisao.json`: estado, défices, fontes, estilo e contagens.
- `revisao_v2/semelhancas_finais.json`: pares de treino/avaliação com cosseno TF-IDF de pelo menos 0,85, se a auditoria final estiver disponível.
- `dataset_multitarefa_v2/`: partições e manifesto, apenas quando as quotas e verificações de integridade forem cumpridas.
- `c0_multitarefa_v2_kaggle.zip`: pacote do treino, com relatório da revisão.
- `notebooks/C0_TinyLLM_Multitarefa_V2_Kaggle.ipynb`: treino a partir do checkpoint ORIGINAL dos 400M tokens, depois da revisão; não executar se o relatório pedir revisão de semelhanças.

Se terminar com `REVIEW_SIMILARITY_BEFORE_TRAINING`, rever primeiro os pares reportados. `READY_FOR_KAGGLE_CHECK` significa que a revisão automatizada e as verificações de dados passaram, não garante qualidade semântica perfeita nem que todos os exemplos cabem no tokenizer real. O notebook valida o contexto e os tokens antes do treino. A seleção do melhor checkpoint usa só a validação. Os testes diagnósticos de integração podem incluir exemplos conhecidos; a avaliação quantitativa é feita no teste reservado.

## Contratos novos
- B: `6 pessoas`, `1 pessoa`, `Dobro da receita`, `Metade da receita`, `Fator: 3/4`, `Ajustar a: Tenho 3 limões.`
- C: `Tenho 3 limões.`, `Tenho 0,5 kg de farinha.`
- A, D–K: identificadores mantidos, com revisão das fronteiras de classificação. D–H ainda não ganharam novas ferramentas de execução.

A ferramenta recusa quantidades que não consiga associar de forma inequívoca. Não converte contagens em massa/volume, não infere medidas de chávenas/colheres, não arredonda ingredientes de contagem, não garante que outros ingredientes chegam. Em produção, usar validação e fallback determinístico sempre que necessário; o LLM pode inventar valores. A resposta proporcional é condicional aos outros ingredientes disponíveis.

## Trabalho verificado nesta preparação
- 20 testes unitários de cálculo e 7 testes de pipeline (incluindo montagem com decisões simuladas, não auditoria real): 27 aprovados.
- 8696 chamadas de regressão (metade/dobro nas 4348 receitas reais), 7739 idênticas à versão anterior, 955 alterações de flexão/formato com valores iguais e 2 ajustes de contagens anteriormente não ajustadas, conferidos por frações. Nenhuma divergência sem explicação neste ensaio; não é uma prova independente de correção de todas as receitas.
- 7475 registos sintéticos candidatos (5750 treino, 575 validação, 1150 teste), com reserva para rejeições. B/C foram calculados e verificados com frações exatas. Não foram utilizadas receitas reais para gerar treino.
- 46 perguntas de treino em quarentena por proximidade textual inicial >=0,85 face a candidatos de avaliação. A semelhança textual é um indicador, não prova de duplicação semântica.
- Montagem estrutural simulada: 10500 treino, 1050 validação, 2100 teste. A montagem definitiva depende das decisões reais do Codex e de eventuais reposições. Não foram persistidos votos simulados no pacote.
- Notebook validado em estrutura e sintaxe; não foi executado treino GPU nem validado o tokenizer real neste ambiente.

Comandos opcionais de verificação:

```bash
python3 -m unittest discover -s tinyllm_stage4_revision/tests -v
python3 tinyllm_stage4_revision/code/rever_stage4.py --plan
```
