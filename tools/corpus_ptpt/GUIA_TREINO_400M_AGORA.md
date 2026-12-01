# TinyLLM PT-PT — executar agora o corpus geral e o treino integral de 400M

**Atualizado em 1 de dezembro de 2026.**

O modelo F_h512_L12 já treinou 28 454 603 tokens das histórias PT-PT. A fase seguinte visa processar **371 545 397 tokens novos** e terminar com **400 000 000 tokens acumulados** (não 400M adicionais). Utilizar **exatamente** o checkpoint final `tokens_028454603`, **51,295M parâmetros**, contexto 512 e **o mesmo BPE8K**. O notebook da fase geral mostra **progresso a cada 200 passos** e executa **uma avaliação breve em cada checkpoint de 50M tokens adicionais**, incluindo loss/perplexidade sobre 12 batches fixos de validação e três histórias em PT-PT com os mesmos prompts. Mantém também a validação integral no final.

## 1. Preparar o ambiente local e verificar o estado

Na raiz do repositório, com o checkpoint final já descarregado em `modelos/ptpt_base_v01/...`:

```bash
git pull --ff-only
df -h .
conda env list
# Só se ainda não existir o ambiente tinyslm-ptpt:
conda create -n tinyslm-ptpt python=3.11 -y
conda activate tinyslm-ptpt
python -m pip install -r tools/corpus_ptpt/requirements-corpus.txt
python tools/corpus_ptpt/preparar_continuacao_400m.py estado
```

O estado mostra as fontes processadas presentes e valida o checkpoint e tokenizer, sem alterar ficheiros. A preparação completa usa espaço substancial em disco: corpora comprimidos, merge, mistura e cache de download, potencialmente dezenas de GB. Consultar `df -h .` antes de descarregar.

## 2. Recolher e processar fontes reais — sem demos

**Pode-se começar imediatamente com Bagaço2 (configuração `all`) e ELTeC-por:**

```bash
python tools/corpus_ptpt/preparar_continuacao_400m.py recolher \
  --bagaco --eltec --fontes-locais --palavras-alvo 280000000
```

- **Bagaço2:** recolha por streaming do Hugging Face com `ptpt_score >= 0.90` e `educational_score >= 2`. Mostra a cada 100 mil documentos o número de vistos/guardados/palavras. 280M é uma **meta de palavras antes da tokenização**, não significa 280M BPE; não usar `sample` e não tratar ausência de output durante transferências iniciais como falha sem ver o processo.
- **ELTeC-por:** o script descarrega apenas os XML do nível 1 e verifica os hashes dos blobs antes de extrair. A fonte utiliza romances em domínio público com marcação CC BY 4.0; conferir atribuição.
- **CETEMPúblico 1.7:** download pela [Linguateca](https://www.linguateca.pt/cetempublico/index_info.html) após formulário. Guardar o ficheiro em `dados/corpus_ptpt/raw/CETEMPublico1.7.gz`. Não renomear o conteúdo SGML. **Antes de utilizar ou colocar no Kaggle, ler os termos de utilização, especialmente as cláusulas de investigação/desenvolvimento e comercialização.** Não presumir autorização para redistribuição só porque o dataset Kaggle é privado.
- **ParlaMint-PT:** descarregar o corpus PT em XML TEI não anotado através da [CLARIN](https://www.clarin.eu/parlamint) e colocar `*.xml` em `dados/corpus_ptpt/raw/parlamint_xml/`, evitando `.ana.xml`. Verificar a licença CC BY e atribuição para a versão descarregada.
- **Adamastor:** selecionar obras portuguesas comprovadamente em domínio público do [Projecto Adamastor](https://projectoadamastor.org/catalogo/), guardar EPUB em `dados/corpus_ptpt/raw/adamastor_epub/`. O pipeline lê a ordem de leitura EPUB e separa por obra.

Depois de obter manualmente CETEM/ParlaMint/Adamastor, converter os ficheiros locais, sem repetir Bagaço nem ELTeC:

```bash
python tools/corpus_ptpt/preparar_continuacao_400m.py recolher --fontes-locais
```

**Por omissão, a recolha Bagaço2 é generosa (280M palavras)** para poder atingir o objetivo mesmo que CETEMPúblico não possa ser utilizado. Se já tiveres todas as outras fontes disponíveis e autorizadas, podes reduzir a recolha inicial com `--palavras-alvo 170000000`; no entanto, a contagem real só fica conhecida no fim. O script **não sobrescreve** uma extração Bagaço2 já concluída: para mudar critérios usa uma versão/pasta nova e preserva o anterior.

## 3. Construir a release completa — tokenizer original de 8K

Quando os dados estiverem processados:

```bash
python tools/corpus_ptpt/preparar_continuacao_400m.py estado
python tools/corpus_ptpt/preparar_continuacao_400m.py preparar
```

O comando `preparar` executa, por ordem:
1. Merge de `processed/*.jsonl.gz` disponíveis, sem misturar histórias nem FairytaleQA.
2. Deduplicação exata e separação consistente treino/validação por grupo ou obra.
3. Contagem BPE com o **tokenizer.json do checkpoint final** (8000 IDs, EOS=2), com quotas até 400M tokens de corpus geral, não um tokenizer novo.
4. Mistura reprodutível entre origens com 64 shards, sem carregar o corpus completo na RAM, para evitar que a truncagem a 400M acrescente apenas as primeiras fontes.
5. Auditoria estrutural de IDs/grupos, hashes, fontes e fuga entre treino/validação.
6. Bloqueio se o **treino geral** possuir menos de **371 545 397 tokens reais**; nunca repete histórias ou inventa documentos para perfazer a meta.

Release: `dados/corpus_ptpt/release/geral_400m_v01/`. Relatório principal: `preparacao_400m.json`; saídas finais: `misturado/train.jsonl.gz` e `equilibrado/validation.jsonl.gz`.

**Se faltar corpus:** a release incompleta é preservada. Recolher fontes adicionais e usar nova pasta com `--release dados/corpus_ptpt/release/geral_400m_v02`. Evitar apagar/reutilizar a v01 sem guardar os relatórios.

A auditoria automática não garante que não existam quase duplicados nem valida integralmente a linguagem PT-PT ou os direitos; inspecionar amostras e fontes antes do treino.

## 4. Preparar o dataset Kaggle PRIVADO

**Só depois de confirmar as condições das origens para envio ao Kaggle**, executar:

```bash
python tools/corpus_ptpt/preparar_continuacao_400m.py kaggle --direitos-confirmados
```

Isto cria `dados/corpus_ptpt/kaggle_geral_400m_v01/` com:
- `train.jsonl.gz` (mistura reprodutível do corpus geral)
- `validation.jsonl.gz` (corpus geral reservado)
- `preparacao_400m.json`, `quota_report.json`, `mistura_report.json`, `auditoria_report.json`
- `dataset-metadata.json`, configurado para `eduardocatarino/tinyllm-ptpt-geral-400m-v01`

Criar o dataset privado (a opção **public** não é usada):

```bash
kaggle datasets create -p dados/corpus_ptpt/kaggle_geral_400m_v01
```

O upload usa o CLI Kaggle já autenticado. Não fazer `git add dados/` nem publicar textos ou modelos no repositório GitHub.

## 5. Arrancar o pré-treino integral no Kaggle

Notebook pronto:

[`02_continuacao_integral_400M_kaggle_v01.ipynb`](../../notebooks/ptpt/02_continuacao_integral_400M_kaggle_v01.ipynb)

Importar no Kaggle, ativar GPU, adicionar **somente**:
1. Output do treino anterior `notebook793e7e028b`, com `tokens_028454603` completo.
2. Dataset privado `eduardocatarino/tinyllm-ptpt-geral-400m-v01` criado no passo 4.

**Não adicionar novamente o dataset de histórias V3.** A fase atual já viu esses 28,45M tokens. O notebook descobre o checkpoint, preserva a arquitetura e o BPE8K, prepara blocos uint16 com as origens misturadas e recusa iniciar se não houver 371,545M tokens adicionais reais. **Mostra progresso com velocidade/ETA a cada 200 passos; antes do treino testa o checkpoint original e, em cada checkpoint novo, faz avaliações PT-PT curtas e guarda os resultados em `testes_checkpoints.jsonl`.**

Antes de executar, `RIGHTS_VERIFIED=True` e `QUALITY_REVIEW_APPROVED=True` apenas se efetivamente verificados. `RUN_FULL_TRAINING=True`. A execução escreve checkpoints **a cada 50M tokens adicionais**, respeitando melhor os limites de armazenamento do Kaggle; executa também **testes leves nos checkpoints** (loss/perplexidade num conjunto fixo e três histórias) e uma **avaliação integral da validação no fim**. Fazer `Save Version → Save & Run All`, com GPU.

**Notas operacionais:** o Kaggle documenta um limite de 12 h por sessão GPU e cerca de 20 GB de outputs. Se o treino não couber numa sessão, retomar a partir de um checkpoint da fase geral guardado e adicionado como Input, indicando `RESUME_PHASE_CHECKPOINT_DIR`. O código verifica hashes, arquitetura, parâmetros de batch e RNG. Confirmar no Output que cada checkpoint foi realmente publicado antes de depender dele.

## Fontes e condições de utilização

- [Bagaço2 HF](https://huggingface.co/datasets/duarteocarmo/fineweb2-bagaco2) — cartão indica licença ODC-BY do dataset agregado; os textos originais na Web podem estar sujeitos a outros direitos. Confirmar conformidade com o objetivo do modelo.
- [CETEMPúblico/Linguateca](https://www.linguateca.pt/cetempublico/index_info.html) — condições especiais e atribuição ao PÚBLICO. Confirmação individual.
- [ELTeC-por](https://github.com/COST-ELTeC/ELTeC-por) — textos em domínio público; marcação CC BY 4.0.
- [ParlaMint](https://www.clarin.eu/parlamint) — versões atuais CC BY; conferir os requisitos concretos da coleção portuguesa.
- [Projecto Adamastor](https://projectoadamastor.org/catalogo/) — analisar individualmente direitos das obras/edições.

As metas não são garantia de disponibilidade de textos reais: decide a contagem com o tokenizer BPE8K, após limpeza e deduplicação.
