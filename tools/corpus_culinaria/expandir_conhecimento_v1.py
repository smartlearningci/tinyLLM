#!/usr/bin/env python3
"""Expansão experimental de conhecimento original, sem textos de terceiros.
Reutiliza o motor de geração já testado; não altera o piloto de 56 textos."""
import gerar_conhecimento_piloto_v1 as engine
from pathlib import Path
import sys

FAMILIES={
"preparacao":["Picar cebola","Cortar legumes em juliana","Cortar legumes em cubos","Ralar cenoura e queijo","Descascar tomate","Separar gemas e claras","Retirar sementes de pimento","Arranjar alho-francês","Preparar cogumelos","Espremer citrinos","Raspar casca de limão","Organizar ingredientes antes de cozinhar"],
"confeccao":["Cozer legumes em água","Cozer massa alimentar","Grelhar legumes","Alourar alimentos","Tostar pão","Caramelizar cebola","Fritar por imersão: conceito","Cozinhar em lume brando","Assar legumes","Cozinhar em recipiente tapado","Saltear cogumelos","Cozinhar arroz em líquido"],
"pastelaria":["Massa quebrada","Massa folhada","Massa de pão","Massa de bolachas","Massa de crepes","Massa de bolo com óleo","Massa de bolo com manteiga","Creme de pasteleiro","Merengue: estrutura","Ganache","Temperagem de chocolate: conceito","Distribuir fermento químico"],
"ingredientes":["Sêmola","Farinha de milho","Farinha integral","Açúcar branco e amarelo","Mel","Cacau em pó","Iogurte natural","Queijos frescos e curados","Tomate fresco e tomate em conserva","Abóbora","Cenoura","Curgete","Espinafres","Alho-francês","Cogumelos","Maçã","Pera","Limão","Laranja","Amêndoa","Noz","Pão ralado","Massa alimentar seca e fresca","Azeitonas"],
"molhos":["Molho branco","Vinagreta","Molho de iogurte","Molho de tomate","Molho de manteiga","Molho de ervas","Espessar com farinha","Espessar com amido","Ligar um molho com gema: conceito","Equilibrar acidez","Equilibrar consistência","Emulsão de gordura e água"],
"utensilios":["Faca de cozinha","Tábua de corte","Raspador de massa","Ralador","Descascador","Escorredor","Coador","Concha","Colher de pau","Pinça de cozinha","Forma de bolo","Tabuleiro de forno","Tigela de mistura","Robot de cozinha","Termómetro de forno","Jarro graduado"],
"organizacao":["Ler uma receita antes de começar","Preparar ingredientes por ordem","Distinguir ingredientes de utensílios","Separar componentes de um prato","Organizar tarefas simultâneas","Reconhecer uma instrução condicional","Adaptar o número de doses","Escolher o tamanho do recipiente","Distinguir preparação e espera","Identificar a próxima ação","Interpretar medidas aproximadas","Verificar ingredientes em falta"],
"pratos":["Caldo verde","Açorda de legumes","Migas de pão","Arroz de tomate","Arroz de grelos","Sopa de abóbora","Sopa de feijão","Puré de batata","Salada de grão","Jardineira de legumes","Tarte de maçã","Arroz doce","Bolo de laranja","Bolo de iogurte","Queques","Rissóis: estrutura e montagem"],
"problemas":["Massa com grumos","Puré gomoso","Molho demasiado líquido","Molho demasiado espesso","Vinagreta separada","Massa de pão pegajosa","Massa quebrada a desfazer-se","Bolo com miolo denso","Bolachas que se espalham","Arroz demasiado pegajoso","Legumes pouco dourados","Claras batidas a perder volume"]
}
ANGLES=[
("conceito","Explica o conceito e a sua função culinária, com um exemplo concreto."),
("aplicacao","Descreve uma aplicação prática concreta e a sequência de ações, sem repetir uma definição enciclopédica."),
("contraste","Compara duas opções relevantes para este tema, explicando quando e porquê escolher cada uma."),
("diagnostico","Explica um problema culinário específico, causas plausíveis e formas de melhorar o resultado."),
]
# Intercalar famílias e temas antes de passar à perspetiva seguinte.
engine.TOPICS={family:[f"{topic} — {kind}: {instruction}" for kind,instruction in ANGLES for topic in topics] for family,topics in FAMILIES.items()}
engine.RULES += """
Usa AO90 e português europeu consistente (preparação, taça, lume, curgete).
O sufixo do tema define a perspetiva exclusiva deste documento: respeita-a.
Varia a abertura, sintaxe, tom expositivo e encerramento. Evita terminar sempre com
«depende da receita» ou uma oposição entre técnicas. Não inventes diferenças.
Não transformes uma receita tradicional num método obrigatório ou numa receita copiada.
Para temas sensíveis (fritura, ovos, conservação, leguminosas, calor intenso),
explica conceitos sem instruções que possam substituir orientações de segurança verificadas.
Não uses cor, textura, cheiro ou tempo como confirmação de segurança alimentar.
Não recomendes tocar em líquidos quentes. Evita afirmações universais sem fundamento.
Não reproduzas o título nem o rótulo da perspetiva como cabeçalho."""
if __name__=="__main__":
    if not any(x=="--out" or x.startswith("--out=") for x in sys.argv[1:]):
        sys.argv.extend(["--out","dados/culinaria/conhecimento_v1/expansao_original"])
    engine.main()
    root=Path(sys.argv[sys.argv.index("--out")+1]) if "--out" in sys.argv else Path(next(x.split("=",1)[1] for x in sys.argv if x.startswith("--out=")))
    notes=root/"notas_revisao.json"
    if not notes.exists():
        engine.dump(notes,{"status":"REVIEW_ONLY","documents":[],"training_authorized":False})
