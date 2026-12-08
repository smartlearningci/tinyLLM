# TinyLLM PT-PT — avaliação massiva ABC V1

100 receitas, 908 consultas, 0 erros técnicos. Checkpoint M5b validado por SHA256.

| Grupo | Total | Respostas corretas | Mediana (s) |
|---|---:|---:|---:|
| A | 300 | 300 | 0,106 |
| B | 473 | 454 | 0,637 |
| C | 6 | 6 | 3,982 |
| Limites | 34 | 34 | 0,642 |
| Pedidos não suportados | 50 | 0 | 0,838 |
| Números por extenso | 25 | 0 | 0,522 |
| Ambiguidade | 20 | Não avaliados | 1,530 |

794 respostas corretas, 94 falhas, 20 não avaliadas. Classificação ABC suportada: 779/779. A/B não usam geração redundante de listas. Cobertura C e auditoria independente B insuficientes; perguntas repetidas e sem auditoria de sobreposição com treino. Não interpretar como estimativa de desempenho geral.

## Relatório HTML com receitas originais

O visualizador [visualizar_mvp_abc.py](../tools/corpus_culinaria/visualizar_mvp_abc.py) permite consultar doses, ingredientes e preparação de cada receita, juntamente com a pergunta, resposta esperada, resposta obtida e diagnóstico. Verifica o SHA256 da base de dados antes de recuperar as receitas.

```bash
python tools/corpus_culinaria/visualizar_mvp_abc.py relatorios_locais/mvp_abc_massivo_v1 --db dados/culinaria/culinaria.sqlite
xdg-open relatorios_locais/mvp_abc_massivo_v1/relatorio.html
```

Os ficheiros de resultados e o HTML completo contêm conteúdo da base de dados de origem, cujas permissões de publicação não foram verificadas. Manter esses ficheiros localmente/privadamente. Este relatório público contém apenas métricas agregadas e instruções.
