# Experiência sequencial V3 — Kaggle

## Preparação local
```bash
cd ~/Documentos/Alunos/SmartLearning/tiny_v3/tinyLLM
git pull
python3 -m unittest discover -s tools/corpus_culinaria -p "test_tools_c1.py" -v
mkdir -p ~/kaggle_c1_v3
cp dados/culinaria/culinaria_c1_final.sqlite ~/kaggle_c1_v3/culinaria.sqlite
cp tools/corpus_culinaria/tools_c1.py ~/kaggle_c1_v3/
```
Se a base final já estiver instalada com o nome culinaria.sqlite, usa esse ficheiro em vez de culinaria_c1_final.sqlite. Confirma que é a versão final. Não publicar os dados ou pesos no GitHub.

## Kaggle
1. Cria um dataset privado com os dois ficheiros de ~/kaggle_c1_v3 (opcional para treino; necessário para demonstração SQLite).
2. Cria um notebook privado novo e importa notebooks/TinyLLM_PTPT_Tools_Multitarefa_V3.ipynb.
3. Adiciona o output do notebook llm-constru-o-400m e o dataset multitarefa-v2-pt-pt, bem como o dataset privado criado no passo 1.
4. Seleciona GPU T4. O código usa uma GPU; Internet não é necessária se todas as dependências estiverem instaladas.
5. Mantém M1_EXTERNAL e M2_EXTERNAL a None para uma reconstrução independente. M1 usa as cinco tarefas não classificatórias do V2; não é uma reprodução garantida do antigo treino tools. Só alterar caminhos externos após confirmar proveniência e separação dos splits.
6. Save Version > Save & Run All. Não apagar outputs nem substituir o notebook base.

## Resultados
Em /kaggle/working/experiencia_sequencial_v3:
- M1_tools/best: checkpoint de extração e resposta.
- M2_direto/best: referência multitarefa direta.
- M3_tools_multitarefa/best: inicializado obrigatoriamente com M1.
- comparison.json: comparação comum M0/M1/M2/M3.
- *_predictions.json: previsões para análise de erros.
- integration_demo.json: demonstração C1 se os ficheiros privados estiverem disponíveis e a receita selecionada for compatível.
- Cada treino guarda config_run.json, history.json e complete.json com hashes e proveniência.

Envia comparison.json, integration_demo.json se existir, e histories. Guarda os pesos nos outputs do Kaggle. Reutiliza o output da versão como input noutro notebook, configurando explicitamente os caminhos externos quando aplicável. A reutilização automática de etapas concluídas funciona no mesmo diretório de trabalho; não restaura o estado do otimizador de uma etapa interrompida.

## Limites
O teste V2 já foi observado e não é avaliação cega. O notebook valida hashes e duplicação exata/grupos, não certifica ausência de fuga semântica. Exact match não equivale a correção semântica. M3 usa LR 2e-5 e M2 5e-5: compara procedimentos, não isola exclusivamente o efeito do checkpoint inicial. O notebook tem implementação própria, não invoca o script V2 do dataset. Não foi executado em GPU pelo autor desta revisão. Confirmar autorização dos dados para treino antes de utilizar ou distribuir modelos.
