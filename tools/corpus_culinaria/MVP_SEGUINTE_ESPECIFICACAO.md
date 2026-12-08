# Próximo MVP culinário — especificação funcional

Decisões acordadas em 2026-12-08. Desenvolvimento incremental, sem alterar a base SQLite original nem aumentar o modelo de 51 294 720 parâmetros nesta fase.

## Pré-requisito: consolidar ABC
- A: lista de ingredientes; B: ajuste de doses; C: verificação de disponibilidade.
- Repetir as 1 863 interações V2 no V3, comparar os 4 erros B e os 39 C e testar perguntas novas, independentes. Os 23 testes de controlo já passaram; o teste massivo V3 ainda não foi confirmado.
- Preservar as salvaguardas e o limite provisório de 1 a 12 doses. Não considerar uma recusa segura como resposta funcional correta quando a pergunta era válida.

## Novas competências
Usam-se nomes semânticos provisórios, sem alterar ainda o mapeamento de classes A–K existente no modelo.

| Competência | Exemplo | Contrato esperado |
|---|---|---|
| INGREDIENT_QUANTITY | Quantos ovos preciso? | Consultar apenas o ingrediente solicitado, na receita e doses ativas. |
| STEP_NAVIGATION | Qual é o primeiro passo? / Próximo passo / Repete / Volta atrás | Apresentar a etapa original correspondente; avançar ou recuar no máximo uma etapa por comando, salvo pedido explícito de outra etapa. |
| RECIPE_INFO | Quanto tempo demora? / Para quantas pessoas é? / A que temperatura ligo o forno? | Consultar informação existente; distinguir tempo total, preparação e cozedura, doses originais e atuais, temperatura relevante; não inventar dados ausentes. |
| CONTEXT_RESOLUTION | Já está. / Quanto é que ponho? / Afinal somos seis. | Resolver o pedido através do estado explícito; pedir esclarecimento se não houver referência única. Competência transversal, não necessariamente uma classe única. |

## Contratos Python
1. Consulta de ingrediente: reutilizar normalização e funções de cálculo existentes; correspondência única fundamentada, manter qualificadores relevantes. Para ocorrências em diferentes etapas, listar parcelas quando não houver soma inequivocamente válida; não misturar unidades incompatíveis. Preservar q.b. e quantidades pendentes; sinalizar quando não se pode ajustar. Não inferir equivalência culinária.
2. Navegação: índice de etapa e lista de etapas obtida da receita, sem geração livre. Primeiro passo inicia a navegação; repetir não altera o índice; próximo avança; voltar recua sem alterar a receita. 'Já está' só confirma a etapa se o contexto estiver à espera dessa confirmação. Não avançar além do fim nem recuar antes do início. Uma interrupção ou pedido de repetição não confirma execução. Se não houver etapas válidas, informar.
3. Informação: auditar primeiro os campos reais da base de dados. Não confundir tempos ou inferir temperatura quando não existe; se houver várias temperaturas, pedir qual a etapa ou apresentar as opções pertinentes.
4. Contexto: estado Python por sessão com identificador de receita, doses originais, doses atuais ou fator exato, ingrediente em foco quando inequívoco, índice de etapa, etapas concluídas, ação pendente. Trocar de receita reinicia o estado. Alteração de doses só após validação B; C e consulta individual devem usar a mesma escala a partir das quantidades originais, sem acumular erros. Referências vagas sem contexto exigem esclarecimento. Estado não equivale a histórico integral do diálogo.

## Testes mínimos (dados fictícios, não corpus de receitas)
- Receita de quatro doses com 400 g de batata e 2 ovos: consultar batata devolve 400 g; ajustar para oito e consultar batata devolve 800 g; consultar ovos devolve 4; verificar 500 g de batata indica falta de 300 g.
- Consultar ingrediente inexistente, ambíguo, q.b., com unidades incompatíveis ou quantidade pendente: sem invenção.
- Primeiro passo, repetir, próximo, anterior, limite inicial e final; 'já está' sem passo ativo pede esclarecimento; confirmar etapa ativa avança uma única vez.
- 'Quanto é que ponho?' com e sem foco inequívoco; mudança de receita limpa referência anterior; pergunta sobre tempo ou temperatura ausente devolve ausência de informação.
- Regressão ABC, limites, perguntas fora do domínio, pedidos não suportados e contexto excedido; medir latências e fidelidade à fonte.

## Treino e avaliação
- Implementar e testar ferramentas determinísticas isoladamente antes de treinar. Auditar o mapeamento atual de intenções e manter as classes existentes quando compatíveis; não reutilizar letras sem verificar os dados de treino.
- Extrair perguntas reais da entrevista de voz, com contexto mínimo, intenção, parâmetros, resultado esperado e marcação de ambiguidade; separar falhas de voz de falhas semânticas. Não usar respostas incorretas da entrevista como referência. Guardar dados de entrevista no repositório privado acordado, não neste documento público.
- Complementar com exemplos sintéticos; separar treino e avaliação por famílias de formulações e receitas para reduzir contaminação. Preservar exemplos ABC e rejeição de pedidos não suportados.
- Avaliar classificação, extração, execução, contexto multi-turno, resposta final e regressões; comparar com V3 antes de decidir se é necessário novo ajuste.

## Fora do âmbito deste incremento
Substituições culinárias, ensino de técnicas, alterações livres à sequência, aumento do modelo e quantização. A pesquisa e troca explícita de receita já presentes na CLI devem continuar a funcionar.

## Estado
Especificação aprovada em conversa; implementação das novas ferramentas, auditoria dos campos, testes V3 e novo treino ainda pendentes. Este documento não modifica o MVP ABC.
