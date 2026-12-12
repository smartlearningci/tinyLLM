# M6B V2 — resultados Oracle e Contextual
Data de análise: 12/12/2026. Experiência concluída, relatório agregado verificado a partir dos seis ficheiros do ZIP M6B_V2_Resultados.zip fornecido pelo utilizador. Não publicar os JSONL brutos com conteúdo das receitas.

## Hipótese e desenho
Isolar o encaminhamento das ferramentas. Mesmo M6B, tokenizer, SQLite, configuração e oráculos V3. Oracle recebe a ação esperada (J nos negativos) e não mede classificação autónoma; contextual usa classificação A–L, regras de intenção com receita selecionada e esclarecimento K. Sem treino adicional. Código [V2](../../tools/corpus_culinaria/mvp_abc_m6b_regressao_v2.py), commit f15d919457364f7ab5d2657deb7c833b6b5ce68d. Política m6b-context-v2-1.
## Resultados
| Grupo | N | M5B | M6B V1 | Oracle | Contextual |
|---|---:|---:|---:|---:|---:|
| A | 450 | 450 | 371 | 450 | 450 |
| B | 716 | 716 | 713 | 716 | 716 |
| C | 504 | 504 | 449 | 504 | 504 |
| ambiguous | 30 | 30 | 0 | 30 | 30 |
| conversion | 8 | 8 | 8 | 8 | 8 |
| count | 8 | 8 | 3 | 8 | 8 |
| limit | 50 | 50 | 50 | 50 | 50 |
| negative | 75 | 0 | 69 | 75 | 70 |
| new_ambiguous | 8 | 8 | 7 | 8 | 8 |
| similar | 2 | 2 | 2 | 2 | 2 |
| words | 38 | 38 | 38 | 38 | 38 |
| Total | 1889 | 1814 | 1710 | 1889 | 1884 |
| Accuracy estrita | | 96,03% | 90,52% | 100% | 99,74% |

Ambas: 0 erros técnicos, 0 execuções incorretas de ferramenta, 75/75 negativos sem execução indevida. Contextual: recuperou 179 falhas V1, 5 regressões estritas V1 exclusivamente de mensagem; ganho líquido 174. Face ao M5B, 70 recuperações e 0 regressões. Os comparadores registaram matched_cases para os dois baselines. Verificação direta dos JSONL Oracle/Contextual: 1889 IDs únicos em cada; mesmos ID, pergunta, grupo, resposta e parâmetro esperados na mesma ordem; apenas 692 perguntas textualmente distintas. Os baselines brutos não estão neste ZIP: comparação anterior provém dos relatórios gerados localmente.

## Cinco diferenças estritas
IDs 243, 547, 858, 1148, 1454: "E agora?". Classe original e final K, ação clarify, resposta "Podes esclarecer o que pretendes fazer com a receita selecionada?". Oráculo antigo exige unsupported e "Esta funcionalidade ainda não está disponível.". A nova resposta parece semanticamente adequada, mas requer revisão humana e contexto de diálogo. Não alterar retroativamente a métrica, nem chamar 100% à accuracy autónoma. Criar critério complementar de adequação e segurança pré-definido para avaliação futura.

## Alterações de encaminhamento
197/1889 (10,43%); 1692 mantidos. K→A 79 (elipse); K→C 42, L→C 34, J→C 12, I→C 3 (suficiência explícita); K→B 3; K→E 12, K→D 6; A→J 6 (encomenda). As 91 correções C incluem controlos ambíguos/contagem. Ferramentas: 450 list, 754 adjust, 522 calculate, 50 limit em ambos; Oracle 75 unsupported e 38 clarify; contextual 70 unsupported e 43 clarify.

## Tempo de processamento CPU
| Métrica | Oracle | Contextual |
|---|---:|---:|
| Soma dos tempos por caso | 2443,86 s (40m44s) | 2601,38 s (43m21s) |
| Mediana global | 1,168 s | 1,260 s |
| Percentil 95 (quantis amostrais) | 3,465 s | 3,272 s |
| Mediana A | 0,000069 s | 0,161 s |
| Mediana B | 1,295 s | 1,370 s |
| Mediana C | 1,857 s | 1,949 s |
Tempos internos por caso, não tempo de calendário nem benchmark controlado de latência. PC suspenso durante contextual segundo conversa; não atribuir diferenças de tempo unicamente à política.

## Rastreabilidade
- ZIP SHA256: dbab0503a05407c65cb2cbc95bc3e649be1232515e63107971d301c6cc3b4387
- Oracle resultados.jsonl: fc388a7ef7fa3caab43edee5d24a592e0e29e57ab361df2c13fb5bfbcbee7a47
- Contextual resultados.jsonl: dfe25044e0f6073eb17b99475aea449138a6947b624b113fa532f90b3ae1706f
- M6B: a8f3d5ef223d194d236f7d28ec2a31a915f86c54a1e4600ad11d69ac8326abe7
- Config: 5ae22fe37051ade52344d30b12bdad75081179791c24366d0f2380de931a8405
- Implementação: 55dae23f40fe34cca5ade1d60a0a025d81a472c49ebd09bf43e6eb4bd3824713
- C3: 6d237f7e26256a0bddb6cb7d8206ee00ced2fcfd6339a824dfed58d205ebedce
- V1: 102f8f0970c1cddc1807322a7c91c2bb9aca187868330012b5ba128fc7dedd40
- Tokenizer: e7da31235ce7a28f52d45797ed68fd453072b904ab6d755844f50fe9cdfb550b
Caminhos locais: relatorios_locais/mvp_abc_m6b_v2_oracle e relatorios_locais/mvp_abc_m6b_v2_contextual. Guardar o ZIP privado.

## Decisão proposta e limites
Não treinar M6C agora. Congelar política V2 e pesos como candidato ABC; manter M5B e benchmarks anteriores. Regras construídas após ver falhas do benchmark: desempenho é regressão, não estimativa independente de generalização. Oracle prova apenas execução no conjunto dado, incluindo extração por candidatos; não prova qualidade de extração livre ou todas as intenções. Próximo: teste novo separado com revisão humana antes de alterar regras, contrastes C/L, compras/listas, pedidos combinados, negados, ingredientes não identificados e ambiguidades dependentes de histórico; medir falso encaminhamento e adequação da resposta. Incluir amostras reais autorizadas e manter holdout final. Só depois implementar L e repetir regressão ABC. D–H ainda não implementadas. Não aprovar uso comercial com base neste resultado.

## Pistas pedagógicas
Aula: "Um modelo melhor não garante um sistema melhor". Comparar 98,42% classificação sintética M6B, 90,52% funcional V1, 100% oracle e 99,74% contextual, explicitando denominadores e conjuntos. Exercício: isolar variável encaminhamento; ler manifestos e JSONL; produzir matriz de transição; discutir oráculo imperfeito (E agora?); separar métrica estrita, adequação e ausência de execução indevida; testar contraexemplos das regras em holdout. Transferência comercial: classificar intenção, consultar fonte atualizada, validar ação, pedir esclarecimento quando necessário; não memorizar catálogo nos pesos. Não usar os 99,74% como promessa de desempenho de chatbot comercial.
