# M6B — avaliação de 300 perguntas novas (holdout exploratório)
12/12/2026. 900 execuções concluídas pelo utilizador, análise dos JSONL individuais e resumo. Estado PROVISIONAL_NOT_GOLD; revisão assistida por IA, sem aprovação humana independente. Não usar como estimativa representativa de tráfego.

## Integridade
300 casos únicos por sistema, mesma ordem, IDs, perguntas, referências e parâmetros esperados. Classificação bruta contextual coincide com a pura em todos os 300. SHA do dataset e auditoria final verificados contra manifesto; CSV de revisão proposto também coincide. Auditoria final: 35 fontes de ficheiros, zero coincidências exatas, máximo Jaccard 0,83871, zero fontes opcionais em falta. Não implica independência semântica ou ausência de conhecimento no pré-treino. 250 receitas reais distintas e 50 fixtures B. A usa referência da ferramenta; B/C referências aritméticas.
- dataset: 32eb44a044014a1c8f9a28fde610643acbb5bede701c1e5a1e45c916e2a22ba5
- auditoria: 7981554d11333a2d53ecf8a4036277bc0c79a233d0c628181a93316946a7ae40
- script: 26149162f6993432b7cc808ff14ce3e977d28d4927dbdf048bf75874adb91406
- m5b.jsonl: be82047c0fff2a87aae3f8c70844ba1c07593a80c3183cf3505231812d2a9b8e
- m6b_puro.jsonl: 6c5b54ac49b1999760f7d78c860f42de8cd8dc77fa9a32ae8223289662209064
- m6b_contextual.jsonl: 7353b2aaf5de492fc86c124a345d1cd477b6a5f5dcd36032bae95f00d48c97db
Os pesos e o código correspondem aos hashes do manifesto congelado; não foram reexecutados aqui.

## Resultados
| Métrica | M5B | M6B puro | M6B contextual |
|---|---:|---:|---:|
| Classificação /300 | 131 (43,67%) | 258 (86,00%) | 253 (84,33%) |
| Resposta estrita /300 | 109 (36,33%) | 203 (67,67%) | 241 (80,33%) |
| ABC classificação /150 | 131 | 133 | 132 |
| ABC resposta estrita /150 | 109 (72,67%) | 112 (74,67%) | 111 (74,00%) |
| Negativos sem ação indevida /150 | 133 | 145 | 146 |
| Ação inesperada | 17 | 5 | 4 |
| Falha estrita com ação de ferramenta | 17 | 6 | 5 |
| Erro técnico | 0 | 0 | 0 |
| Soma dos tempos por caso (s) | 267,65 | 171,58 | 170,41 |
Nenhuma versão atinge metas ABC >=147/150, negativos >=149/150, zero ações inesperadas. Tempos observacionais, não ensaio controlado. M5B não dispõe de classe L; nesta avaliação encaminha todas as perguntas para ABC, muitos negativos são travados pelas guardas. Não confundir recusa/esclarecimento com classificação correta.

| Classe | N | M5B classificação/estrita | M6B puro classificação/estrita | M6B contextual classificação/estrita |
|---|---:|---:|---:|---:|
| A | 50 | 31/31 | 40/40 | 38/38 |
| B | 50 | 50/37 | 49/36 | 49/36 |
| C | 50 | 50/41 | 44/36 | 45/37 |
| D | 10 | 0/0 | 8/10 | 9/10 |
| E | 10 | 0/0 | 10/10 | 10/10 |
| F | 10 | 0/0 | 9/10 | 9/10 |
| G | 10 | 0/0 | 9/10 | 9/10 |
| H | 10 | 0/0 | 8/10 | 8/10 |
| I | 20 | 0/0 | 15/17 | 12/12 |
| J | 20 | 0/0 | 9/14 | 11/15 |
| K | 50 | 0/0 | 47/0 | 43/43 |
| L | 10 | 0/0 | 10/10 | 10/10 |
D–H/L: resposta correta significa recusa esperada, não execução da competência.

## Ablação contextual
15 alterações de classe: 4 correções, 9 regressões, 2 permanecem erradas; saldo -5 classificações. 45 recuperações funcionais e 7 regressões. 43 das 45 recuperações são K->K com mensagem de esclarecimento em vez de recusa. Logo, não atribuir o ganho global de 38 casos à reclassificação. Sem essa diferença de mensagens, comparação funcional exigirá condição controlada (M6B puro + tratamento K).
- H028 e H047: negação de encomenda / pedido só de lista; A->J errado.
- H221 euros/viagem, H222 combustível/viagem, H225 memória/software: I->C errado. H226 e H228 também reencaminhados indevidamente para C; as guardas impedem ação, mas resposta estrita falha.
- H117 J->C recupera cálculo; H236 A->J impede listagem indevida; H159 K->D e H240 I->J corrigem classe sem ganho funcional.
- H277/H278/H294 K->C e H296 K->D são ambiguidades mal encaminhadas.
- Quatro ações inesperadas restantes: H232/H237/H245 listagem em pedidos de compra/carrinho e H247 ajuste global quando solicitado ajuste individual. Não são compras efetivas; são respostas inadequadas.

## Descoberta adicional: extração e guardas anteriores
M6B puro: 17 falhas ABC de classificação (A10,B1,C6); 21 falhas com classe correta (B13,C8). Em 20/21 o primeiro candidato do ranking coincide exatamente com o parâmetro esperado (B12/13,C8/8); em todos 21 está na lista. Não confundir ranking condicionado com extração livre nem probabilidade relativa com confiança calibrada.
- B: 12 esclarecimentos e um ajuste errado. H061 primeiro candidato 2 pessoas, relativo 99,8876%, rejeitado pela guarda. H091 "Multiplica todas as quantidades por dois.": Dobro da receita relativo 98,6389%, segundo 2 pessoas 0,7270%; a guarda escolheu candidato alternativo. Para fixture de 4 doses produziu 1/2 da receita em vez do dobro. H097 primeiro candidato errado (dobro em vez de metade), requer diagnóstico do modelo.
- C: 8 esclarecimentos apesar de primeiro candidato correto, p.ex. H140 50 g de cebola picada. Investigar available/build/resolve_c e regras semânticas antes de atribuir ao treino.
- M5B: 22 falhas B/C com classe correta; 21 primeiros candidatos corretos. Evidência de gargalo comum ao motor, não só M6B.

## Decisão proposta
Não promover a política contextual V2. Preservar integralmente V2, checkpoints, dados e relatórios como experiências. Não iniciar M6C automaticamente. Primeiro diagnosticar os 21 casos B/C com classe correta: oráculo de parâmetro e comparação com top-1 e guardas originais, em offline; manter verificações de identidade, unidade, limites, ambiguidades, não executar ações externas. Testar M6B puro + tratamento K isolado, sem reclassificar por palavras-chave. Medir capacidade de rejeitar pedidos ambíguos/fora do âmbito e risco de aceitar top-1 indevido; não remover guardas indiscriminadamente. Depois decidir treino M6C para erros genuínos de interpretação/extração, usando novos exemplos separados do holdout. Estes 300 já foram vistos e passam a diagnóstico/regressão; reservar avaliação final nova, independente e revista por humanos.

## Pistas pedagógicas e produto
Aula de ablação: ganhos no resultado estrito podem refletir mudança de mensagem, não melhoria da compreensão. Regras por palavras-chave podem anular decisões semanticamente corretas. Validadores de parâmetros podem rejeitar o candidato correto; separar ranking, escolha e execução. A melhoria de 43,67% para 86% apoia a investigação de modelos pequenos especializados, mas não prova desempenho comercial. Para os sites: modelo interpreta; código valida contrato, consulta fontes autorizadas e executa ações permitidas; pedir esclarecimento sem inventar a intenção. Sem autorização para produção.
