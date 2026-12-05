"""C1 v2: cálculos exatos, ajuste por fator ou ingrediente, comparação.
Compatibilidade com A-K; D-H continuam sem novas ferramentas.
Não usa modelos para cálculos. Nomes de ingredientes por correspondência
conservadora; nenhuma inferência de pesos por unidade ou de ingredientes.
"""
from fractions import Fraction
import re
import unicodedata
from tools_c1_legacy import (receita, ingredientes, fallback, pendente, normalizar,
    numero, quantidade, formatar, ajustar_linha as ajustar_linha_legacy, corrigir_unidade, NUM)

# Apenas pares de flexão explícitos, sem lematização agressiva.
PAIRS=(('ovo','ovos'),('limão','limões'),('lima','limas'),('laranja','laranjas'),
 ('banana','bananas'),('maçã','maçãs'),('pera','peras'),('cebola','cebolas'),
 ('tomate','tomates'),('cenoura','cenouras'),('batata','batatas'),('gema','gemas'),
 ('clara','claras'),('dente de alho','dentes de alho'),('kiwi','kiwis'),
 ('pimento','pimentos'),('curgete','curgetes'),('abacate','abacates'),
 ('pêssego','pêssegos'),('ameixa','ameixas'),('folha de louro','folhas de louro'),
 ('folha de gelatina','folhas de gelatina'),('fatia de pão','fatias de pão'),
 ('posta de pescada','postas de pescada'),('malagueta','malaguetas'),
 ('cogumelo','cogumelos'),('castanha','castanhas'),('morango','morangos'),
 ('figo','figos'),('tâmara','tâmaras'),('pêra','pêras'),('nectarina','nectarinas'),
 ('rabanete','rabanetes'),('nabo','nabos'),('mexilhão','mexilhões'),('camarão','camarões'))
ALIASES={word:sing for sing,pl in PAIRS for word in (sing,pl)}
PLURAL=dict(PAIRS)
UNITS={'kg':('massa',Fraction(1000),'g'),'g':('massa',Fraction(1),'g'),
       'mg':('massa',Fraction(1,1000),'g'),'l':('volume',Fraction(1000),'ml'),
       'dl':('volume',Fraction(100),'ml'),'cl':('volume',Fraction(10),'ml'),
       'ml':('volume',Fraction(1),'ml')}
ERROR='Não foi possível confirmar uma quantidade comparável para esse ingrediente.'
AMBIG='É necessário esclarecer a quantidade desse ingrediente.'
BAD_PARAMS='É necessário confirmar o ingrediente e a quantidade disponível.'
BAD_SCALE='Não foi possível confirmar um fator de ajuste positivo.'


def nome_key(s):
    s=' '.join(unicodedata.normalize('NFKC',s).casefold().split())
    return ALIASES.get(s,s)


def parte(s):
    """tipo, conversão para base, nome original normalizado, unidade base."""
    s=' '.join(unicodedata.normalize('NFKC',s).casefold().split())
    m=re.fullmatch(r'(kg|g|mg|l|dl|cl|ml)\s+(?:de\s+)?(.+)',s)
    if m:
        tp,f,u=UNITS[m[1]]
        return tp,f,m[2],u
    # Não interpretar colher, chávena, embalagem etc. como unidades de alimento.
    s=re.sub(r'^(?:unidades?|unid\.)\s+(?:de\s+)?','',s)
    if re.match(r'^(?:colher(?:es)?|cháv\.|chávenas?|emb\.|embalage(?:m|ns)|latas?|copos?|frascos?|saquetas?)\b',s):
        return None
    if not s or re.search(r'[\d+()]',s): return None
    return 'unidade',Fraction(1),s,''


def parse_disponivel(text):
    if not isinstance(text,str): return None
    m=re.fullmatch(r'Tenho ('+NUM+r') (.+)\.',normalizar(text.strip()))
    if not m: return None
    try: n=numero(m[1])
    except (ValueError,ZeroDivisionError): return None
    p=parte(m[2])
    if n<0 or p is None: return None
    tp,f,name,u=p
    return {'value':n*f,'type':tp,'name':name,'key':nome_key(name),'unit':u}


def ajustar_linha(t,fator):
    m=re.fullmatch(r"("+NUM+r")\s+(.+)",normalizar(t.strip()))
    if m and nome_key(m[2]) in PLURAL:
        n=numero(m[1])*fator
        if n<=0: return None
        k=nome_key(m[2])
        return formatar(n)+" "+(k if n==1 else PLURAL[k])
    return ajustar_linha_legacy(t,fator)


def match_required(r,available):
    if not r or available is None: return None,BAD_PARAMS
    entries=r.get('ingredient_entries') or [{'text':t,'kind':'ingredient'} for t in r.get('ingredients',[])]
    matches=[]; suspects=[]
    name=available['key']
    variants={name,PLURAL.get(name,name),available['name']}
    # Uma entrada por ingrediente; não somar componentes ou quantidades pendentes.
    for e in entries:
        if e.get('kind') in {'section','equipment','extraction_artifact'}: continue
        text=e.get('text','')
        normalized=unicodedata.normalize('NFKC',text).casefold()
        mentions=any(re.search(r'(?<!\w)'+re.escape(v)+r'(?!\w)',normalized) for v in variants)
        q=quantidade(text)
        p=parte(q[1]) if q and not re.search(r'\+|\(\s*\d',normalizar(text)) else None
        if p and nome_key(p[2])==name:
            if pendente(e) or ajustar_linha(text,Fraction(1)) is None:
                suspects.append(text)
            else: matches.append((p[0],q[0]*p[1],p[2],p[3]))
        elif mentions:
            # e.g. outro componente, "sumo de limão", q.b., embalagem ou nome qualificado.
            # Não inferir que é a mesma quantidade; falhar de modo conservador.
            suspects.append(text)
    if len(matches)>1 or (matches and suspects): return None,AMBIG
    if not matches or matches[0][0]!=available['type']: return None,ERROR
    tp,n,original,u=matches[0]
    if n<=0: return None,ERROR
    return {'value':n,'type':tp,'name':original,'key':name,'unit':u},None


def quantidade_texto(n,p):
    if p['unit']: return f"{formatar(n)} {p['unit']} de {p['name']}"
    k=p['key']; name=k if n==1 else PLURAL.get(k,p['name'])
    return f'{formatar(n)} {name}'


def comparar(r,extraido):
    a=parse_disponivel(extraido)
    req,err=match_required(r,a)
    if err: return {'ok':False,'error':err}
    missing=max(Fraction(0),req['value']-a['value'])
    return {'ok':True,'required':req,'available':a,'missing':missing,
            'factor':a['value']/req['value']}


def fracao(f):
    return str(f.numerator) if f.denominator==1 else str(f)


def falta(r,extraido):
    d=comparar(r,extraido)
    if not d['ok']: return d['error']
    req,a=d['required'],d['available']
    lines=['Quantidade necessária: '+quantidade_texto(req['value'],req)+'.',
           'Quantidade disponível: '+quantidade_texto(a['value'],req)+'.']
    if d['missing']==0:
        lines.append('A quantidade disponível é suficiente.')
    else:
        lines.append('Quantidade em falta: '+quantidade_texto(d['missing'],req)+'.')
        if d['factor']>0:
            lines.append('Proporção possível por este ingrediente: '+fracao(d['factor'])+' da receita.')
        else:
            lines.append('Não é possível preparar uma dose positiva mantendo este ingrediente.')
    return '\n'.join(lines)


def resposta_comparacao(r,extraido):
    """Referência determinística/fallback: não promete que os outros ingredientes chegam."""
    d=comparar(r,extraido)
    if not d['ok']: return d['error']
    req=d['required']; need=quantidade_texto(req['value'],req)
    if d['missing']==0: return f'A quantidade disponível é suficiente. A receita precisa de {need}.'
    missing=quantidade_texto(d['missing'],req)
    # Verbos impessoais para frações; não inventar género/número.
    msg=f'A receita precisa de {need}. Quantidade em falta: {missing}.'
    if d['factor']>0:
        f=fracao(d['factor'])
        msg+=f' Podes fazer {f} da receita, se tiveres os restantes ingredientes nas quantidades ajustadas.'
    else: msg+=' Sem esse ingrediente não é possível manter as proporções da receita.'
    return msg


def fator_ajuste(r,extraido):
    if not r or not isinstance(extraido,str): return None,BAD_SCALE
    t=extraido.strip()
    if t=='Dobro da receita': return Fraction(2),None
    if t=='Metade da receita': return Fraction(1,2),None
    m=re.fullmatch(r'(\d+) pessoa(?:s)?',t)
    if m:
        if not re.fullmatch(r'[1-9]\d*',str(r.get('servings',''))):
            return None,'Não foi possível confirmar o número de doses da receita.'
        f=Fraction(int(m[1]),int(r['servings']))
    elif t.startswith('Fator: '):
        m=re.fullmatch(r'Fator: ('+NUM+r')',normalizar(t))
        if not m: return None,BAD_SCALE
        try: f=numero(m[1])
        except (ValueError,ZeroDivisionError): return None,BAD_SCALE
    elif t.startswith('Ajustar a: '):
        d=comparar(r,t.removeprefix('Ajustar a: '))
        if not d['ok']: return None,d['error']
        f=d['factor']
    else: return None,BAD_SCALE
    return (f,None) if f>0 else (None,BAD_SCALE)


def escala(r,extraido):
    f,err=fator_ajuste(r,extraido)
    if err: return err
    entries=r.get('ingredient_entries') or [{'text':x,'kind':'ingredient'} for x in r.get('ingredients',[])]
    lines=[]; pending=0; adjusted=0
    for e in entries:
        t=corrigir_unidade(e['text']); kind=e.get('kind')
        if kind in {'equipment','extraction_artifact'}: continue
        if kind=='section': lines.append(t); continue
        if pendente(e):
            lines.append(e['text']+' (quantidade original; por confirmar, não ajustada)'); pending+=1; continue
        if re.search(r'quanto baste|a gosto|\bq\.\s*b\.',t,re.I):
            lines.append(t); continue
        try: result=ajustar_linha(t,f)
        except (ValueError,ZeroDivisionError): result=None
        if result is None:
            lines.append(e['text']+' (quantidade original; por confirmar, não ajustada)'); pending+=1
        else:
            lines.append(result); adjusted+=1
    if pending:
        aviso=('Ajuste parcial: confirma as quantidades assinaladas antes de preparar a receita.' if adjusted
               else 'Não foi possível ajustar as quantidades numéricas; confirma os valores assinalados.')
        lines.insert(0,aviso)
    return '\n'.join(lines) or 'Não existem ingredientes disponíveis.'


def executar(intent,r=None,pergunta='',extrair=None):
    if intent=='INGREDIENTS': return ingredientes(r)
    if intent not in {'SCALE_QUANTITIES','MISSING_QUANTITY'}: return fallback(intent)
    if extrair is None: return 'É necessário extrair os parâmetros da pergunta.'
    instruction=('Extrai número de pessoas, dobro, metade, Fator: N, ou Ajustar a: Tenho N ingrediente. Usa algarismos.'
                 if intent=='SCALE_QUANTITIES' else 'Extrai a quantidade disponível e o ingrediente. Formato: Tenho N ingrediente. Usa algarismos.')
    text=extrair(instruction,pergunta)
    if not isinstance(text,str): return fallback('UNCLEAR')
    return (escala if intent=='SCALE_QUANTITIES' else falta)(r,text.strip())
