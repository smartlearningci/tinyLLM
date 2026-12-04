"""Exportar microdataset C0: 220 exemplos v3 e 110 exemplos de avaliação
redigidos separadamente do gerador. Não substitui o teste final.
"""
import argparse
import json
from pathlib import Path
from classificador_c0 import CLASSES, load_data

# Perguntas originais, escritas separadamente para o piloto.
# Cinco por classe em cada partição.
VALIDATION = {
"A":["A cobertura tem coco ralado?","Quanto vinagre de sidra é indicado?","Que tipo de arroz aparece nos ingredientes?","Mostra-me a lista completa do que preciso.","Para o recheio, diz-me quanto queijo leva."],
"B":["Faz as contas para nove pessoas.","Quero preparar metade desta receita.","Adapta a lista para sermos sete.","Vou fazer o dobro da dose prevista.","Somos apenas três ao jantar, ajusta as quantidades."],
"C":["Tenho 80 g de aveia, é suficiente?","Sobram-me 3 limões; quantos faltam?","Só há 125 ml de natas em casa. Chegam?","Com uma única cebola consigo a quantidade necessária?","Tenho 90 g de chocolate, quanto falta?"],
"D":["Por que posso trocar o miolo de noz?","Há alternativa ao molho de soja?","Em vez de bacalhau posso utilizar outro peixe?","Não arranjei açafrão; sugere um substituto.","Posso usar farinha de milho no lugar da farinha de trigo?"],
"E":["Mostra-me o terceiro passo da receita.","Em que fase se junta o vinagre?","Já terminei o passo dois, qual é o seguinte?","A cobertura entra antes ou depois do recheio?","O que indica o último passo?"],
"F":["Como se faz um banho-maria?","Explica-me como laminar cogumelos.","Como se deve emulsionar um molho?","Qual é a técnica para demolhar grão?","Como se corta uma cebola em juliana?"],
"G":["Durante quantos minutos deixo levedar?","Quanto dura a preparação indicada?","Qual é o tempo de repouso da massa?","Em minutos, quanto demora a cozer o arroz?","Por quanto tempo deixo o peixe no forno?"],
"H":["A quantos graus aqueço a frigideira?","Qual a temperatura indicada para o gratinado?","Que temperatura deve atingir o xarope?","A quantos graus vai ao forno o peixe?","Qual é a temperatura prevista para cozer a massa no forno?"],
"I":["Como renovo o cartão de cidadão?","Explica a fotossíntese.","Qual é a capital da Noruega?","Como calculo a área de um círculo?","Ajuda-me a mudar a palavra-passe do computador."],
"J":["Qual é o valor energético desta refeição?","Quanto custa comprar tudo no supermercado?","Cria um menu semanal para mim.","Como devo guardar as sobras no frigorífico?","Não tenho batedeira, que utensílio alternativo posso usar?"],
"K":["E este aqui?","Não tenho isso.","Faço o quê com aquilo?","Diz-me quanto.","Quanto tempo demora e posso trocar a manteiga?"]
}
TEST = {
"A":["Leva pimento verde?","Não vejo bem a lista: indica-me todos os ingredientes.","Qanta farinha de centeio pede?","Quantas folhas de gelatina estão previstas?","É preciso usar azeite e sal?"],
"B":["Dá-me as doses para onze convidados.","Reduz tudo a metade.","Ajusta as quantidades para cinco comensais.","Vou fazer duas vezes a receita, recalcula os ingredientes.","Só somos dois, adapta a receita."],
"C":["Tenho 40 g de coco ralado. Chega?","Só tenho três batatas, quantas me faltam?","Chegam 250 ml de caldo que tenho?","Restam-me 75 g de manteiga, preciso de mais?","Tenho apenas uma gema. Dá para a quantidade pedida?"],
"D":["O que ponho em vez de vinagre de vinho?","Posso trocar a courgette por beringela?","Sugere-me uma alternativa ao leite condensado.","Não consigo encontrar estragão; que outro ingrediente uso?","Que outro queijo serve no lugar do parmesão?"],
"E":["Em que passo devo adicionar o alho?","Lê-me a instrução número quatro.","Devo colocar a cobertura antes de levar ao forno, segundo a receita?","Mostra o passo seguinte ao primeiro.","Em que altura a receita manda retirar a pele?"],
"F":["Como se faz para escaldar amêndoas?","Ensina-me a dobrar uma massa folhada.","O que faço para conseguir picar finamente o alho?","Como se executa a técnica de flambear?","Como incorporo claras sem as deixar perder volume?"],
"G":["Quanto tempo fica a marinada?","Durante quantos minutos deixo o molho reduzir?","Qual é o tempo total de preparação?","Quanto demora a assar a abóbora?","Quantos minutos bato a manteiga?"],
"H":["A que temperatura está indicado assar o pão?","Quantos graus para derreter o chocolate em banho-maria?","A que temperatura ponho o forno no passo quatro?","A quantos graus frito os pastéis?","Qual é a temperatura indicada para aquecer o leite?"],
"I":["Como se troca um pneu furado?","Escreve um poema sobre o mar.","Quanto tempo demora a viagem de comboio?","Onde guardo os ficheiros no Linux?","Qual é o resultado de oito vezes sete?"],
"J":["Posso congelar o prato depois de pronto?","Calcula as proteínas desta refeição.","Inventa um prato com o que tenho em casa.","Onde compro este ingrediente mais barato?","Que utensílio substitui um almofariz?"],
"K":["O que queres dizer com isto?","E quanto ponho agora?","Só tenho um bocadinho.","Diz-me se dá.","Quando junto o leite e quanto tempo coze?"]
}
def main():
    p=argparse.ArgumentParser()
    p.add_argument("--dir",default="dados/culinaria/classificador_c0")
    a=p.parse_args()
    root=Path(a.dir)
    out=root/"dataset_piloto"
    train=[]
    for c in CLASSES:
        f=root/"validados_v3"/f"train_{c}_000.json"
        if not f.exists():
            raise SystemExit("Falta lote: "+str(f))
        rows=json.loads(f.read_text(encoding="utf-8"))
        if len(rows)!=20 or any(r["label"]!=c or r["group"]!=f"train_{c}_000" or r.get("audit",{}).get("label")!=c or r.get("audit",{}).get("certain") is not True for r in rows):
            raise ValueError("Lote inválido: "+str(f))
        train.extend(rows)
    def build(split,source):
        return [{"question":q,"label":c,"group":f"piloto_{split}_{c}","source":"author_assistant"} for c,qs in source.items() for q in qs]
    partitions={"train":train,"validation":build("validation",VALIDATION),"test":build("test",TEST)}
    out.mkdir(parents=True,exist_ok=True)
    for split,rows in partitions.items():
        dest=out/(split+".jsonl")
        tmp=dest.with_suffix(".tmp")
        tmp.write_text("".join(json.dumps(r,ensure_ascii=False)+"\n" for r in rows),encoding="utf-8")
        tmp.replace(dest)
    load_data(out,{"train":20,"validation":5,"test":5})
    print("Piloto:",out,"— 220 treino + 55 validação + 55 teste.")
    print("Avaliação sintética pequena; não certifica generalização em produção.")
if __name__=="__main__":
    main()
