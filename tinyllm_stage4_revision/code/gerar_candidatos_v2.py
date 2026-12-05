#!/usr/bin/env python3
"""Dados sintéticos de extração/formulação C0/C1 v2.
Cada pergunta é construída a partir de parâmetros exatos, não da interpretação
por regex de texto livre. As famílias linguísticas e listas de ingredientes
são diferentes nas três partições. Os dados da base real não entram no treino.
Candidatos, não corpus aprovado: rever naturalidade e independência semântica.
"""
import argparse, json, random, re, hashlib, zipfile, unicodedata
from collections import Counter, defaultdict
from fractions import Fraction
from pathlib import Path
from tools_c1 import (PLURAL, formatar, nome_key, comparar, fator_ajuste, escala,
                      falta, ingredientes, resposta_comparacao, quantidade_texto,
                      parse_disponivel, ajustar_linha)
from classificador_c0 import CLASSES, prompt as classification_prompt

TARGET={'train':1000,'validation':100,'test':200}
CLASS_TARGET={'train':500,'validation':50,'test':100}
SPLITS=list(TARGET)
B_TYPES={'pessoas_algarismos':25,'pessoas_extenso':15,'dobro':10,'metade':10,'fator':20,'ingrediente':20}
C_TYPES={'unidades':25,'massa':25,'volume':20,'extenso':15,'fracao_decimal':15}
A_TYPES={'especifico':40,'lista':20,'varios':15,'presenca':10,'componente':15}
# Disjoint phrase families. No real recipe texts or titles.
BANK={
 'train':{
 'people':['Adapta a receita para {n} pessoas.','Que quantidades uso para {n} pessoas?','E para {n} pessoas?','Somos {n} à mesa. Ajusta as doses.','Queria preparar isto para {n} pessoas.','Põe as quantidades para {n} pessoas, se faz favor.','O almoço afinal é para {n} pessoas. Faz a adaptação.','Consegues acertar os ingredientes para {n} pessoas?','Recalcula a lista para {n} pessoas.','Quero uma dose para {n} pessoas.','Se formos {n} a comer, que quantidades devo usar?','Vão jantar {n} pessoas. Ajusta a receita.','Hoje somos {n}. Podes acertar a receita para esse número de pessoas?','Ajusta os ingredientes, somos {n} pessoas ao todo.','Faz as contas para {n} pessoas.','Dá-me as doses para alimentar {n} pessoas.','Para {n} pessoas, como ficam os ingredientes?','Preciso de servir {n} pessoas com esta receita. Muda as doses.','Que medidas ficam se a preparar para {n} pessoas?','Quero fazer a receita para {n} pessoas, podes recalcular?'],
 'double':['Faz o dobro {ctx}.','Duplica as medidas {ctx}, por favor.','Quero duas doses iguais {ctx}.','Vou preparar o dobro da quantidade {ctx}; ajusta os ingredientes.','Dá-me as quantidades para duas doses iguais {ctx}.','Multiplica por dois as quantidades {ctx}.','Faz-me uma versão em dobro {ctx}.','Preciso de duplicar as quantidades {ctx}; que medidas uso?','Hoje faço duas doses {ctx}. Recalcula.','Mostra a lista com o dobro das quantidades {ctx}.','Dobra todas as quantidades {ctx}, se faz favor.','Vou juntar duas doses {ctx} numa só preparação. Que quantidades preciso?'],
 'half':['Faz metade {ctx}.','Reduz as quantidades {ctx} para metade.','Só quero meia dose {ctx}.','Calcula metade das quantidades {ctx}.','Reduz para metade a dose {ctx}, se faz favor.','Queria preparar apenas metade {ctx}.','Divide por dois as quantidades {ctx}.','Que medidas uso para meia dose {ctx}?','Vou fazer metade {ctx}; acerta a lista.','Dá-me os ingredientes para metade {ctx}.','Faz uma versão com metade {ctx}.','Ajusta todas as medidas {ctx} para 50%.'],
 'factor':['Faz {factor} da receita.','Quero preparar {factor} da dose original.','Ajusta as quantidades para {factor} do total.','Multiplica os ingredientes por {factor}.','Podes recalcular a receita usando o fator {factor}?','Vou fazer {factor} da receita original; que medidas ficam?','Redimensiona a receita com o fator {factor}.','Que quantidades tenho de usar para fazer {factor} da receita?','Mostra a lista correspondente a {factor} da dose.','Queria cozinhar {factor} da receita, podes acertar tudo?','Faz uma versão com {factor} das quantidades.','Se usar {factor} da dose original, que ingredientes e quantidades ficam?'],
 'adjust':['Adapta a receita para {amount}.','Só tenho {amount}. Ajusta as quantidades.','Recalcula tudo tendo em conta que disponho de {amount}.','Faz o ajuste para usar {amount}.','Usa {amount} como referência para ajustar os outros ingredientes.','Quero acertar todas as proporções para {amount}.','Ajusta a dose à quantidade disponível: {amount}.','Tenho {amount}; adapta os restantes ingredientes.','Quero fazer a receita usando exatamente {amount}; podes recalcular as proporções?','Redimensiona a receita a partir de {amount}.','Se usar {amount}, que quantidades dos outros ingredientes devo pôr?','Faz as contas todas com base em {amount}.','Faz uma versão em que se use exatamente {amount}, mantendo as proporções.','Só posso usar {amount}; modifica a dose em conformidade.','Ajusta o preparado para aproveitar {amount}, mantendo as proporções.'],
 'compare':['Tenho {amount}. Chega?','Só tenho {amount}. Dá para fazer?','Com {amount}, consigo preparar a receita?','Tenho {amount}. Quanto falta?','Será que {amount} chegam para a receita?','Aqui em casa há {amount}; é suficiente?','Consigo fazer isto com {amount}?','Tenho apenas {amount}. Preciso de mais?','Estou a ver {amount} no armário. Chega para isto?','Diz-me se {amount} chegam.','Se tiver {amount}, falta-me alguma quantidade?','Bastam {amount} para esta receita?','Quantos me faltam, se tenho {amount}?','Já arranjei {amount}. É o suficiente?','Só encontro {amount} cá em casa; preciso de mais?','Disponho de {amount}. Quanto teria de arranjar a mais?','Chegam {amount}?','Comprei {amount}; tenho a quantidade necessária?','Confirma se posso fazer a receita com {amount}.','Encontrei {amount} na despensa. Dá?','Há {amount} no frigorífico. É suficiente para isto?','Tenho {amount} à mão. Falta alguma coisa desse ingrediente?','Será suficiente ter {amount}?','Preciso de saber se {amount} chegam para a dose indicada.','Quanto me falta se só tenho {amount}?','Pesei o que tenho: {amount}. Chega?','Tenho {amount} guardados. Dá para esta receita?','Tenho ao todo {amount}; chego à quantidade da receita?','Vê lá se {amount} são suficientes.','Com apenas {amount}, fico aquém da quantidade necessária?']},
 'validation':{
 'people':['A dose vai ser para {n} pessoas; revê as quantidades.','Podes dimensionar o preparado para {n} pessoas?','O número de comensais mudou para {n} pessoas. Recalcula.','Indica as quantidades se a receita servir {n} pessoas.','Desta vez somos {n} pessoas: acerta os valores.','Preciso de uma adaptação para {n} pessoas.','Reformula as medidas para {n} pessoas à mesa.','Passa a dose a {n} pessoas.'],
 'double':['Quero aumentar para duas doses {ctx}; dá-me as quantidades.','Faz a conta de duplicar as quantidades {ctx}.','Recalcula tudo para fazer duas doses {ctx}.','Põe os ingredientes {ctx} em dobro.'],
 'half':['Faz só uma meia dose {ctx}.','Quero reduzir em 50% as quantidades {ctx}.','Afinal uso apenas metade {ctx}, faz as contas.','Calcula as medidas para 1/2 {ctx}.'],
 'factor':['Pretendo usar {factor} da quantidade habitual da receita; dá-me as medidas.','Converte esta receita para {factor} da dose inicial.','Reduz ou aumenta as quantidades usando o fator {factor}.','Quero a lista ajustada a {factor} da receita original.','Faz o cálculo proporcional usando {factor}.','Se a dose que vou preparar corresponder a {factor} da receita original, que quantidades ficam?'],
 'adjust':['Faz o cálculo proporcional dos ingredientes a partir de {amount}.','Quero usar {amount}, nem mais nem menos. Ajusta a dose.','Modifica as quantidades da receita para usar {amount}.','Calcula a escala que corresponde a {amount}.','Muda a dose mantendo as proporções com {amount}.','Dá-me as medidas ajustadas, considerando {amount} como quantidade de referência.'],
 'compare':['A quantidade de que disponho é {amount}; basta para a dose?','Tenho à disposição {amount}, confirma se é suficiente.','Será necessário arranjar mais, tendo {amount}?','Ainda preciso de completar a quantidade se tenho {amount}?','Posso contar com {amount} para a receita ou preciso de mais?','Tenho esta quantidade: {amount}. O que falta desse ingrediente?','Verifica se {amount} cobrem a dose indicada.','Dispomos de {amount}; falta alguma quantidade para cumprir a receita?','Só consigo arranjar {amount}. Isso basta?','Quantifica o que falta, tendo {amount}.']},
 'test':{
 'people':['Afinal vão comer {n} pessoas; podes adaptar a receita?','Que dose devo preparar para alimentar {n} pessoas?','Revê a lista de ingredientes para servir {n} pessoas.','Transforma a receita numa dose para {n} pessoas.','Diz-me quanto usar quando a refeição é para {n} pessoas.','Calcula as quantidades que correspondem a {n} pessoas.','Faço o prato para {n} pessoas. Que medidas ficam?','O jantar terá {n} pessoas; acerta os ingredientes.','Dimensiona as doses para {n} pessoas em vez da quantidade habitual.','Como ficam as quantidades ao passar para {n} pessoas?'],
 'double':['Calcula uma dose dupla {ctx}.','Duas doses {ctx} de uma vez: indica as medidas.','Aumenta todos os ingredientes {ctx} para o dobro.','Vou juntar duas doses {ctx}; que quantidades uso?','Preciso de uma lista duplicada {ctx}.'],
 'half':['Quero fazer só metade {ctx}, sem mudar as proporções.','Calcula uma dose reduzida a 1/2 {ctx}.','Mostra as medidas necessárias para meia dose {ctx}.','Redimensiona a dose {ctx} usando apenas 50% das quantidades.','Vou usar metade de cada ingrediente {ctx}. Quanto ponho?'],
 'factor':['Pretendo uma dose equivalente a {factor} da receita. Acerta os ingredientes.','Adapta esta receita de modo a obter {factor} das quantidades indicadas.','Aplica o multiplicador {factor} aos ingredientes.','Que medidas correspondem a {factor} da dose habitual?','Ajusta as quantidades usando o fator {factor}.','Vou preparar {factor} da dose indicada; faz o cálculo.','Calcula as quantidades de uma versão com o fator {factor}.','Dá-me o ajuste proporcional de {factor} da receita.'],
 'adjust':['O ingrediente que limita a dose é {amount}; ajusta a receita.','Quero gastar exatamente {amount}, acerta as medidas dos restantes ingredientes.','Dimensiona a receita a partir da quantidade que tenho: {amount}.','Calcula os ingredientes necessários mantendo a proporção de {amount}.','A quantidade de referência deve ser {amount}. Recalcula a dose.','Adapta todos os ingredientes para corresponderem a {amount}.','Faz o ajuste proporcional para aproveitar {amount} sem alterar as proporções.','Usando {amount} como limite, como ficam as quantidades da receita?'],
 'compare':['Consegui arranjar {amount}. É suficiente?','Ficarei com falta desse ingrediente se tiver {amount}?','É possível cumprir as quantidades da receita com {amount}?','Tenho um total de {amount}; diz-me se é o bastante.','Confirma a quantidade em falta, sabendo que tenho {amount}.','Para a dose prevista, serão suficientes {amount}?','Com o que tenho, {amount}, consigo cumprir a quantidade pedida?','Antes de começar: disponho de {amount}. Basta?','Só tenho à mão {amount}; falta-me quanto desse ingrediente?','Diz se a quantidade que tenho, {amount}, é suficiente para preparar isto.','Achas que me chegam {amount} para a receita?','Encontrei apenas {amount}. Será preciso ir comprar mais?']}}
# Recipes are wholly synthetic. Ingredient lists are split-specific; everyday
# vocabulary overlaps in units but not the exact ingredient combinations.
PANTRY={
 'train':{'count':['ovo','limão','banana','cebola','tomate','cenoura','gema','clara','dente de alho','folha de louro','pimento','maçã','batata','laranja','abacate','curgete'],
          'mass':['açúcar','farinha de trigo','manteiga','chocolate negro','arroz','aveia','queijo ralado','amêndoa moída','cacau em pó','ervilhas','feijão','espinafres','coco ralado','nozes','sêmola','iogurte natural','mel','pão ralado','farinha de milho','sementes de sésamo'],
          'volume':['leite','água','azeite','natas','sumo de laranja','caldo de legumes','vinagre de sidra','óleo','sumo de maçã','leite de coco','caldo de peixe','vinho branco'],
          'ctx':['desta sopa','deste bolo','desta tarte','deste molho','desta sobremesa','destes queques','desta massa','deste arroz','deste guisado','deste creme','deste preparado','desta salada','desta receita de pão','deste pudim','deste assado','desta receita de biscoitos','destes crepes','desta receita de panquecas']},
 'validation':{'count':['kiwi','malagueta','pêssego','folha de gelatina','fatia de pão','posta de pescada','pera','ameixa'],
               'mass':['farinha de centeio','manteiga sem sal','queijo fresco','grão de bico','avelãs','salmão','polenta','sementes de girassol','chocolate de leite','batata-doce'],
               'volume':['sumo de pera','caldo de galinha','bebida de aveia','vinagre balsâmico','óleo de girassol','leite de amêndoa','sumo de ananás'],
               'ctx':['deste soufflé','desta quiche','desta receita de almôndegas','deste empadão','desta mousse','desta compota','deste ensopado','deste gratinado','desta receita de scones','destes pastéis']},
 'test':{'count':['lima','figo','tâmara','morango','cogumelo','castanha','nabo','rabanete','nectarina','mexilhão','camarão'],
         'mass':['farinha integral','açúcar mascavado','queijo de cabra','lentilhas','pinhões','cuscuz','bacalhau','sementes de abóbora','chocolate branco','tofu','cogumelos secos','carne picada','farinha de arroz'],
         'volume':['sumo de limão','caldo de carne','bebida de soja','vinagre de vinho branco','óleo de amendoim','leite magro','sumo de uva','polpa de tomate','cerveja','natas vegetais'],
         'ctx':['desta receita de rissóis','deste pão de ló','deste risoto','desta terrina','destas empadas','deste chutney','desta tortilha','deste caril','destas bolachas','deste clafoutis','deste estufado','deste gaspacho','desta focaccia','desta receita de bombons','deste puré','deste paté','destes folhados','desta pavlova','deste crumble']}}

# Phrases ending in "pessoas" have a grammatical repair for 1 person.
WORDS={0:'zero',1:'um',2:'dois',3:'três',4:'quatro',5:'cinco',6:'seis',7:'sete',8:'oito',9:'nove',10:'dez',11:'onze',12:'doze',13:'treze',14:'catorze',15:'quinze',16:'dezasseis',17:'dezassete',18:'dezoito',19:'dezanove',20:'vinte',21:'vinte e um',22:'vinte e dois',23:'vinte e três',24:'vinte e quatro',25:'vinte e cinco',26:'vinte e seis',27:'vinte e sete',28:'vinte e oito',29:'vinte e nove',30:'trinta',40:'quarenta',50:'cinquenta',60:'sessenta',70:'setenta',80:'oitenta',90:'noventa',100:'cem',200:'duzentos',300:'trezentos',400:'quatrocentos',500:'quinhentos',600:'seiscentos',700:'setecentos',800:'oitocentos',900:'novecentos',1000:'mil'}
FEM={'banana','cebola','cenoura','gema','clara','folha de louro','maçã','batata','laranja','curgete','malagueta','folha de gelatina','fatia de pão','posta de pescada','pera','ameixa','lima','tâmara','castanha','nectarina'}
FRACTION_WORDS={Fraction(1,3):'um terço',Fraction(2,3):'dois terços',Fraction(3,4):'três quartos',Fraction(1,4):'um quarto',Fraction(2,5):'dois quintos',Fraction(3,5):'três quintos',Fraction(4,5):'quatro quintos',Fraction(5,4):'cinco quartos',Fraction(3,2):'uma vez e meia',Fraction(5,2):'duas vezes e meia',Fraction(3):'três vezes',Fraction(4):'quatro vezes'}
FACTORS={'train':[Fraction(1,3),Fraction(2,3),Fraction(3,4),Fraction(1,4),Fraction(2,5),Fraction(3,5),Fraction(4,5),Fraction(5,4),Fraction(3,2),Fraction(5,2),Fraction(3),Fraction(4),Fraction(5),Fraction(6),Fraction(7,4),Fraction(9,10),Fraction(11,10),Fraction(6,5),Fraction(7,5),Fraction(9,4),Fraction(11,4)],
 'validation':[Fraction(1,5),Fraction(2,3),Fraction(3,4),Fraction(3,2),Fraction(7,4),Fraction(7,10),Fraction(4,3),Fraction(8,5),Fraction(9,5),Fraction(3),Fraction(5,3),Fraction(13,10)],
 'test':[Fraction(1,6),Fraction(5,6),Fraction(3,4),Fraction(5,4),Fraction(2,3),Fraction(3,2),Fraction(5,2),Fraction(7,5),Fraction(7,8),Fraction(11,8),Fraction(4,5),Fraction(9,5),Fraction(5,3),Fraction(8,3),Fraction(4),Fraction(6),Fraction(7),Fraction(8),Fraction(9),Fraction(7,3)]}

def key(s): return ' '.join(re.findall(r'\w+',unicodedata.normalize('NFKC',s).casefold()))
def dump(path,rows):
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(''.join(json.dumps(r,ensure_ascii=False,separators=(',',':'))+'\n' for r in rows),encoding='utf-8')
def jsave(path,x): path.write_text(json.dumps(x,ensure_ascii=False,indent=2),encoding='utf-8')
def words(n,fem=False):
    if n in WORDS: s=WORDS[n]
    elif n<100 and n//10*10 in WORDS: s=WORDS[n//10*10]+' e '+WORDS[n%10]
    elif 100<n<200: s='cento e '+words(n-100)
    elif n<1000: s=WORDS[n//100*100]+(' e '+words(n%100) if n%100 else '')
    else: raise ValueError(n)
    if fem:
        s=re.sub(r'\bum\b','uma',s); s=re.sub(r'\bdois\b','duas',s)
    return s

def count_name(n,name): return name if n==1 else PLURAL.get(name,name)
def amount_text(n,u,name,representation='numeric'):
    n=Fraction(n)
    val=formatar(n)
    if representation=='words' and n.denominator==1:
        val=words(int(n),not u and name in FEM)
        if u: u={'g':'grama' if n==1 else 'gramas','kg':'quilograma' if n==1 else 'quilogramas','ml':'mililitro' if n==1 else 'mililitros','l':'litro' if n==1 else 'litros','dl':'decilitro' if n==1 else 'decilitros'}[u]
    elif representation=='fraction': val=str(n)
    elif representation=='words_fraction':
        val={Fraction(1,2):'meio',Fraction(1,4):'um quarto de',Fraction(3,4):'três quartos de',Fraction(3,2):'um e meio'}.get(n,formatar(n))
        if u in {'kg','l'} and n in (Fraction(1,2),Fraction(1,4),Fraction(3,4),Fraction(3,2)):
            unit='quilo' if u=='kg' else 'litro'
            if n==Fraction(3,2): val=f'um {unit} e meio'; return val+' de '+name
            return val+' '+unit+' de '+name
    return val+' '+(u+' de '+name if u else count_name(n,name))

def canonical(n,u,name): return 'Tenho '+amount_text(n,u,name)+'.'
def pick_amount(rng,split,kind=None,repr_kind=None,allow_zero=True):
    p=PANTRY[split]
    if kind is None: kind=rng.choice(['count','mass','volume'])
    name=rng.choice(p[kind]); rep=repr_kind or 'numeric'
    if kind=='count':
        u=''; n=Fraction(rng.choice(list(range(0 if allow_zero else 1,17))))
        if rep in {'fraction','words_fraction'}:
            n=rng.choice([Fraction(1,2),Fraction(3,2),Fraction(5,2),Fraction(1,4),Fraction(3,4)])
            rep='fraction' if rep=='words_fraction' else rep
    else:
        if rep in {'fraction','words_fraction'} or (rep=='numeric' and rng.random()<.30):
            u='kg' if kind=='mass' else 'l'
            n=rng.choice([Fraction(1,4),Fraction(1,2),Fraction(3,4),Fraction(1),Fraction(5,4),Fraction(3,2),Fraction(2),Fraction(5,2),Fraction(1,8),Fraction(3,8)])
        else:
            u='g' if kind=='mass' else 'ml'
            n=Fraction(rng.choice([25,40,50,60,75,80,90,100,120,125,150,175,180,200,225,250,275,300,350,400,450,500,600,750,800,900]))
            if allow_zero and rng.random()<.025:n=Fraction(0)
        if rep=='words' and n.denominator!=1: n=Fraction(rng.choice([1,2,3]))
    return n,u,name,rep,kind

def add_amount_question(tpl,amount,kind,n):
    # Fix agreement-sensitive templates, do not use count questions for mass.
    if 'Quantos me faltam' in tpl and kind!='count': return None
    if 'Pesei' in tpl and kind!='mass': return None
    if 'guardados' in tpl and kind!='count': return None
    if 'guardados' in tpl: return None # avoids adjective-gender ambiguity
    if any(w in tpl for w in ['armário','despensa','frigorífico']): return None # no assumptions about food storage
    q=tpl.format(amount=amount)
    # For masses/volumes use agreement with quantity rather than numeric unit.
    if kind!='count' and n==1:
        q=q.replace(' chegam',' chega').replace('Chegam ','Chega ').replace('Bastam ','Basta ').replace(' são ',' é ').replace(' serão ',' será ').replace(' cobrem ',' cobre ')
    elif kind=='count' and n==1:
        q=q.replace(' chegam',' chega').replace('Chegam ','Chega ').replace('Bastam ','Basta ').replace(' são ',' é ').replace(' serão ',' será ').replace(' cobrem ',' cobre ').replace('Quantos me faltam','Quanto me falta')
    # Fractional count nouns and 0 are allowed, but not with ungrammatical wording.
    return q

def split_count(n,weights):
    alloc={k:n*w//sum(weights.values()) for k,w in weights.items()}
    for k in sorted(weights,key=lambda k:n*weights[k]%sum(weights.values()),reverse=True)[:n-sum(alloc.values())]:alloc[k]+=1
    return alloc

def b_question(rng,s,sub):
    bank=BANK[s]; p=PANTRY[s]
    if sub.startswith('pessoas_'):
        n=rng.randint(1,36 if s=='train' else 42)
        label=f'{n} pessoa'+('s' if n!=1 else '')
        text=str(n) if sub=='pessoas_algarismos' else words(n,True)
        q=rng.choice(bank['people']).format(n=text)
        if n==1:
            q=q.replace('1 pessoas','1 pessoa').replace('uma pessoas','uma pessoa')
            q=q.replace('Somos 1 à mesa','É só 1 pessoa à mesa').replace('Somos uma à mesa','É só uma pessoa à mesa').replace('somos 1 pessoas','sou 1 pessoa').replace('somos uma pessoas','sou uma pessoa')
            if re.search(r'\b(?:somos|formos|vão|vão comer)\s+(?:1|uma)\b',q,re.I):return None
        return q,label,{'mode':'people','n':n}
    if sub in ('dobro','metade'):
        mode='double' if sub=='dobro' else 'half'; label='Dobro da receita' if mode=='double' else 'Metade da receita'
        q=rng.choice(bank[mode]).format(ctx=rng.choice(p['ctx']))
        return q,label,{'mode':mode,'factor':'2' if mode=='double' else '1/2'}
    if sub=='fator':
        f=rng.choice(FACTORS[s]); rep=rng.choice(['numeric','fraction','percent','words'])
        tpl=rng.choice(bank['factor'])
        multiplicative=any(k in tpl.casefold() for k in ['multiplica','multiplicador','fator','usando {factor}','proporção de'])
        # Avoid phrases like "três vezes da receita", or confusing "multiplica por 75%".
        if rep=='percent' and not multiplicative and (f*100).denominator==1: text=f'{int(f*100)}%'
        elif rep=='words' and not multiplicative and f<1 and f in FRACTION_WORDS:text=FRACTION_WORDS[f]
        else:text=str(f) if rep=='fraction' else formatar(f)
        if ' da receita' in tpl or ' da dose' in tpl or ' do total' in tpl or ' das quantidades' in tpl or ' do original' in tpl or ' da quantidade' in tpl:
            # Natural phrasing for integers and factors >1 is multiplication rather than "3 da receita".
            if f>1 and not text.endswith('%'):
                if multiplicative: pass
                else: text=f'{formatar(f)} vezes'
        q=tpl.format(factor=text).replace('vezes da receita','vezes a receita').replace('vezes da dose','vezes a dose').replace('vezes do total','vezes o total').replace('vezes das quantidades','vezes as quantidades').replace('vezes do original','vezes o original').replace('vezes da quantidade','vezes a quantidade')
        # Numeric fractions and percent are unambiguous; decimal without multiplication is unnatural.
        if f<1 and ',' in text and not multiplicative: return None
        if f>1 and not multiplicative and not (text.endswith('%') or 'vezes' in text): return None
        return q,'Fator: '+str(f),{'mode':'factor','factor':str(f)}
    n,u,name,rep,kind=pick_amount(rng,s,repr_kind=rng.choice(['numeric','numeric','words','fraction','words_fraction']),allow_zero=False)
    if n==0:return None
    amt=amount_text(n,u,name,rep)
    tpl=rng.choice(bank['adjust']); q=tpl.format(amount=amt)
    return q,'Ajustar a: '+canonical(n,u,name),{'mode':'ingredient','n':str(n),'unit':u,'name':name,'kind':kind}

def target_b_question(rng,s,q,param,meta):
    if rng.random()>=.22: return q,param,meta
    p=PANTRY[s]
    all_names=[(kind,name) for kind in ('count','mass','volume') for name in p[kind]]
    controlling=meta.get('name')
    names=[(k,n) for k,n in all_names if not controlling or (nome_key(n)!=nome_key(controlling) and n not in controlling and controlling not in n and PLURAL.get(n,n) not in controlling and PLURAL.get(controlling,controlling) not in n)]
    kind,name=rng.choice(names); requested=PLURAL.get(name,name) if kind=='count' else name
    mode=meta['mode']
    if mode=='people':
        n=meta['n']; ntext=words(n,True) if rng.random()<.5 else str(n)
        context='para '+ntext+' '+('pessoa' if n==1 else 'pessoas')
    elif mode=='double':context='para o dobro da receita'
    elif mode=='half':context='para metade da receita'
    elif mode=='factor':
        f=Fraction(meta['factor']); context='usando o fator '+str(f)
    else:
        amount=amount_text(Fraction(meta['n']),meta['unit'],meta['name'])
        context='ao ajustar a receita para '+amount
    templates={'train':['Que quantidade de {name} uso {context}?','{context}, quanto de {name} devo pôr?','Diz-me a quantidade de {name} {context}.','Que medida de {name} fica {context}?'],
              'validation':['Confirma a quantidade ajustada de {name} {context}.','{context}, qual a medida de {name} necessária?'],
              'test':['Qual será a quantidade de {name} {context}?','{context}, que quantidade de {name} tenho de preparar?']}[s]
    q=rng.choice(templates).format(name=requested,context=context)
    q=q[0].upper()+q[1:]
    return q,param,{**meta,'target_name':name,'target_kind':kind}

def c_question(rng,s,sub):
    kind={'unidades':'count','massa':'mass','volume':'volume'}.get(sub)
    rep='words' if sub=='extenso' else rng.choice(['fraction','words_fraction','numeric']) if sub=='fracao_decimal' else 'numeric'
    if sub=='fracao_decimal':
        # Force non-integral quantities; unit conversion and words are tested.
        kind=rng.choice(['mass','volume','count']); n,u,name,rep,kind=pick_amount(rng,s,kind,rep if rep!='numeric' else 'fraction')
        if n.denominator==1:return None
        if rep=='fraction' and rng.random()<.5:rep='numeric'
    else:n,u,name,rep,kind=pick_amount(rng,s,kind,rep)
    if sub in ('massa','volume') and n.denominator!=1: return None
    if sub=='extenso' and n.denominator!=1:return None
    amt=amount_text(n,u,name,rep)
    q=add_amount_question(rng.choice(BANK[s]['compare']),amt,kind,n)
    if q is None:return None
    return q,canonical(n,u,name),{'mode':'compare','n':str(n),'unit':u,'name':name,'kind':kind}

def gen_extraction(split,task,seed,oversample=1,seen=None):
    rng=random.Random(seed); out=[]; seen=seen if seen is not None else set()
    weights=B_TYPES if task=='B' else C_TYPES
    for sub,n in split_count(round(TARGET[split]*oversample),weights).items():
        done=0; tries=0
        while done<n:
            tries+=1
            if tries>200*n: raise RuntimeError(f'Pouca variedade para {split} {task} {sub}: {done}/{n}')
            x=(b_question if task=='B' else c_question)(rng,split,sub)
            if not x:continue
            q,param,meta=x
            if task=='B' and sub not in ('pessoas_algarismos','pessoas_extenso'):q,param,meta=target_b_question(rng,split,q,param,meta)
            k=key(q)
            if k in seen:continue
            # Explicitly no question in a different partition; same split may
            # later be reused for a related task.
            seen.add(k); done+=1
            heading='Extrair parâmetros de ajuste' if task=='B' else 'Extrair quantidade disponível'
            out.append({'task':'extract_'+task,'question':q,'prompt':f'Tarefa: {heading}.\nPergunta: {q}\nParâmetros:',
                        'completion':param,'group':f'{split}_v2_extract_{task}_{sub}_{done:04d}',
                        'subtype':sub,'meta':meta,'split':split,'source':'synthetic_v2'})
    rng.shuffle(out); return out

def response_prompt(q,result):return 'Tarefa: Responder em português de Portugal. Usa apenas os dados da ferramenta. Não inventes quantidades.\nPergunta: '+q+'\nDados da ferramenta:\n'+result+'\nResposta:'

def synthetic_line(rng,s,kind=None,exclude=()):
    p=PANTRY[s]; kind=kind or rng.choice(['count','mass','volume'])
    def related(a,b):
        a,b=nome_key(a),nome_key(b)
        variants_a={a,PLURAL.get(a,a)}; variants_b={b,PLURAL.get(b,b)}
        return any(re.search(r"(?<!\w)"+re.escape(x)+r"(?!\w)",y) or re.search(r"(?<!\w)"+re.escape(y)+r"(?!\w)",x) for x in variants_a for y in variants_b)
    names=[n for n in p[kind] if not any(related(n,e) for e in exclude)]
    if not names: raise ValueError('Sem ingredientes')
    name=rng.choice(names); n=Fraction(rng.randint(1,12) if kind=='count' else rng.choice([25,40,50,60,75,80,100,120,125,150,175,200,225,250,300,350,400,450,500,600,750,800,1000]))
    u='' if kind=='count' else 'g' if kind=='mass' else 'ml'
    return {'name':name,'n':n,'unit':u,'kind':kind,'line':amount_text(n,u,name)}

def make_recipe(rng,s,required=None,n=None,qb=False):
    n=n or rng.choice([3,4,5,6]); items=[] if required is None else list(required) if isinstance(required,list) else [required]
    used={x['name'] for x in items}
    while len(items)<n:
        it=synthetic_line(rng,s,exclude=used)
        used.add(it['name']); items.append(it)
    rng.shuffle(items)
    lines=[x['line'] for x in items]
    if qb: lines.insert(rng.randrange(len(lines)+1),'sal quanto baste')
    return {'title':'Receita sintética','servings':rng.choice([2,3,4,5,6,8,10]),'ingredients':lines},items

def line_from_amount(n,u,name,kind):
    return {'name':name,'n':n,'unit':u,'kind':kind,'line':amount_text(n,u,name)}

def answer_B(row,rng):
    s=row['split']; m=row['meta']; param=row['completion']; required=None
    if m['mode']=='ingredient':
        avail=Fraction(m['n']); u=m['unit']; name=m['name']; kind=m['kind']
        # Required quantity chosen independently; equality, increase and reduction.
        if kind=='count': req=Fraction(rng.randint(1,10)); u0=''
        else:
            req=Fraction(rng.choice([50,80,100,150,200,250,300,400,500,600,750,1000,1200]))
            u0='g' if kind=='mass' else 'ml'
        required=line_from_amount(req,u0,name,kind)
    seeds=[] if required is None else [required]
    if m.get('target_name'):
        kind=m['target_kind']; u='' if kind=='count' else 'g' if kind=='mass' else 'ml'
        n=Fraction(rng.randint(1,12) if kind=='count' else rng.choice([50,75,100,150,200,250,300,400,500]))
        seeds.append(line_from_amount(n,u,m['target_name'],kind))
    r,items=make_recipe(rng,s,seeds,n=rng.choice([3,4,5]),qb=rng.random()<.22)
    factor,err=fator_ajuste(r,param)
    if err: raise AssertionError((param,r,err))
    if m['mode']=='people': expected=Fraction(m['n'],r['servings'])
    elif m['mode']=='ingredient':
        a=parse_disponivel(param.removeprefix('Ajustar a: ')); expected=a['value']/required['n']
    else:expected=Fraction(m['factor'])
    assert factor==expected
    result=escala(r,param)
    assert 'por confirmar' not in result and 'Não foi possível' not in result,(param,r,result)
    # Check every scaled line independently, including q.b. and fractions.
    truth={amount_text(x['n']*expected,x['unit'],x['name']) for x in items}
    if 'sal quanto baste' in r['ingredients']:truth.add('sal quanto baste')
    assert set(result.splitlines())==truth,(result,truth,param)
    completion='Quantidades ajustadas:\n'+result
    if m.get('target_name'):
        it=next(x for x in items if x['name']==m['target_name'])
        completion='Precisas de '+amount_text(it['n']*expected,it['unit'],it['name'])+'.'
    return {'task':'answer_B','question':row['question'],'prompt':response_prompt(row['question'],result),'completion':completion,
            'group':row['group'],'split':s,'source':'synthetic_v2','subtype':row['subtype'],'parameters':param,'recipe':r,'tool_result':result,'factor':str(factor)}

def answer_C(row,rng):
    s=row['split']; m=row['meta']; param=row['completion']; a=parse_disponivel(param)
    assert a is not None
    available=a['value']; u=a['unit']; kind=m['kind']; name=m['name']
    condition=rng.choices(['missing','equal','enough'],weights=[60,15,25])[0]
    if available==0: condition='missing'
    if condition=='equal': req=available
    elif condition=='missing':req=available+rng.choice([Fraction(1),Fraction(2),Fraction(3),Fraction(4)] if kind=='count' else [Fraction(x) for x in (25,50,75,100,150,200,250,500)])
    elif kind=='count':req=available/2 if available<=1 else max(Fraction(1),available-rng.randint(1,max(1,int(available)-1)))
    else:req=max(Fraction(1),available/2)
    if req<=0:req=Fraction(1)
    required=line_from_amount(req,u,name,kind)
    r,items=make_recipe(rng,s,required,n=rng.choice([3,4,5]),qb=rng.random()<.15)
    d=comparar(r,param)
    assert d['ok'] and d['missing']==max(Fraction(0),req-available) and d['factor']==available/req,(param,r,d)
    result=falta(r,param); completion=resposta_comparacao(r,param)
    return {'task':'answer_C','question':row['question'],'prompt':response_prompt(row['question'],result),'completion':completion,
            'group':row['group'],'split':s,'source':'synthetic_v2','subtype':row['subtype'],'parameters':param,'recipe':r,'tool_result':result,'condition':condition,'factor':str(d['factor'])}

A_BANK={
 'train':{'single':['Quanto preciso de {name}?','Que quantidade de {name} leva a receita?','Qual a quantidade de {name} a pôr?','Diz-me a quantidade de {name}.','Qual é a medida de {name} indicada?','Que quantidade de {name} uso?','Quanto de {name} entra nesta receita?','Podes indicar a quantidade de {name}?','Que quantidade de {name} tenho de pesar ou medir?','Que quantidade de {name} consta da receita?','Qual é a quantidade prevista de {name}?','Que medida de {name} devo usar no preparado?','Que quantidade de {name} leva isto?'],
 'list':['Quais são os ingredientes?','Dá-me a lista completa dos ingredientes.','O que preciso de usar para preparar a receita?','Indica todos os ingredientes e respetivas quantidades.','Mostra as quantidades de tudo o que é necessário.','Que ingredientes leva isto?','Faz uma lista dos ingredientes com as medidas.','Diz-me tudo o que entra na receita.','Quero ver os ingredientes todos.','Preciso da lista de ingredientes e doses.'],
 'multi':['Que quantidades de {a} e {b} uso?','Diz-me quanto preciso de {a} e de {b}.','Quanto de {a} e quanto de {b} devo pôr?','Indica as medidas de {a} e {b}.','Que quantidade pede de {a} e de {b}?','Quais as medidas de {a} e de {b}?'],
 'presence':['Esta receita leva {name}?','É preciso usar {name}?','Tem {name} na lista de ingredientes?','Entra {name} nesta receita?','Preciso de ter {name} para preparar isto?','Há {name} entre os ingredientes?'],
 'component':['Quais são os ingredientes do {section}?','Que quantidades uso no {section}?','Diz-me o que leva o {section}.','Quanto de {name} leva o {section}?','Que medida de {name} uso no {section}?','Indica a quantidade de {name} para o {section}.']},
 'validation':{'single':['Que quantidade foi indicada para {name}?','Confirma quanto de {name} tenho de usar.','Qual é a dose prevista para {name}?','Quanto é que esta receita pede de {name}?','Que medida está prevista para {name}?'],
 'list':['Indica a lista integral dos ingredientes, incluindo quantidades.','Preciso de saber as medidas de todos os ingredientes.','Que ingredientes estão previstos nesta preparação?','Apresenta todos os ingredientes da dose indicada.'],
 'multi':['Indica quanto leva de {a} e também de {b}.','Qual é a dose de {a} e a de {b}?','Confirma as quantidades indicadas para {a} e {b}.'],
 'presence':['A lista inclui {name}?','Está previsto usar {name}?','Há indicação de {name} nos ingredientes?'],
 'component':['O que está indicado para o {section}?','Que ingredientes pertencem ao {section}?','Confirma a quantidade de {name} que entra no {section}.','Quanto é que o {section} pede de {name}?']},
 'test':{'single':['Que quantidade devo reservar de {name}?','A dose indicada de {name} é quanto?','Diz qual é a quantidade de {name} nesta receita.','Quanto de {name} tenho de preparar?','Qual é a medida de {name} que consta da lista?','Que quantidade se pede de {name}?','Quanto está previsto utilizar de {name}?'],
 'list':['Enumera todos os ingredientes com as quantidades indicadas.','Quero consultar a lista de ingredientes completa.','De que ingredientes necessito, e em que quantidades?','Dá-me todas as medidas da lista original.','Quais são as quantidades previstas para cada ingrediente?'],
 'multi':['Dá-me a quantidade indicada para {a}, e para {b} também.','Preciso das duas medidas: a de {a} e a de {b}.','Quais são as quantidades previstas de {a} e {b}?','Diz quanto está previsto usar de {a} e quanto de {b}.'],
 'presence':['A receita contém {name} como ingrediente?','É indicado algum {name} nesta preparação?','Tenho de contar com {name} entre os ingredientes?','Está {name} na lista original?'],
 'component':['Quero consultar os ingredientes do {section}.','Indica as medidas que pertencem ao {section}.','Que quantidade está indicada de {name} no {section}?','Diz quanto de {name} está previsto para o {section}.']}}

def a_rows(s,seed,seen_other,count=None):
    rng=random.Random(seed); out=[]; seen_prompt=set(); bank=A_BANK[s]
    weights=split_count(count or TARGET[s],A_TYPES); group_n=0
    for sub,needed in weights.items():
        done=0; attempts=0
        while done<needed:
            attempts+=1
            if attempts>needed*100: raise RuntimeError((s,sub,done))
            r,items=make_recipe(rng,s,n=rng.choice([3,4,5,6]),qb=rng.random()<.15)
            if sub=='especifico':
                # Explicit round-robin position across different list sizes.
                it=items[done%len(items)]; name=it['name']
                name=count_name(it['n'],name) if it['kind']=='count' else name
                if it['kind']=='count' and rng.random()<.30:
                    noun=PLURAL.get(it['name'],it['name']); wh='Quantas' if it['name'] in FEM else 'Quantos'
                    template={'train':f'{wh} {noun} preciso?', 'validation':f'{wh} {noun} tenho de separar?', 'test':f'{wh} {noun} pede a receita?'}[s]
                    q=template
                else:q=rng.choice(bank['single']).format(name=name)
                if 'Quanto '+name in q and it['kind']=='count':continue
                comp='Precisas de '+it['line']+'.'
                if 'sal quanto baste' in r['ingredients'] and rng.random()<.40:
                    q={'train':'Quanto sal devo usar?','validation':'Qual é a quantidade de sal indicada?','test':'Que quantidade de sal está prevista?'}[s]
                    comp='Sal quanto baste.'
            elif sub=='lista':
                q=rng.choice(bank['list']); comp='Vais precisar de:\n'+'\n'.join(r['ingredients'])
            elif sub=='varios':
                a,b=rng.sample(items,2)
                q=rng.choice(bank['multi']).format(a=PLURAL.get(a['name'],a['name']),b=PLURAL.get(b['name'],b['name'])); comp='Precisas de:\n'+a['line']+'\n'+b['line']
            elif sub=='presenca':
                positive=done%2==0
                name=rng.choice(items)['name'] if positive else rng.choice([x for k in ('count','mass','volume') for x in PANTRY[s][k] if all(nome_key(x)!=nome_key(i['name']) and nome_key(x) not in i['name'] and i['name'] not in nome_key(x) for i in items)])
                q=rng.choice(bank['presence']).format(name=PLURAL.get(name,name))
                comp=('Sim. A lista inclui '+next(i['line'] for i in items if i['name']==name)+'.' if positive else 'Não. Esse ingrediente não consta da lista.')
            else:
                section=rng.choice({'train':['recheio','molho','creme'],'validation':['merengue','glacé'],'test':['coulis','caramelo','acompanhamento']}[s]); sections=[('preparado base',items[:2]),(section,items[2:])]
                entries=[]; lines=[]
                for name,group in sections:
                    entries.append({'text':'Para o '+name,'kind':'section'}); entries.extend({'text':x['line'],'kind':'numeric','section':'Para o '+name} for x in group)
                    lines.extend(x['line'] for x in group)
                r['ingredient_entries']=entries; r['ingredients']=lines
                it=rng.choice(items[2:]); tpl=rng.choice(bank['component'])
                q=tpl.format(section=section,name=PLURAL.get(it['name'],it['name']))
                comp='Precisas de '+it['line']+'.' if '{name}' in tpl else 'Para o '+section+':\n'+'\n'.join(x['line'] for x in items[2:])
            result=ingredientes(r); p=response_prompt(q,result)
            if key(q) in seen_other or key(p) in seen_prompt:continue
            seen_prompt.add(key(p));done+=1;group_n+=1
            out.append({'task':'answer_A','question':q,'prompt':p,'completion':comp,'group':f'{s}_v2_answer_A_{group_n:04d}','split':s,'source':'synthetic_v2','subtype':sub,'recipe':r,'tool_result':result})
    rng.shuffle(out);return out

def load_stage3(path):
    path=Path(path); data={}
    if path.is_file():
        with zipfile.ZipFile(path) as z:
            for s in SPLITS:data[s]=[json.loads(x) for x in z.read(s+'.jsonl').splitlines() if x.strip()]
    else:
        for s in SPLITS:data[s]=[json.loads(x) for x in (path/(s+'.jsonl')).read_text(encoding='utf-8').splitlines() if x.strip()]
    for s,rows in data.items():assert Counter(r['label'] for r in rows)==dict.fromkeys(CLASSES,CLASS_TARGET[s])
    return data

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--stage3',required=True);p.add_argument('--out',required=True);p.add_argument('--oversample',type=float,default=1.30)
    a=p.parse_args();out=Path(a.out);out.mkdir(parents=True,exist_ok=True)
    old=load_stage3(a.stage3); all_old={key(r['question']) for rows in old.values() for r in rows}; seen=set(all_old)
    meta={'targets':TARGET,'oversample':a.oversample,'counts':{},'note':'Candidatos sintéticos não aprovados; nenhuma receita real usada para treino.'}
    for j,s in enumerate(['test','validation','train']):
        b=gen_extraction(s,'B',100+j,oversample=a.oversample,seen=seen)
        c=gen_extraction(s,'C',200+j,oversample=a.oversample,seen=seen)
        dump(out/(s+'_extraction_pool.jsonl'),b+c)
        # A is independent of the extraction candidates; no identical question across partitions.
        aa=a_rows(s,300+j,seen_other=seen-{key(r['question']) for r in old[s] if r['label']=='A'},count=round(TARGET[s]*a.oversample))
        seen.update(key(r['question']) for r in aa)
        dump(out/(s+'_answer_A.jsonl'),aa)
        # Check paired answer construction for every extraction candidate.
        rng=random.Random(400+j); bb=[answer_B(r,rng) for r in b]; cc=[answer_C(r,rng) for r in c]
        dump(out/(s+'_answer_B_pool.jsonl'),bb);dump(out/(s+'_answer_C_pool.jsonl'),cc)
        meta['counts'][s]={'extract_B_pool':len(b),'extract_C_pool':len(c),'answer_A':len(aa),'answer_B_pool':len(bb),'answer_C_pool':len(cc),'B_subtypes':dict(Counter(r['subtype'] for r in b)),'C_subtypes':dict(Counter(r['subtype'] for r in c))}
        print(s,meta['counts'][s],flush=True)
    jsave(out/'manifest_candidatos.json',meta)

if __name__=='__main__':main()
