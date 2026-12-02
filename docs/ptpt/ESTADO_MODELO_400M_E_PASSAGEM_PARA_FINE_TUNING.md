# TinyLLM PT-PT — estado do modelo 400M, passagem para fine-tuning e download

**Atualizado em 02/12/2026.** O pré-treino e a avaliação independente foram concluídos. A preparação do dataset de fine-tuning decorre noutra sessão.

**O GitHub guarda o código, os notebooks e este documento. Os pesos efetivos estão no output privado do Kaggle**, não no GitHub.

## 1. Prompt para copiar para a outra sessão de ChatGPT

~~~text
Quero continuar o projeto TinyLLM PT-PT e o dataset de fine-tuning de instruções/culinária que estamos a construir nesta sessão. Não reinicies o pré-treino e não assumas que o dataset de SFT já está concluído. Considera o trabalho efetivamente realizado nesta sessão e integra estes resultados do treino do modelo.

IDENTIFICAÇÃO E ARQUITETURA
- Repositório: https://github.com/smartlearningci/tinyLLM
- Modelo: F_h512_L12, arquitetura LlamaForCausalLM.
- 51.294.720 parâmetros; 12 camadas; hidden size 512; 8 cabeças de atenção; contexto 512 tokens; tokenizer BPE PT-PT de 8.000 tokens.
- Tokenizer SHA-256: e7da31235ce7a28f52d45797ed68fd453072b904ab6d755844f50fe9cdfb550b.

PRÉ-TREINO CONCLUÍDO
- Fase inicial de histórias PT-PT: 28.454.603 tokens; checkpoint tokens_028454603.
- Continuação do MESMO modelo sem reinicialização dos pesos nem alteração do tokenizer: mais 371.545.397 tokens de português geral.
- Total final: 400.000.000 tokens acumulados; checkpoint tokens_400000000.
- Composição dos tokens realmente consumidos na continuação: 216.510.312 Bagaço2; 142.676.259 CETEMPúblico; 12.358.826 ELTeC-por.
- Dataset geral privado: eduardocatarino/tinyllm-ptpt-geral-400m-v01.
- O utilizador referiu ter autorização por email para o CETEMPúblico; confirmar sempre o âmbito da utilização autorizada.
- Treino completo na GPU T4 do Kaggle, com checkpoints intermédios a cada 50M tokens adicionais e testes curtos.

MODELO FINAL: ONDE ESTÁ
- Notebook Kaggle de treino: https://www.kaggle.com/code/eduardocatarino/llm-constru-o-400m
- Diretório na execução que treinou o modelo:
  /kaggle/working/tinyllm_ptpt_continuacao_400M_v01/runs/F_h512_L12/checkpoints/tokens_400000000/
- Diretório se o output desse treino for anexado como input a outro notebook Kaggle:
  /kaggle/input/notebooks/eduardocatarino/llm-constru-o-400m/tinyllm_ptpt_continuacao_400M_v01/runs/F_h512_L12/checkpoints/tokens_400000000/
- O checkpoint contém model.safetensors, config.json, tokenizer.json e outros ficheiros de configuração, além do training_state.pt da fase de pré-treino.
- Para COMEÇAR um novo fine-tuning supervisionado, carregar os pesos model.safetensors, config e tokenizer do checkpoint final. O training_state.pt (optimizer/scheduler antigo) não é necessário para esse novo treino.
- Pasta recomendada no PC depois do download: modelos/ptpt_400m_final/.

RESULTADOS DE AVALIAÇÃO
- Validação integral no fim do treino: loss 2,229744; perplexidade 9,297486; 1.868.772 tokens previstos.
- Avaliação independente nos MESMOS 128 blocos de texto geral:
  - Modelo inicial de 28,45M tokens: loss 5,384960; perplexidade 218,101.
  - Modelo final de 400M tokens: loss 2,795539; perplexidade 16,371.
- Não comparar estes números diretamente com perplexidade de outros conjuntos de validação, designadamente histórias, porque são domínios/amostras diferentes.
- Os textos gerados já revelam padrões do português, mas ainda têm repetição, falta de coerência e receitas com erros. O modelo ainda NÃO foi afinado para seguir instruções. Testes com prompts de instrução são exploratórios.

PRÓXIMO OBJETIVO NESTA SESSÃO
1. Continuar o dataset de fine-tuning PT-PT que já estamos a construir; não substituir o que existe por um dataset inventado.
2. Priorizar exemplos de alta qualidade: pedidos/respostas simples, culinária, receitas com ingredientes, quantidades e passos corretos, perguntas frequentes e reformulação de pedidos.
3. Definir formato para SFT, manter PT-PT consistente, deduplicar, verificar licenças e separar treino/validação/teste.
4. Respeitar contexto máximo de 512 tokens por exemplo ou adotar estratégia explícita de truncagem que não destrua a resposta.
5. Manter a arquitetura e tokenizer existentes; usar tokens_400000000 como ponto de partida do fine-tuning.
6. Escolher 5 a 10 tarefas fixas e reais para comparar o comportamento antes/depois do SFT (por exemplo, receitas simples e lista de ingredientes). Não confundir perplexidade com capacidade de instruções.
7. Começar com um MVP e validar na prática antes de acrescentar funcionalidades complexas. Guardar checkpoints e resultados.

Documento completo: https://github.com/smartlearningci/tinyLLM/blob/main/docs/ptpt/ESTADO_MODELO_400M_E_PASSAGEM_PARA_FINE_TUNING.md

Diz-me o que já existe no dataset desta sessão, o que falta auditar e qual é o próximo passo concreto para preparar o fine-tuning do modelo final.
~~~

## 2. Localizações de referência

| Item | Caminho ou ligação |
|---|---|
| Código e notebooks | https://github.com/smartlearningci/tinyLLM |
| Pré-treino das histórias | notebooks/ptpt/00_pre_treino_base_kaggle_v01.ipynb |
| Continuação monitorizada | notebooks/ptpt/02_continuacao_integral_400M_kaggle_monitorizada_v02.ipynb |
| Avaliação independente | notebooks/ptpt/03_avaliacao_independente_400M_kaggle_v01.ipynb |
| Kaggle do modelo final | https://www.kaggle.com/code/eduardocatarino/llm-constru-o-400m |
| Checkpoint final no Kaggle | /kaggle/working/tinyllm_ptpt_continuacao_400M_v01/runs/F_h512_L12/checkpoints/tokens_400000000/ |
| Checkpoint final como input no Kaggle | /kaggle/input/notebooks/eduardocatarino/llm-constru-o-400m/tinyllm_ptpt_continuacao_400M_v01/runs/F_h512_L12/checkpoints/tokens_400000000/ |
| Pasta recomendada no PC | modelos/ptpt_400m_final/ |

## 3. Descarregar APENAS o checkpoint final para o PC (Ubuntu)

O ambiente Conda tinyslm-ptpt já foi utilizado com a CLI Kaggle autenticada. Se não estiveres na raiz do repositório, começa por entrar na pasta. **Antes de atualizar, verifica alterações locais**:

~~~bash
cd ~/Documentos/Alunos/SmartLearning/tiny_v3/tinyLLM
conda activate tinyslm-ptpt
git status --short
git pull --ff-only
~~~

Verifica o treino e a listagem de ficheiros; o identificador correto do notebook é **eduardocatarino/llm-constru-o-400m**:

~~~bash
kaggle kernels status eduardocatarino/llm-constru-o-400m
kaggle kernels files eduardocatarino/llm-constru-o-400m --page-size 200 | grep -E 'tokens_400000000|model.safetensors'
~~~

Depois tenta descarregar apenas os ficheiros essenciais do checkpoint final (não as dezenas de ficheiros de todos os checkpoints, nem os corpora):

~~~bash
mkdir -p modelos/_kaggle_400m

kaggle kernels output eduardocatarino/llm-constru-o-400m \
  -p modelos/_kaggle_400m \
  --file-pattern '.*tokens_400000000/(model\.safetensors|config\.json|tokenizer\.json|tokenizer_config\.json|special_tokens_map\.json|generation_config\.json|metrics\.json)$'
~~~

A opção --file-pattern usa uma expressão regular e está documentada na CLI oficial do Kaggle:
https://github.com/Kaggle/kaggle-cli/blob/main/docs/kernels.md

**Confirmar os ficheiros realmente descarregados:**

~~~bash
find modelos/_kaggle_400m -type f -name model.safetensors -print
~~~

Se houver exatamente **um** model.safetensors pertencente ao checkpoint final, coloca os ficheiros da mesma pasta num local estável:

~~~bash
CKPT="$(find modelos/_kaggle_400m -type f -name model.safetensors -printf '%h\n' | head -n 1)"
test -n "$CKPT" || { echo "ERRO: modelo não encontrado"; exit 1; }
mkdir -p modelos/ptpt_400m_final
cp -n "$CKPT"/* modelos/ptpt_400m_final/
~~~

Valida obrigatoriamente:

~~~bash
python - <<'PY'
from pathlib import Path
p = Path("modelos/ptpt_400m_final")
for nome in ("model.safetensors", "config.json", "tokenizer.json"):
    f = p / nome
    assert f.is_file() and f.stat().st_size > 0, f"ERRO: falta {f}"
    print(f"OK: {f} ({f.stat().st_size:,} bytes)")
print("MODELO FINAL DESCARREGADO.")
PY
~~~

Se os ficheiros não aparecerem, **não considerar o download concluído**. Voltar à listagem de output, verificar se o padrão de caminhos apresentado pela tua versão de Kaggle CLI é diferente e não fazer download completo às cegas.

Para guardar também o estado do optimizer/scheduler do pré-treino (opcional, não necessário para um SFT novo):

~~~bash
kaggle kernels output eduardocatarino/llm-constru-o-400m \
  -p modelos/_kaggle_400m \
  --file-pattern '.*tokens_400000000/training_state\.pt$'
~~~

**Alternativa web:** abrir https://www.kaggle.com/code/eduardocatarino/llm-constru-o-400m, aceder ao separador Output e navegar até a pasta checkpoints/tokens_400000000 para obter os ficheiros individuais. Não é necessário descarregar o corpus de 400M.

## 4. Carregamento técnico mínimo no PC

Com torch, transformers 4.x, tokenizers e safetensors instalados no ambiente, depois de concluído o download:

~~~bash
python - <<'PY'
from pathlib import Path
from transformers import LlamaForCausalLM, PreTrainedTokenizerFast
p = Path("modelos/ptpt_400m_final")
tok = PreTrainedTokenizerFast.from_pretrained(str(p), local_files_only=True)
model = LlamaForCausalLM.from_pretrained(str(p), local_files_only=True)
n = sum(w.numel() for w in model.parameters())
print("Tokenizer:", len(tok), "| Parâmetros:", n)
assert len(tok) == 8000 and n == 51294720
print("CHECKPOINT 400M CARREGADO.")
PY
~~~

Isto **não treina** nem prova capacidade de instruções: confirma que os pesos e o tokenizer podem ser carregados.

## 5. Resultados e próximos passos

- **Pré-treino integral concluído:** 400.000.000 tokens acumulados, 51.294.720 parâmetros, 6,71 horas de fase geral.
- **Validação integral:** loss 2,229744, perplexidade 9,297486 sobre 1.868.772 tokens previstos.
- **Avaliação independente comparável em 128 blocos da mesma validação geral:** PPL 218,101 antes vs 16,371 depois.
- **Estado funcional:** narrativas e receitas ainda apresentam repetição e incoerências; o pré-treino não equivale a fine-tuning de instruções.
- **Próxima fase:** continuar e auditar o dataset de SFT na outra sessão, sem repetir o pré-treino e sem refazer tokenizer/arquitetura.
- **Licenciamento:** o utilizador comunicou que recebeu autorização por email para CETEMPúblico; respeitar o âmbito da autorização e rever direitos de quaisquer outros dados.

Não guardar pesos grandes no GitHub por engano, nem iniciar o SFT com o checkpoint inicial de 28,45M quando já existe o final de 400M.
