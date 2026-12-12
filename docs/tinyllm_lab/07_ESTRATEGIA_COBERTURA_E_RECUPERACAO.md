# TinyLLM — cobertura funcional, recuperação de diálogo e aprendizagem com feedback
12/12/2026. Decisão do utilizador após o holdout M6B: não continuar a otimizar exclusivamente ABC nem acumular regras linguísticas. Priorizar todas as competências e avaliar o sistema globalmente. Preservar pesos, ferramentas ABC, benchmarks e código experimental V2; não promover a reclassificação por palavras-chave.

## Princípios
- O modelo interpreta a intenção e, progressivamente, produz argumentos estruturados. A aplicação valida tipos, limites, identidade, disponibilidade, autorização e fidelidade à fonte. Não reclassifica o texto pela presença de palavras.
- Uma resposta imperfeita não é o fim da interação. Pedir um esclarecimento curto, oferecer opções plausíveis sem executar nenhuma ação, aceitar reformulação e permitir corrigir a decisão. Não pedir esclarecimentos em todos os pedidos. Se a informação não existe, dizê-lo.
- Os mecanismos ABC existentes permanecem congelados neste incremento; alguns ainda contêm regras linguísticas. Não anunciar uma arquitetura totalmente livre de regras até substituir/testar esses mecanismos.
- Não converter automaticamente a segunda hipótese do modelo numa ação. Avaliar confiança posteriormente (calibração em dados separados, risco/cobertura; probabilidades relativas não são garantia). Respeitar verificações de segurança e evitar falsa precisão, sobretudo substituições e alergénios.
- Feedback opcional: útil / não útil; corrigir intenção ou parâmetro; reformular; eventualmente comparação entre duas respostas realmente diferentes e fundamentadas. Registar versão do modelo, pergunta autorizada, contexto mínimo, saída, correção, desfecho; anonimizar/minimizar, não guardar dados pessoais por defeito, permitir desistência. Preferência não equivale a verdade factual. Revisão humana e separação treino/validação/teste antes de novo treino; não aprender automaticamente em produção.

## Próxima versão
Nome de trabalho: MVP completo M6B (sem novo checkpoint nesta fase). Primeiro implementar contratos e dados de L/E/G/H/F/D, depois ligação ao modelo e diálogo multi-turno, depois avaliação global e decisão sobre M6C. Não exigir 98% ABC antes de desenvolver as restantes ferramentas. L consulta quantidade individual; E etapas/navegação; G tempos; H temperaturas explícitas; F técnicas; D alternativas fundamentadas. I fora do domínio, J não suportado, K esclarecimento. F e D dependem da qualidade, segurança e direitos das fontes; não apresentar instruções ou substituições não confirmadas. Todos os estados devem poder devolver uma saída útil sem inventar.

## Primeiro incremento publicado
[competencias_m6b_v1.py](../../tools/corpus_culinaria/competencias_m6b_v1.py) fornece protótipos de seis contratos com argumentos explícitos, testes sintéticos e inventário agregado local de cobertura. L usa ID de entrada e fator exato; E consulta índice; G campos de tempo; H evidências textuais explícitas na receita (regex na fonte, não para interpretar perguntas); F consulta técnica por ID aprovado; D interface para registos curados específicos da receita, ainda sem ligação a dados reais. A integração natural com o M6B, extração/seleção de argumentos, estado de sessão, confirmação e recuperação de diálogo ainda não estão implementados. Código publicado e conferido via GitHub, não executado com base local.
```bash
git pull --ff-only
python -u tools/corpus_culinaria/competencias_m6b_v1.py --self-test --inventory
```
Inventário: relatorios_locais/competencias_m6b_v1/inventario.json (só contagens, sem texto). Confirmar cobertura e falhas antes de ligar todas as competências. Seleção semântica de argumentos ainda por avaliar; não assumir que o M6B foi treinado para produzir todos os parâmetros. Não copiar o holdout para treino.

## Avaliação global posterior
Avaliar todas as competências, incluindo pedidos fora do domínio e ambíguos; diálogos de vários turnos, pedidos reais autorizados da entrevista, reformulações espontâneas e novas perguntas com revisão humana. Medir cobertura funcional direta, sucesso final após esclarecimento, número de turnos, abandono, respostas incorretas com confiança, ações indevidas, fidelidade à fonte, satisfação e latência. Reportar separadamente acerto inicial e recuperação; não inflacionar precisão contando recusas como execução correta. Preservar regressão ABC e casos anteriores. Só depois decidir prioridades de treino M6C, calibração e aprendizagem de preferências.

## Referências pedagógicas
- OpenAI, [Introducing ChatGPT](https://openai.com/index/chatgpt/), 30/11/2022: diálogo, seguimento, reconhecimento de erros, feedback e limitações.
- Ouyang et al., [InstructGPT](https://papers.nips.cc/paper_files/paper/2022/hash/b1efde53be364a73914f58805a001731-Abstract-Conference.html), NeurIPS 2022: demonstrações e preferências humanas.
- Rasa, [fallbacks](https://github.com/RasaHQ/rasa_core/blob/master/docs/core/fallbacks.rst): recuperação e desambiguação em diálogo.
- Geifman e El-Yaniv, [Selective Classification](https://papers.neurips.cc/paper_files/paper/2017/hash/4a8423d5e91fda00bb7e46540e2b0cf1-Abstract.html), 2017: opção de abstenção e risco/cobertura.
- Rafailov et al., [DPO](https://proceedings.neurips.cc/paper_files/paper/2023/hash/a85b405ed65c6477a4fe8302b5e06ce7-Abstract-Conference.html), 2023: otimização por preferências. Aplicabilidade ao TinyLLM não demonstrada; considerar SFT de correções primeiro.
Pista de curso: construir um produto que consegue recuperar de erros, não tentar eliminar todas as falhas por regras. Separar experiência do utilizador de métricas de classificação, mostrar preferências vs factualidade e usar avaliações multi-turno. Transferência para Smart Learning/Educar+/Sci2Kids: alternativas, confirmação de pedidos, encaminhamento humano e feedback com autorização, sem adivinhar preços/disponibilidade.

## Incremento 2 — integração experimental (12/12/2026)
O utilizador executou `competencias_m6b_v1.py --self-test --inventory` com sucesso. Fixtures L/E/G/H/F/D aprovadas; base com 4348 receitas, 4348 com catálogo L e etapas E, 4340 com prep_minutes, 522 cook_minutes, 546 total_minutes, 1674 com menções explícitas de temperatura. Cobertura de dados, não qualidade factual ou inferência. 151 técnicas, zero aprovadas simultaneamente em qualidade/segurança; zero registos D ligados. Não confundir ausência de validação com inexistência de conhecimento.

Novo [mvp_m6b_completo_v1.py](../../tools/corpus_culinaria/mvp_m6b_completo_v1.py): classificador M6B A–L, ABC congelado, L/E por seleção explícita, G/H mostram evidência disponível, I/J/K recuperação curta, F/D reconhecidas mas bloqueadas sem conhecimento aprovado. /corrigir oferece uma escolha de intenção ao utilizador (sem reclassificação automática); /seguinte, /anterior, /repetir são comandos de interface para etapa ativa. Sem treino, sem registo automático, sem escala persistente; seleção de parâmetros ainda não autónoma. Código novo confirmado no GitHub, teste local ainda pendente.
```bash
git pull --ff-only && python -u tools/corpus_culinaria/mvp_m6b_completo_v1.py --self-test
python -u tools/corpus_culinaria/mvp_m6b_completo_v1.py --debug
```
Próximo: utilizar a CLI em conversas curtas, preparar fontes F/D e integração de argumentos; depois avaliar todas as competências em conjunto. Não voltar a otimizar isoladamente ABC. O modo assistido com escolhas é uma primeira ponte de recuperação, não o produto final nem prova de extração autónoma.

## Incremento 3 — primeiro diálogo real e seleção de argumentos (12/12/2026)
O utilizador carregou M6B e executou V1 com uma receita real. Sete pedidos culinários, seis classes corretas: E quatro vezes, A e L uma vez cada; J indevido para "que igurte preciso". "sair" interpretado como I foi comando de interface, não pedido culinário. A lista A e a consulta L após escolha funcionaram; E não interpretou ordinal/seguinte, e os números do menu confundiram etapa com posição. Não é benchmark representativo.
Novo [mvp_m6b_completo_v2.py](../../tools/corpus_culinaria/mvp_m6b_completo_v2.py) preserva V1 e ABC; ensaio few-shot de seleção de argumentos L/E pelo modelo, com catálogo e etapa atual. Escolha de letras por logits, opção de abstenção, contexto máximo 512 e no máximo 25 opções reais, confirmação por defeito, menu de recuperação. Modo --direct opcional experimental; nomes repetidos exigem confirmação mesmo nesse modo. Não há novo treino, não há regras de palavras-chave para interpretar ordinais/ingredientes. Prompt novo, inferência e qualidade ainda não verificadas. Aceita sair/trocar como comandos explícitos e corrige numeração de etapas no menu. Corrige a apresentação enganadora de 0% na segunda chamada ABC. Não resolver erros ortográficos com tabela de correções nesta fase. F/D continuam dependentes de fontes aprovadas.
```bash
git pull --ff-only && python -u tools/corpus_culinaria/mvp_m6b_completo_v2.py --self-test
python -u tools/corpus_culinaria/mvp_m6b_completo_v2.py --debug
```
Teste curto: primeiro passo, próximo passo, segunda etapa, quantidade de camarão, erro ortográfico no iogurte, tempo e temperatura. Verificar propostas antes de confirmar. Depois avançar F/D, estado de doses e integração global, sem novo benchmark ABC isolado.
