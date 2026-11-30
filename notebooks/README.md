# Notebooks

## Qual usar

- 00_preparacao_base_60M.ipynb: experiência histórica com seis arquiteturas e treino inicial até 60M tokens. Não é necessário repetir para treinar receitas.
- 01_treino_base_ingles.ipynb: continua F_h512_L12_60M.zip até ~473M tokens TinyStories. Não começa com pesos aleatórios. RUN_TRAINING=False no original.
- 02_treino_receitas.ipynb: SFT culinário a partir de 473_B1, com tokenizer de chat e dataset exportado.

Os dois primeiros mantêm o código original. No culinário foram adaptados os nomes dos inputs para train.jsonl, validation.jsonl, dataset_report.json e acrescentado RUN_NAME. Mantêm-se seed 42, contexto 512, 3 epochs e LR 5e-5. Só as respostas do assistente contribuem para a loss. Exemplos longos são excluídos e registados; não são truncados.

O notebook inglês grava final_473M; a relação exata com a pasta posteriormente chamada 473_B1 ainda deve ser confirmada pelos metadados. Não afirmar equivalência apenas pelo nome.

## Próximo treino

Segue [NOVO_TREINO.md](NOVO_TREINO.md). Não é necessário voltar a executar o treino inglês.

Notebook histórico no Kaggle: procura `tinyslm-culinary-poc` na secção Code da tua conta.
Dataset dos pesos: procura `tinyslm-chat-mvp-v01` na secção Datasets da tua conta.

## Pré-treino novo PT-PT (Kaggle)

O novo treino **do zero em português europeu** está em [ptpt/README.md](ptpt/README.md), com o [notebook Kaggle v01](ptpt/00_pre_treino_base_kaggle_v01.ipynb) e o [guia de execução](ptpt/INSTRUCOES_KAGGLE_v01.md). Mantém arquitetura F_h512_L12, mas cria tokenizer BPE PT-PT e pesos novos. As histórias V3 permanecem fora do GitHub, num dataset privado Kaggle; há verificações de qualidade e licenças pendentes antes de iniciar treino. As receitas e o SFT culinário entram nas fases seguintes.
