# Caderno de investigação — TinyLLM PT-PT
Estado de referência: 12/12/2026. Registo de continuidade, não artigo científico nem certificação de desempenho.

## Pergunta de investigação
Qual é o menor modelo de linguagem que, combinado com ferramentas verificáveis e conhecimento estruturado, consegue realizar tarefas úteis em português de Portugal, com recursos modestos? Separar qualidade do modelo, qualidade dos dados e qualidade da aplicação.

## Arquitetura e proveniência
- F_h512_L12, LlamaForCausalLM, 51 294 720 parâmetros, 12 blocos, hidden size 512, 8 cabeças, contexto 512, vocabulário BPE 8000.
- Pré-treino: 28 454 603 tokens de histórias e continuação até 400 milhões de tokens acumulados; 400M refere-se a tokens, não parâmetros. Ver [relatório de pré-treino](../ptpt/ESTADO_MODELO_400M_E_PASSAGEM_PARA_FINE_TUNING.md). Perplexidade não mede capacidade de seguir instruções.
- M5A: aprendizagem de ferramentas; M5B: treino multitarefa ABC. Não confundir com as experiências M1–M3 e C1/C2 anteriores (ver [histórico](../tinyslm_mvp/00_HISTORICO_E_DECISOES.md)).
- M6A: recuperação da classificação A–L, com treino parcial de quatro blocos finais e normalização; M6B: correção através de dados V3, mesmo número de parâmetros. Sem LoRA. Embeddings e cabeça de saída congelados. 
- O sistema conserva a receita selecionada na aplicação; não depende de o modelo memorizar receitas. SQLite e Python fornecem dados e cálculos.

## Contrato de intenções
| Classe | Intenção | Estado funcional |
|---|---|---|
| A | Lista completa de ingredientes | Ferramenta implementada |
| B | Ajuste da receita inteira (doses, dobro, metade) | Implementada; limites e confirmação |
| C | Comparar quantidade disponível de um ingrediente | Implementada; validar quantidade, unidade e ingrediente |
| D | Substituição | Futura |
| E | Etapas | Futura |
| F | Técnicas | Futura |
| G | Tempo | Futura |
| H | Temperatura | Futura |
| I | Fora do domínio | Encaminhar/recusar |
| J | Pedido não suportado | Encaminhar/recusar |
| K | Ambiguidade genuína | V2 experimental pede esclarecimento |
| L | Quantidade individual de um ingrediente | Futura; não confundir com C |

O conhecimento de uma intenção não implica que a ferramenta correspondente exista. O limite B nesta versão é de 1 a 12 pessoas; ajustes não persistem entre perguntas. Não usar como sistema autónomo geral.

## Cronologia e evidência
Valores abaixo transcritos dos resultados relatados nas sessões de trabalho; relatórios brutos permanecem locais/privados e devem ser recuperados antes de publicação científica. 
| Experiência | Resultado | Lição |
|---|---|---|
| MVP ABC V1 | 794 corretos, 94 falhas, 20 não avaliados / 908 | Avaliar separadamente tarefas e controlos |
| M5B integrado V3 | 1814/1889 (96,03%); 0/75 negativos | Um sistema competente em ABC pode encaminhar erradamente outros pedidos |
| Diagnóstico M5B A–K | 28/110; D–K 0/80 | Espaço de intenções fechado e distribuição de treino importam |
| M6A, teste histórico V2 | 1060/1173 (90,37%); M5B 238/1173 (20,29%) | Treino parcial recupera classificação, mas C/K continuam difíceis |
| M6B, teste sintético V3 | 1181/1200 (98,42%); macro-F1 98,41%; ABC 298/300; rejeição não-ABC 896/900 | Melhor desempenho no conjunto sintético; não é generalização independente |
| M6B, teste histórico V2 | 93,09% | Comparação na mesma partição histórica |
| M6B, regressão funcional V1 | 1710/1889 (90,52%); 69/75 negativos; 173 regressões em casos antes corretos; 0 erros técnicos | Desempenho do classificador não equivale a desempenho do produto |
| M6B V2 oracle | 1889/1889 (100%); classe/ação fornecida | Extração condicionada e ferramentas sem falhas no conjunto |
| M6B V2 contextual | 1884/1889 (99,74%); 75/75 negativos sem execução indevida; 0 erros técnicos | Recuperadas 179 falhas V1; cinco diferenças de esclarecimento |

M6B: melhor época 4 de 5, LR 5e-6, batch 16, seed 42, treino parcial (~15,73M parâmetros treináveis), vs M6A LR 2e-5. Replay histórico M5B 262/263, M6A 261/263, M6B 262/263; sonda de qualificadores M6B 17/20. Não inferir ausência global de regressão a partir do replay.

## Dados, auditorias e controlo de contaminação
M6 V2: 10 398 exemplos treino (6000 classificação e 4398 replay), 850 validação após quarentena, 1173 teste, piloto externo 60. M6 V3: auditoria de 8000 perguntas únicas, segunda revisão dirigida de 3788; 4559 classificações antigas selecionadas, 3991 novas, 4311 replay antigo, 150 extrações C novas. Total 13 011. Quotas A/B/C/D/E/F/G/H/I/J/K/L = 1000/500/1000/500/500/600/600/500/600/750/1000/1000. Validação revista 828, histórica 850, teste V3 1200 (100/classe), histórico 1173 e sonda 20. 
Geração V3: 562 chamadas concluídas (355 auditoria, 207 geração), 9 400 352 tokens entrada, 792 693 saída, 5 193 088 entrada em cache. Contagens reportadas não incluem necessariamente tentativas falhadas. Codex CLI, não confundir plafond com API. Cache preserva chamadas e permite retoma; limite de rondas também pode parar execução. 
Mesmo gerador e auditor, templates repetidos, etiquetas discutíveis e revisão humana pendente: não chamar gold independente. Normalização/deduplicação e filtros de similaridade lexical ajudam, não provam independência semântica. Manter teste final fora da escolha de checkpoint. Revisão cega de 120 perguntas proposta, não concluída.

## Regressão funcional: diagnóstico de dezembro
79 falhas A concentradas em duas elipses de lista; 55 falhas C encaminhadas para L/J/K/I; 3 B, 5 contagem, 31 casos ambíguos; 6 pedidos de compra tratados como lista. Total 179 erros, relatados em 65 perguntas distintas. Ausência de erros observados de cálculo nos casos executados não prova que os casos não encaminhados funcionem.
- Oracle: fornece a classe/ação esperada apenas no benchmark. Mede extração, guardas e execução, não classificação. Nunca usar em produção.
- Contextual: M6B A–L seguido de regras explícitas de intenção com receita selecionada; distingue compra de lista, suficiência de consulta individual, trata K. Não altera pesos nem guardas. Regras informadas pelos erros dos 1889 testes; reteste é diagnóstico, não prova independente.
- Comparação concluída: [relatório M6B V2](04_RESULTADOS_M6B_V2.md). Congelar V2, não treinar M6C nesta fase; cinco diferenças são pedidos K de esclarecimento. Próximo: contrastes novos e revisão humana independente. Manter M5B como referência; não promover M6B a produção sem validação.

## Mapa de execução e artefactos
| Finalidade | Código / localização |
|---|---|
| Pré-treino PT-PT | [notebooks/ptpt](../../notebooks/ptpt/) |
| Treino ABC | [notebook piloto](../../notebooks/TinyLLM_PTPT_Treino_ABC_Piloto_V1.ipynb) |
| Diagnóstico | [diagnosticar_classificador_m5b.py](../../tools/corpus_culinaria/diagnosticar_classificador_m5b.py) |
| Preparação V3 | [preparar_m6_v3_codex.py](../../tools/corpus_culinaria/preparar_m6_v3_codex.py) |
| M6A / M6B | [M6A](../../notebooks/TinyLLM_PTPT_M6A_Kaggle.ipynb) / [M6B](../../notebooks/TinyLLM_PTPT_M6B_Kaggle.ipynb) |
| MVP original | [V3 integrado](../../tools/corpus_culinaria/mvp_abc_integrado_v3.py) |
| Regressão | [V1](../../tools/corpus_culinaria/mvp_abc_m6b_regressao_v1.py) / [V2](../../tools/corpus_culinaria/mvp_abc_m6b_regressao_v2.py) |

Local: ambiente Conda tinyllm-mvp; modelos/m5b_abc, modelos/m6b_abc; base dados/culinaria/culinaria.sqlite; configuração congelada relatorios_locais/mvp_abc_massivo_v3/config.json; resultados M5B relatorios_locais/mvp_abc_integrado_v3_exec2; M6B V1 relatorios_locais/mvp_abc_m6b_regressao_v1; V2 relatorios_locais/mvp_abc_m6b_v2_oracle e _contextual. Kaggle: /kaggle/working/m6a_run/best e /kaggle/working/m6b_run/best. Guardar versões com outputs, ZIP do melhor modelo e backup local; persistência interativa não substitui backup. Hash novo após repetir treino deve ser validado, nunca desativar guardas.
- SHA256 M5B: b3259f120f1af99e4b9a4181cfa4ef1f3da25844a8bd5ec834137b5e6dcf0932
- SHA256 M6B: a8f3d5ef223d194d236f7d28ec2a31a915f86c54a1e4600ad11d69ac8326abe7
- Tokenizer: e7da31235ce7a28f52d45797ed68fd453072b904ab6d755844f50fe9cdfb550b
- Configuração congelada: 5ae22fe37051ade52344d30b12bdad75081179791c24366d0f2380de931a8405

## Modelo de registo para cada experiência futura
Data e ID; pergunta de investigação; hipótese; versão/commit; hashes e origem dos dados e pesos; licenças; ambientes e versões; parâmetros; comandos; partições; métricas e denominadores; tempos e recursos; exemplos anonimizados; falhas e regressões; interpretação e limites; decisão; próxima ação; localização privada dos resultados. Separar sempre preparado / executado / validado / aprovado para publicação.

## Holdout exploratório concluído (12/12/2026)
Ver [resultados e decisão](06_RESULTADOS_HOLDOUT_M6B.md). M6B puro 258/300 classificações; contextual 253/300. Não promover V2. Próximo: isolar tratamento K, ranking de parâmetros e guardas B/C, preservando a segurança; decidir treino apenas após diagnóstico.

## Decisão após discussão do holdout
[Prioridade à cobertura e recuperação de diálogo](07_ESTRATEGIA_COBERTURA_E_RECUPERACAO.md). Suspender otimização isolada ABC e novo treino até avaliação global. Primeiros contratos L/E/G/H/F/D publicados; testar localmente e integrar modelo.
