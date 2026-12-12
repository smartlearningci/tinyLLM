# Roteiro de produto — assistentes comerciais Smart Learning, Educar+ e Sci2Kids
Proposta acordada em 12/12/2026. Objetivo: reutilizar a metodologia TinyLLM numa tecnologia de primeira abordagem comercial, com possibilidade de formação e consultoria. Nenhum chatbot comercial está ainda validado ou publicado.

## Arquitetura proposta
Um motor comum de interpretação e encaminhamento; configuração por marca, sessão e idioma; catálogo e conhecimento separados por marca; ferramentas autorizadas por intenção; validador de parâmetros e resultados; respostas fundamentadas; fallback e contacto humano. API backend e widget web. Avaliar um modelo condicionado pela marca versus modelos especializados separados. Começar com versão simples determinística e medir o benefício real do fine-tuning. Não presumir que o M6B culinário responde corretamente sobre serviços.

| Marca | Primeira abordagem pretendida |
|---|---|
| Smart Learning | Formação, modalidade, necessidades da empresa, participantes, calendário e pedidos de orçamento |
| Educar+ | Ano, disciplina, modalidade, disponibilidade, aula experimental e encaminhamento |
| Sci2Kids | Atividades, kits, idades, produtos, festas e pedidos de contacto |

Preços, horários, stock, vagas, condições e certificações devem vir de dados atualizados e aprovados. Nunca inventar compromissos, aceitar pagamentos ou confirmar reservas sem autorização e confirmação do sistema. Recolher apenas os dados de contacto necessários e encaminhar com transparência. Para crianças, privilegiar interlocutor adulto, evitar recolha desnecessária de dados de menores.

## Plano por fases e critérios de passagem
1. Diagnóstico culinário oracle/contextual concluído: [100% e 99,74% no benchmark](04_RESULTADOS_M6B_V2.md). Faltam revisão humana e contrastes novos; não transferir estas métricas para o atendimento comercial.
2. Extrair núcleo genérico: contrato de intenções, adaptadores de ferramentas, validação, logs, avaliação e testes. Preservar aplicação culinária como caso de ensino.
3. Piloto Smart Learning: inventariar fontes oficiais internas, FAQ, mapa de intenções e ações permitidas; criar dataset com português europeu e pedidos de fora do domínio. Começar em ambiente de teste com contactos fictícios.
4. Validar o piloto: consultas fundamentadas, encaminhamento, ambiguidade, recusas, tentativas de manipulação, separação entre marcas, privacidade, carga e latência. Definir limiares com a equipa comercial antes de medir. Testar com utilizadores reais autorizados e possibilidade de atendimento humano.
5. Publicar piloto limitado apenas após aprovação. Monitorizar erros, leads úteis, abandono, tempo de resposta, custo por contacto e feedback. Mecanismo de desativação e rollback.
6. Adaptar Educar+ e Sci2Kids, comparar reutilização e especialização, repetir validação por marca.
7. Converter experiência em formação e oferecer implementação a terceiros, depois de validar custos, manutenção e direitos.

## Decisões técnicas a testar
- Modelo local de 51,3M vs modelos pequenos de pesos abertos (Gemma/Qwen e outros); não escolher só por accuracy sintética.
- CPU vs GPU, quantização (objetivo indicativo 50–100 MB para TinyLLM), desempenho sob vários pedidos simultâneos e consumo de memória real.
- RAG ou consultas estruturadas conforme a natureza do conhecimento; cálculo e ações determinísticas quando possível.
- Dados de atualização frequente ficam fora dos pesos. Ferramentas com permissões mínimas, validação de input, proteção contra abuso e separação por marca.
- Contactos e orçamentos: confirmação antes de envio, proteção de dados, retenção limitada, acesso autorizado, registo de consentimento quando aplicável. Verificação jurídica e de segurança antes do lançamento, incluindo deveres de transparência aplicáveis.

## Possíveis linhas de negócio (nomes provisórios)
Smart AI Assistant (assistentes especializados), Smart AI Academy (formação), Smart AI Consulting (implementação e acompanhamento) e Smart AI Lab (investigação e experiências). Não são marcas registadas ou produtos lançados. Validar procura e proposta de valor antes de investimento relevante.
## Registo comercial mínimo
Por piloto: problema, utilizadores, fontes de verdade, intenções, ações permitidas/proibidas, responsável humano, dados pessoais, métricas e critérios de aceitação, custos de operação, incidentes, versão do modelo, rollback e aprovação. A ausência de custo de API externa não elimina alojamento, desenvolvimento, manutenção e suporte.

## Decisão após holdout exploratório
[Resultados](06_RESULTADOS_HOLDOUT_M6B.md): não promover regras V2; priorizar classificação pelo modelo e validações de contrato/segurança. Diagnosticar rejeições de parâmetros corretos. O piloto comercial requer dados e avaliação próprios; os resultados culinários não são uma garantia.

## Experiência de recuperação de erros
[Direção aprovada](07_ESTRATEGIA_COBERTURA_E_RECUPERACAO.md): não aumentar regras linguísticas. Reformulação, opções, correção, feedback voluntário e encaminhamento humano; medir conclusão da tarefa e não só a primeira resposta.
