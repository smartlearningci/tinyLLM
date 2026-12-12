# TinyLLM Lab — ponto de continuidade
Atualizado em 12/12/2026. Este é o índice para transformar a investigação TinyLLM em tecnologia reutilizável e formação. Manter documentação em português de Portugal.

- [Caderno de investigação e resultados](01_CADERNO_DE_INVESTIGACAO.md): histórico, contratos, decisões, evidência, limitações, caminhos e experiência em curso.
- [Roteiro pedagógico](02_ROTEIRO_PEDAGOGICO.md): três cursos, objetivos, práticas, avaliação e material existente.
- [Roteiro de produto](03_ROTEIRO_PRODUTO.md): primeira abordagem comercial Smart Learning, Educar+ e Sci2Kids, motor comum, etapas e critérios.

- [Resultados M6B V2 — Oracle e Contextual](04_RESULTADOS_M6B_V2.md): 100% diagnóstico e 99,74% estrito contextual, cinco diferenças de esclarecimento, próximos testes independentes.

- [Protocolo de perguntas novas M6B](05_PROTOCOLO_HOLDOUT_M6B.md): 300 candidatos, auditoria, revisão cega, comparação dos três sistemas e critérios pré-definidos.

- [Resultados do holdout M6B](06_RESULTADOS_HOLDOUT_M6B.md): 900 testes; M6B puro 86% de classificação, V2 84,33%; regras introduzem regressões; diagnóstico das guardas B/C.

## Retomar o trabalho
Ponto atual: holdout exploratório concluído. Não promover V2; conservar todos os checkpoints e resultados. Próximo: separar tratamento K e diagnosticar seleção de parâmetros B/C antes de decidir M6C ou implementar L. Os 300 casos passam a diagnóstico/regressão; reservar novo teste independente com revisão humana.

## Regra de continuidade
Em cada marco futuro, atualizar o caderno com o resultado observado, hipótese, versão, hashes, comandos, limitações e próxima decisão. Acrescentar ao roteiro pedagógico uma pista de aula, exercício ou falha instrutiva, e ao roteiro de produto os impactos relevantes. Guardar resultados brutos, pesos e dados localmente/privadamente, não no GitHub por defeito. O índice não implica trabalho automático entre conversas: é o ponto de partida para as próximas sessões.
