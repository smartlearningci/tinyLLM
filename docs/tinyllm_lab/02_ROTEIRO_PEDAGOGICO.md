# Roteiro pedagógico — Smart Learning AI Lab
Proposta de formação, 12/12/2026. Em português de Portugal, com notebooks, exercícios, resultados reproduzíveis e avaliação. Não é ainda um curso publicado.

## Princípio pedagógico
Ensinar o ciclo completo de engenharia de IA, não apenas comandos de fine-tuning. O aluno formula uma hipótese, executa uma experiência pequena, mede, interpreta, regista e decide. Mostrar também falhas reais e correções. Não apresentar resultados sintéticos como prova de fiabilidade comercial.

## Curso 1 — Constrói o teu próprio Small Language Model (15–20 h indicativas)
| Unidade | Objetivos / prática | Evidência ou material |
|---|---|---|
| 1. SLM e arquitetura | Tokens, embeddings, atenção, parâmetros vs tokens de treino; calcular memória FP32/FP16/INT8 | TinyLLM 51,3M; 400M tokens não parâmetros |
| 2. Tokenizer | Treinar BPE em PT-PT; medir segmentação, contexto, etiquetas A–L de um token | Notebooks PT-PT |
| 3. Corpus | Qualidade, direitos, normalização, deduplicação, partições e contaminação | Corpus de histórias e português geral |
| 4. Pré-treino | Causal LM, loss/perplexidade, checkpoints; mini execução acessível | Notebooks de pré-treino e continuação |
| 5. SFT | Prompt/completion, mascaramento da loss, EOS, tarefas distintas | M5A/M5B |
| 6. Ferramentas | Classificação, extração, SQLite, cálculo Python, resposta determinística | MVP ABC |
| 7. Fine-tuning parcial | requires_grad, AdamW, replay, regressão, seleção por validação | M6A/M6B |
| 8. Dados sintéticos | Gerar em lotes, auditar sem etiqueta, cache, retoma, conflitos semânticos | V3 Codex; exercício pequeno e alternativa offline |
| 9. Avaliação | Accuracy, macro-F1, matriz de confusão, confiança absoluta/relativa, recall, rejeição | Relatórios M6 |
| 10. Engenharia de falhas | Oracle vs contextual, testar limites, comparar por caso | Regressão 1889; V2 |
| 11. Otimização | Quantização, memória real, latência CPU, throughput | Por implementar e medir |
| 12. Projeto final | API, interface, documentação, segurança, defesa do relatório | Por implementar |

**Caso pedagógico central:** M6B 98,42% no teste sintético V3 e 90,52% no benchmark funcional; M5B 96,03% no mesmo benchmark. Perguntar: por que razão? Distinguir conjuntos e métricas; descobrir erros de encaminhamento; medir oracle e contextual. Resultados observados: 100% oracle (encaminhamento fornecido), 99,74% contextual; cinco diferenças estritas de esclarecimento, 75/75 negativos sem execução indevida. Ver [relatório e exercício de avaliação](04_RESULTADOS_M6B_V2.md). Mostrar que melhorar a loss não garante melhorar o produto. A V2 não é uma avaliação independente porque foi desenhada a partir de falhas conhecidas.

## Curso 2 — Fine-tuning de modelos pequenos (12–16 h indicativas)
Usar o mesmo caso de negócio e avaliação congelada para comparar TinyLLM com candidatos Gemma, Qwen e eventualmente outros. Escolher versões concretas, licenças e recursos disponíveis quando a experiência começar; não assumir permissões de redistribuição.
- Baseline de modelos pré-treinados e instruction-tuned; chat templates e tokenizers diferentes.
- SFT completo versus parcial, LoRA e QLoRA; número de parâmetros efetivamente treináveis, precisão e memória.
- Partições de treino/validação/teste e comparação justa: mesma tarefa, exemplos e oráculos, adaptações de formato declaradas, orçamento de treino registado, várias seeds se viável.
- Quantização e execução local; medir RAM/VRAM, latência p50/p95, tokens/s, tamanho, exatidão e regressões.
- Ferramentas, saída estruturada e validação; não confundir texto plausível com execução correta.
Projeto final: justificar o modelo mais pequeno que satisfaz requisitos de uma aplicação, com evidência, custos e limitações. Não existe vencedor pré-determinado.

## Curso 3 — Assistentes especializados para empresas (10–15 h indicativas)
Caso prático: primeira abordagem comercial da Smart Learning, com adaptações Educar+ e Sci2Kids. Contrato de intenções, catálogo/FAQ atualizável, recuperação de conhecimento, ferramentas, recolha mínima de contactos, encaminhamento humano, proteção de dados, API, interface, avaliação funcional, monitorização e manutenção. Usar dados fictícios ou autorizados no curso, nunca conversas reais identificáveis por defeito.

## Padrão obrigatório para cada aula/notebook
- Título, duração estimada, pré-requisitos, objetivos mensuráveis, esquema da arquitetura.
- Ambiente reproduzível, comandos copiáveis e dados de pequena dimensão; especificar custos e limites. Não exigir uma quota Codex ou GPU paga sem alternativa.
- Explicação em PT-PT, exemplo resolvido, prática guiada, desafio autónomo, resolução e critérios de avaliação.
- Secção de erros frequentes: output Kaggle vazio, hash errado, contexto excedido, etiqueta ambígua, duplicados, quota versus limite de rondas, comparação de métricas incompatíveis.
- Resultados reais identificados como tais, valores hipotéticos identificados como exemplos, código testado separado do código apenas preparado.
- Ficheiros gerados, instruções de retoma e backup, referências, versões e direitos de uso.

## Avaliação dos participantes
Proposta: 20% dados e metodologia, 25% treino/implementação, 30% avaliação e diagnóstico, 15% reprodutibilidade, 10% segurança e documentação. Exigir relatório curto, notebook executável e interpretação das falhas. Não avaliar apenas accuracy. 
## Publicação
Primeira edição em português; versão inglesa após validação. Udemy ou plataforma semelhante para alcance, plataforma Smart Learning para controlo e formação síncrona/empresarial para acompanhamento. Confirmar regras e condições de cada plataforma na data de publicação. 
Antes de publicar: revisão pedagógica, teste com participantes piloto, licenças de código/modelos/corpora e uso de material gerado, remover dados pessoais e segredos, produzir dataset didático próprio quando necessário. Não publicar pesos ou dados sem autorização.

## Aula de ablação — resultado observado
[Holdout M6B](06_RESULTADOS_HOLDOUT_M6B.md): 4 correções e 9 regressões de classe; 43 ganhos funcionais por mensagem K. Em 20/21 falhas B/C com classe correta, top-1 do ranking era o parâmetro esperado. Exercício: separar compreensão, extração, seleção, execução e adequação da resposta. Não usar os 300 casos como holdout futuro.

## Recuperação de diálogo e aprendizagem com feedback
[Referências e plano](07_ESTRATEGIA_COBERTURA_E_RECUPERACAO.md). Estudar abstenção, esclarecimento, SFT de correções, preferências e métricas multi-turno. Não confundir feedback de utilidade com validação factual.
