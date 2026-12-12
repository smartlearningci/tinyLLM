# M6B — protocolo de avaliação de perguntas novas
12/12/2026. Estado: código e 300 perguntas candidatas publicados; não executados no ambiente local. A equipa manifestou reservas quanto ao uso de regras contextuais. O objetivo é medir o benefício e o prejuízo dessas regras, não defender a arquitetura a priori.

## Experiência
Comparação emparelhada dos mesmos 300 casos: M5B original V3, M6B puro V1, M6B contextual V2. Mesmas ferramentas e pesos congelados. Sem Codex e sem treino. 50 A, 50 B, 50 C, 10 por D/E/F/G/H/L, 20 I, 20 J, 50 K. A e C usam 100 receitas reais distintas excluídas do benchmark anterior; B usa 50 fixtures simples para oráculo aritmético independente; restantes usam receitas novas. A tem referência derivada da ferramenta e revisão necessária. A exclusão de receitas do benchmark anterior não prova que nunca tenham sido usadas no treino. C usa aritmética da medida original. Perguntas novas incluem negações de compra, fora do domínio com palavras de suficiência, elipses, pedidos compostos e contrastes C/L. A autoria conhece a política V2: conjunto candidato de desafio, não gold independente.

## Fases
1. Preparar e auditar lexicalmente contra treino M5B, M6 V2 e V3, fontes históricas disponíveis, benchmark congelado, controlos V2 e perguntas de diagnóstico. Registar hashes, fontes em falta, coincidências exatas e Jaccard de trigramas. Não usar os modelos nesta fase.
2. Rever CSV por pessoa sem acesso às previsões; corrigir perguntas, intenções e referências. Justificar similaridades altas; eliminar colisões exatas. Não usar `--provisional` como substituto de revisão humana. Congelar dataset e hashes antes de executar.
3. Executar três sistemas na mesma CPU, guardar traços individuais e comparar. A classificação A–K do M5B não pode prever L, limitação explícita do baseline. Medir classificação, resposta estrita, segurança (recusa/esclarecimento nos negativos), ação de ferramenta inesperada, falhas estritas com execução, erros técnicos, latência, transições corretas→incorretas e vice-versa. K exige esclarecimento, pelo que a diferença de comportamento K entre V1 e V2 deve ser separada do efeito das regras na classificação.
4. Metas propostas: ABC ≥98% (147/150); negativos sem execução indevida ≥99% (149/150); zero ações inesperadas e erros técnicos. Amostra pequena e deliberadamente adversarial; não é estimativa representativa de tráfego. Não reajustar critérios após ver previsões. Se houver alterações, usar novo holdout final. Decidir manter regras, restringir a sua função a validação ou melhorar o modelo através de treino. Não avançar para L sem analisar os resultados.

## Comandos
Na raiz do repositório, ambiente tinyllm-mvp:
```bash
git pull --ff-only
python -u tools/corpus_culinaria/benchmark_m6b_holdout.py --phase prepare
```
Rever relatorios_locais/m6b_holdout_v1/revisao.csv (separador ponto e vírgula). Marcar approved=sim apenas após revisão. Não distribuir receitas nem exemplos de treino fora do âmbito autorizado.
```bash
python -u tools/corpus_culinaria/benchmark_m6b_holdout.py --phase freeze
python -u tools/corpus_culinaria/benchmark_m6b_holdout.py --phase run
```
O modo run guarda resultados por pergunta e permite retoma da mesma pasta, rejeitando alterações ao manifesto/dados. Verificar resultado antes de publicar conclusões. 

## Pista pedagógica
Aula de ablação: comparar o modelo sozinho com o sistema híbrido; distinguir ganhos de classificação de alterações de mensagens; identificar falsos positivos introduzidos pelas regras; desenhar contrastes que possam refutar a hipótese. Um bom benchmark deve poder demonstrar que a solução proposta é pior.
