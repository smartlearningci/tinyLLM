#!/usr/bin/env python3
"""Revisão semântica seletiva Stage 4, retoma com caches, montagem multitarefa.
Apenas o comando local Codex é externo. Não treina e nunca altera Stage 3.
Não produz um dataset final se faltarem quotas ou existirem conflitos.
"""
import argparse, csv, hashlib, json, os, random, re, subprocess, tempfile, time, threading, fcntl
from concurrent.futures import ThreadPoolExecutor, as_completed
from collections import Counter, defaultdict
from fractions import Fraction
from pathlib import Path
from gerar_candidatos_v2 import (TARGET,CLASS_TARGET,B_TYPES,C_TYPES,A_TYPES,SPLITS, key, dump, jsave,
    split_count, load_stage3, b_question, c_question, target_b_question, a_rows, answer_B, answer_C, classification_prompt)
from tools_c1 import parse_disponivel, numero, normalizar, NUM
from classificador_c0 import CLASSES
from treinar_multitarefa_c0 import read_data, TASKS
import zipfile

ROOT=Path(__file__).resolve().parents[1]
VERSION='stage4-review-v1'
STYLES=['curta','direta','coloquial','implicita','erro','complexa']
# Distinguish the comparison from an actual request to rescale. The selected
# recipe exists, but no conversation history may be assumed.
RULES=("Há uma receita selecionada, sem histórico de conversa. Português europeu. "
 "A: consulta dos ingredientes previstos, quantidade, presença, lista, componente já previsto; não adaptação. "
 "B: ajuste explícito das quantidades para número de pessoas, dobro, metade, qualquer fator positivo (fração, decimal, percentagem inequívoca) ou quantidade positiva de UM ingrediente de referência. Pode pedir todas as medidas ou uma medida ajustada. "
 "Exemplos B: 'E para seis pessoas?', 'Faz 3/4 da receita', 'Ajusta a receita para 3 limões'. Consulta apenas do rendimento atual, sem ajuste, é J. "
 "C: pergunta se a quantidade disponível chega ou quanto falta, com ingrediente e quantidade disponíveis identificáveis na própria pergunta. NÃO exige que o utilizador indique a quantidade necessária. 'Tenho 3 limões. Chegam?' é C. "
 "Não confundir C com B: comparação é C; pedido explícito de alterar as proporções é B. Disponibilidade isolada sem pedido ou comparação é K. "
 "D: alternativa/substituição explícita de ingrediente. E: passo, ordem, primeiro/último, momento de adicionar ou passo seguinte com passo atual indicado. "
 "F: como executar técnica culinária, não momento/duração. G: duração da confeção/preparação, não conservação. H: temperatura de preparação/confeção, não conservação. "
 "I: fora da culinária. J: pedido culinário claro não suportado: criar receitas, armazenamento, nutrição, utensílios, compras, métodos alternativos, custo, empratamento, consulta de rendimento sem ajuste, unidades finais sem número de pessoas, ajuste simultâneo por vários ingredientes. "
 "K: intenção ambígua, parâmetros essenciais em falta, ausência isolada, várias intenções distintas não integradas. Não confundir pedido claro mas não suportado com ambiguidade. "
 "B usa exatamente um formato: N pessoas (1 pessoa no singular), Dobro da receita, Metade da receita, Fator: N (fração exata simplificada, sem percentagem), Ajustar a: Tenho N [unidade de] ingrediente. "
 "C usa Tenho N [unidade de] ingrediente. Usa algarismos; g/kg/mg/ml/dl/cl/l para massa/volume. Não extraías a quantidade necessária. Não inventes números, ingredientes ou unidades. "
 "Fator: 3/4 para 75%, três quartos ou 0,75; Fator: 3 para triplicar; dobro/metade têm formatos próprios. Quantidades de colher/chávena/embalagem não comparáveis com massa ou volume devem ser J se o pedido for explícito, K se falta informação essencial. "
 "Subtipo B0 número de pessoas em algarismos, B1 por extenso, B2 dobro, B3 metade, B4 fator diferente de dobro/metade, B5 ajuste por ingrediente. "
 "C: prioridade a fração/decimal (4), depois número por extenso (3), nos restantes unidades (0), massa (1), volume (2). A4 tem prioridade quando há componente nomeado. "
 "Considera naturalidade e correção semântica separadamente. Erros de escrita realistas não tornam automaticamente a pergunta inválida. "
 "Para B/C, um pedido com quantidade e ingrediente disponíveis pode ter a quantidade necessária na mesma frase; usa apenas a quantidade disponível. "
 "Se uma pergunta pedir claramente consulta ou adaptação de uma quantidade, não a rejeites só por usar linguagem coloquial. Não resolvas a receita.")
QUOTA_ERRORS=('usage limit','usage cap','quota exceeded','rate limit exceeded','rate_limit_exceeded','too many requests','usage_limit_reached','weekly usage','limit reached')


def compact(x):return json.dumps(x,ensure_ascii=False,separators=(',',':'))
def digest(x):return hashlib.sha256(compact(x).encode()).hexdigest()
def read(path):return json.loads(Path(path).read_text(encoding='utf-8'))
def rows(path):return [json.loads(x) for x in Path(path).read_text(encoding='utf-8').splitlines() if x.strip()]
def atomic_json(path,obj):
    path=Path(path); path.parent.mkdir(parents=True,exist_ok=True)
    tmp=path.with_suffix('.tmp');tmp.write_text(json.dumps(obj,ensure_ascii=False,indent=2),encoding='utf-8');tmp.replace(path)
def atomic_rows(path,obj):
    path=Path(path);tmp=path.with_suffix('.tmp');dump(tmp,obj);tmp.replace(path)


def taxonomy(source):
    with zipfile.ZipFile(source) as z:sub=json.loads(z.read('manifest.json'))['taxonomy']
    sub['B']=['número de pessoas em algarismos','número de pessoas por extenso','dobro da receita','metade da receita','fator positivo diferente de dobro e metade','ajuste explícito por quantidade de um ingrediente']
    sub['C']=['contagem disponível de unidades, com comparação','massa disponível, com comparação','volume disponível, com comparação','quantidade disponível por extenso, com comparação','quantidade fracionária ou decimal disponível, com comparação']
    sub['J'][6]='consulta de rendimento atual sem ajuste explícito ou ajuste para número de unidades finais, não suportado'
    sub['K'][1]='comparação em que a quantidade disponível não é conhecida ou não é identificável'
    return sub


def param_signature(label,text):
    if not isinstance(text,str):return None
    t=' '.join(text.split())
    # Normalizar exclusivamente o envelope textual da resposta do auditor.
    # Não alterar números, unidades, ingredientes ou intenções.
    # O contrato de saída do Tiny LLM e as ferramentas continuam estritos.
    if label=='B' and t.startswith('Ajustar a: ') and not t.startswith('Ajustar a: Tenho '):
        t='Ajustar a: Tenho '+t.removeprefix('Ajustar a: ')
    if ((label=='C' and t.startswith('Tenho ')) or
        (label=='B' and t.startswith('Ajustar a: Tenho '))) and not t.endswith('.'):
        t+='.'
    if label=='C' or (label=='B' and t.startswith('Ajustar a: ')):
        d=parse_disponivel(t.removeprefix('Ajustar a: ') if label=='B' else t)
        if d is None or (label=='B' and d['value']<=0):return None
        return ('ingredient',d['type'],d['key'],d['value'])
    if label!='B':return None
    if t=='Dobro da receita':return ('factor',Fraction(2))
    if t=='Metade da receita':return ('factor',Fraction(1,2))
    m=re.fullmatch(r'(\d+) pessoa(?:s)?',t)
    if m and int(m[1])>0:return ('people',int(m[1]))
    m=re.fullmatch(r'Fator: ('+NUM+r')',normalizar(t))
    if m:
        try:
            f=numero(m[1]);return ('factor',f) if f>0 else None
        except (ValueError,ZeroDivisionError):pass
    return None


def b_subtype(signature,q):
    if not signature:return None
    if signature[0]=='people':return 0 if re.search(r'\d',q) else 1
    if signature[0]=='ingredient':return 5
    return 2 if signature[1]==2 else 3 if signature[1]==Fraction(1,2) else 4


class Pause(Exception):pass

class Codex:
    def __init__(self,a,folder):
        self.a=a;self.folder=folder;folder.mkdir(parents=True,exist_ok=True)
        self.lock=threading.Lock();self.stopped=threading.Event();self.calls=0
    def call(self,kind,payload,prompt,schema):
        ident=digest([VERSION,kind,self.a.model,self.a.reasoning,payload,prompt,schema]); dest=self.folder/(kind+'_'+ident+'.json')
        if dest.exists():return read(dest)['result']
        # Recover a complete output from disk, including attempts interrupted after completion.
        for p in sorted(self.folder.glob(kind+'_'+ident+'.*.out.json'),reverse=True):
            ep=p.with_name(p.name.replace('.out.json','.events.jsonl'))
            if not ep.exists() or '"turn.completed"' not in ep.read_text(encoding='utf-8',errors='replace'):continue
            try:r=read(p)
            except (ValueError,OSError):continue
            if isinstance(r,dict):
                atomic_json(dest,{'kind':kind,'payload':payload,'result':r,'recovered':True});return r
        for retry in range(self.a.attempts):
            with self.lock:
                if self.stopped.is_set():raise Pause('Execução pausada.')
                if self.a.max_new_calls and self.calls>=self.a.max_new_calls:
                    self.stopped.set();raise Pause('Limite local de chamadas atingido; retomar com o mesmo comando.')
                self.calls+=1;call_id=self.calls
            attempt=1
            while (self.folder/(kind+'_'+ident+f'.{attempt:03d}.events.jsonl')).exists():attempt+=1
            prefix=self.folder/(kind+'_'+ident+f'.{attempt:03d}')
            ev=Path(str(prefix)+'.events.jsonl');err=Path(str(prefix)+'.stderr.txt');op=Path(str(prefix)+'.out.json')
            start=time.monotonic()
            with tempfile.TemporaryDirectory() as d:
                sp=Path(d)/'schema.json';sp.write_text(compact(schema),encoding='utf-8')
                cmd=[self.a.codex,'--ask-for-approval','never','-c','model_reasoning_effort='+self.a.reasoning,'exec','--sandbox','read-only','--skip-git-repo-check','--output-schema',str(sp),'--json','-o',str(op.resolve()),'--model',self.a.model,'-']
                timed=False
                with ev.open('w',encoding='utf-8') as eo,err.open('w',encoding='utf-8') as er:
                    try:
                        proc=subprocess.Popen(cmd,stdin=subprocess.PIPE,stdout=eo,stderr=er,text=True,cwd=d)
                    except FileNotFoundError as e:self.stopped.set();raise Pause('Codex não encontrado no PATH.') from e
                    try:proc.communicate(input=prompt,timeout=self.a.timeout)
                    except subprocess.TimeoutExpired:
                        timed=True;proc.kill();proc.communicate()
                    except BaseException:
                        proc.kill();proc.communicate();raise
                raw=ev.read_text(encoding='utf-8',errors='replace');stderr=err.read_text(encoding='utf-8',errors='replace')
                if any(x in (raw+stderr).casefold() for x in QUOTA_ERRORS):self.stopped.set();raise Pause('Plafond/limite Codex; chamadas em curso ficam guardadas.')
                try:r=read(op)
                except (ValueError,OSError):r=None
                completed='"turn.completed"' in raw
                if isinstance(r,dict) and (completed or (not timed and proc.returncode==0)):
                    atomic_json(dest,{'kind':kind,'payload':payload,'result':r,'seconds':round(time.monotonic()-start,2),'call':call_id})
                    print(kind,'chamada',call_id,'segundos',round(time.monotonic()-start,1),flush=True);return r
                print(kind,'chamada',call_id,'timeout' if timed else 'resposta inválida',f'tentativa {retry+1}/{self.a.attempts}',flush=True)
                if retry+1<self.a.attempts and self.stopped.wait(min(30,5*2**retry)):raise Pause('Execução pausada.')
        raise Pause(f'Lote {kind} sem resposta válida após {self.a.attempts} tentativas. Retomar para tentar novamente.')


def audit_schema():
    props={'id':{'type':'integer'},'label':{'type':'string','enum':list(CLASSES)},'subtype':{'type':'integer'},
           'parameters':{'type':'string'},'certain':{'type':'boolean'},'natural':{'type':'boolean'},'style':{'type':'string','enum':STYLES}}
    return {'type':'object','properties':{'decisions':{'type':'array','items':{'type':'object','properties':props,'required':list(props),'additionalProperties':False}}},'required':['decisions'],'additionalProperties':False}


def audit_batch(client,qs,sub,revision):
    payload={'questions':qs,'revision':revision,'taxonomy':sub}
    prompt=('Auditoria cega e independente de intenção e extração. '+RULES+'\nSubtipos numerados a partir de zero: '+compact(sub)+
            '\nDevolve decisions com id, label, subtype (ou -1 se não encaixar), parameters (string vazia se não for B/C), certain, natural, style. '
            'certain refere-se à intenção inequívoca; natural refere-se a português europeu plausível. Um erro de escrita realista pode ser natural. '
            'Style: curta (2 a 5 palavras), direta, coloquial, implicita, erro, complexa. Não vejas respostas esperadas: classifica apenas o texto. '
            'IDs únicos, não omitas perguntas. Perguntas: '+compact([{'id':i,'q':q} for i,q in enumerate(qs)]))
    raw=client.call('audit',payload,prompt,audit_schema()).get('decisions',[])
    if not isinstance(raw,list):return []
    counts=Counter(x['id'] for x in raw if isinstance(x,dict) and type(x.get('id')) is int)
    valid=[]
    for d in raw:
        if not isinstance(d,dict):continue
        i=d.get('id');label=d.get('label');st=d.get('subtype')
        if type(i) is not int or not 0<=i<len(qs) or counts[i]!=1 or not isinstance(label,str) or label not in sub:continue
        if type(st) is not int or not -1<=st<len(sub[label]) or type(d.get('certain')) is not bool or type(d.get('natural')) is not bool:continue
        if d.get('style') not in STYLES or not isinstance(d.get('parameters'),str):continue
        valid.append({'question':qs[i],**d})
    return valid


def review_questions(client,questions,sub,votes,work,workers,batch):
    unique={key(q):q for q in questions}; total=len(unique)
    revisions_path=work/'audit_revisions.json'
    revisions=read(revisions_path) if revisions_path.exists() else {}
    # Store every valid decision immediately. No re-audit of good IDs when a batch is partial.
    for revision in range(3):
        missing=[q for k,q in sorted(unique.items()) if k not in votes]
        if not missing:return
        n=max(1,batch//(2**revision));batches=[missing[i:i+n] for i in range(0,len(missing),n)]
        print('Auditoria:',total-len(missing),'/',total,'já avaliadas; restantes',len(missing),'lotes',len(batches),flush=True)
        errors=[]
        # Waves avoid a long queued backlog if a quota is reached. A single
        # timeout does not block unrelated batches; later rounds split missing IDs.
        for offset in range(0,len(batches),workers):
            wave=batches[offset:offset+workers]
            with ThreadPoolExecutor(max_workers=workers) as pool:
                fs={pool.submit(audit_batch,client,b,sub,revisions.get(digest(b),0)):b for b in wave}
                for f in as_completed(fs):
                    b=fs[f]
                    try:
                        ds=f.result()
                        for d in ds:votes[key(d['question'])]=d
                        if len(ds)<len(b):revisions[digest(b)]=revisions.get(digest(b),0)+1
                    except Pause as e:errors.append(str(e))
                    atomic_json(work/'votes.json',votes);atomic_json(revisions_path,revisions)
            if client.stopped.is_set():raise Pause(errors[0] if errors else 'Execução pausada.')
    missing=[q for k,q in unique.items() if k not in votes]
    if missing:
        atomic_json(work/'auditorias_pendentes.json',missing)
        raise Pause(f'{len(missing)} perguntas ficaram sem decisão tecnicamente válida. Retoma; não são aceites automaticamente.')


def load_candidates(folder):
    data={}
    for s in SPLITS:
        data[s]={'extraction':rows(folder/(s+'_extraction_pool.jsonl')),'A':rows(folder/(s+'_answer_A.jsonl')),
                 'B':rows(folder/(s+'_answer_B_pool.jsonl')),'C':rows(folder/(s+'_answer_C_pool.jsonl'))}
    return data


def review_old_keys(old):
    review=set(); kept_c=set();rng=random.Random(437)
    for s,rr in old.items():
        cs=defaultdict(list)
        for r in rr:
            if r['label']=='C':cs[r['subtype']].append(r)
            elif r['label'] in ('B','K') or (r['label']=='J' and r['subtype']==6) or (r['label']=='A' and r['subtype']==4):review.add(key(r['question']))
        # C: audit a stratified 30% pool; no need to re-audit the redundant 70%.
        for group in cs.values():
            chosen=rng.sample(group,max(1,round(len(group)*.30)))
            kept_c.update(key(r['question']) for r in chosen);review.update(key(r['question']) for r in chosen)
        # Independent sample of other unchanged classes, including difficult boundaries.
        for c in 'ADEFGHIJ':
            other=[r for r in rr if r['label']==c and key(r['question']) not in review]
            count=min(len(other),25 if s=='train' else 5 if s=='validation' else 10)
            review.update(key(r['question']) for r in rng.sample(other,count))
    return review,kept_c


def approved(q,c,votes,expected=None):
    d=votes.get(key(q))
    if not d or not d['certain'] or not d['natural'] or d['label']!=c:return False
    if expected is not None:
        a=param_signature(c,expected);b=param_signature(c,d['parameters'])
        if a is None or a!=b:return False
    return True


def select_tasks(candidates,votes,blacklist):
    data={};missing=[]
    for s in SPLITS:
        selected=[];bb={r['group']:r for r in candidates[s]['B']};cc={r['group']:r for r in candidates[s]['C']}
        for c,types in [('B',B_TYPES),('C',C_TYPES)]:
            answers=bb if c=='B' else cc
            for st,n in split_count(TARGET[s],types).items():
                pool=[r for r in candidates[s]['extraction'] if r['task']=='extract_'+c and r['subtype']==st and not(s=='train' and key(r['question']) in blacklist) and approved(r['question'],c,votes,r['completion']) and r['group'] in answers]
                picked=pool[:n]
                if len(picked)<n:missing.append({'split':s,'task':'extract_'+c,'subtype':st,'missing':n-len(picked)})
                selected.extend(picked);selected.extend(answers[r['group']] for r in picked)
        for st,n in split_count(TARGET[s],A_TYPES).items():
            pool=[r for r in candidates[s]['A'] if r['subtype']==st and not(s=='train' and key(r['question']) in blacklist) and approved(r['question'],'A',votes)]
            # Same question with different verified tool data is legitimate within one split.
            seen=set();picked=[]
            for r in pool:
                if key(r['prompt']) in seen:continue
                seen.add(key(r['prompt']));picked.append(r)
                if len(picked)==n:break
            if len(picked)<n:missing.append({'split':s,'task':'answer_A','subtype':st,'missing':n-len(picked)})
            selected.extend(picked)
        data[s]=selected
    return data,missing


def new_extractions(missing,candidates,old,seed):
    """Deterministic top-up with ground truth; still needs the blind audit."""
    rng=random.Random(seed);seen={key(r['question']) for ss in old.values() for r in ss}
    seen.update(key(r['question']) for s in SPLITS for r in candidates[s]['extraction']+candidates[s]['A'])
    added=[]
    for m in missing:
        s,task,st=m['split'],m['task'],m['subtype']
        if task=='answer_A':continue
        c=task[-1];done=0;limit=max(8,int(m['missing']*1.6)+3)
        for _ in range(limit*150):
            x=(b_question if c=='B' else c_question)(rng,s,st)
            if not x:continue
            q,param,meta=x
            if c=='B' and st not in ('pessoas_algarismos','pessoas_extenso'):q,param,meta=target_b_question(rng,s,q,param,meta)
            k=key(q)
            if k in seen:continue
            seen.add(k);done+=1
            heading='Extrair parâmetros de ajuste' if c=='B' else 'Extrair quantidade disponível'
            group=f'{s}_v2_extra_{c}_{st}_{digest(q)[:16]}'
            r={'task':task,'question':q,'prompt':f'Tarefa: {heading}.\nPergunta: {q}\nParâmetros:','completion':param,'group':group,'subtype':st,'meta':meta,'split':s,'source':'synthetic_v2_topup'}
            try:ar=(answer_B if c=='B' else answer_C)(r,rng)
            except (AssertionError,ValueError):continue
            candidates[s]['extraction'].append(r);candidates[s][c].append(ar);added.append(q)
            if done>=limit:break
    return added


def task_topup(missing,candidates,old,seed):
    added=new_extractions(missing,candidates,old,seed)
    for s in SPLITS:
        need=[m for m in missing if m['split']==s and m['task']=='answer_A']
        if not need:continue
        # A templates may be repeated with a different recipe; reserve every other split.
        other={key(r['question']) for ss in SPLITS if ss!=s for r in old[ss]+candidates[ss]['extraction']+candidates[ss]['A']}
        other.update(key(r['question']) for r in old[s] if r['label']!='A')
        other.update(key(r['question']) for r in candidates[s]['extraction'])
        extra=a_rows(s,seed+31+SPLITS.index(s),other,count=max(40,sum(m['missing'] for m in need)*8))
        have={key(r['prompt']) for r in candidates[s]['A']}
        for r in extra:
            if key(r['prompt']) in have:continue
            have.add(key(r['prompt']));r['group']=f'{s}_v2_extra_A_{digest(r["prompt"])[:16]}'
            candidates[s]['A'].append(r);added.append(r['question'])
    return added


def quotas(sub,s,c):
    if c=='B':return {i:n for i,n in enumerate(split_count(CLASS_TARGET[s],B_TYPES).values())}
    if c=='C':return {i:n for i,n in enumerate(split_count(CLASS_TARGET[s],C_TYPES).values())}
    return split_count(CLASS_TARGET[s],dict.fromkeys(range(len(sub[c])),1))


def classification_pool(old,candidates,selected,votes,review,kept_c,sub,blacklist,extra):
    pool={s:[] for s in SPLITS}
    for s in SPLITS:
        for r in old[s]+[r for r in extra if r['split']==s]:
            k=key(r['question']);is_extra=r.get('source')=='stage4_generated'
            if s=='train' and k in blacklist:continue
            if r['label']=='C' and not is_extra and k not in kept_c:continue
            if k in review or is_extra or k in votes:
                d=votes.get(k)
                if not d or not d['certain'] or not d['natural'] or d['subtype']<0:continue
                c=d['label'];i=d['subtype'];style=d['style']
                if c in 'BC':
                    sig=param_signature(c,d['parameters'])
                    if sig is None:continue
                    if c=='B':i=d['subtype'] if sig[0]=='people' and d['subtype'] in (0,1) else b_subtype(sig,r['question'])
            else:
                c=r['label'];i=r['subtype'];style=r['style']
            if i is None or not 0<=i<len(sub[c]):continue
            pool[s].append({'question':r['question'],'label':c,'subtype':i,'style':style,'group':r['group'],'split':s,
                            'source':'stage4_generated' if is_extra else 'stage3_revised','original_label':r['label'],'audited_v2':k in votes})
        for r in selected[s]:
            if not r['task'].startswith('extract_') and r['task']!='answer_A':continue
            c=r['task'][-1];i=list(A_TYPES if c=='A' else B_TYPES if c=='B' else C_TYPES).index(r['subtype'])
            d=votes.get(key(r['question']))
            if not d or not d['certain'] or not d['natural']:continue
            pool[s].append({'question':r['question'],'label':c,'subtype':i,'style':d['style'],'group':r['group'],'split':s,'source':'synthetic_v2','audited_v2':True})
    return pool


def pick_classification(pool,sub):
    result={};missing=[]
    for s in SPLITS:
        out=[];seen=set()
        for c in CLASSES:
            for i,n in quotas(sub,s,c).items():
                items=[r for r in pool[s] if r['label']==c and r['subtype']==i]
                # Preserve natural Stage3 samples; for C, retain at most 20%
                # of the old explicit-requirement-heavy questions per subtype.
                old=[r for r in items if r['source']=='stage3_revised'];new=[r for r in items if r['source']!='stage3_revised']
                # Natural non-direct styles help diversify retained candidates.
                def varied(rr):
                    non=[r for r in rr if r['style']!='direta' or len(r['question'].split())<=5]
                    direct=[r for r in rr if r not in non]
                    return non[:max(1,n//3)]+direct+non[max(1,n//3):]
                old=varied(old);new=varied(new)
                if c=='C':ordered=old[:n//5]+new
                elif c=='B' and i>=4:ordered=new+old
                else:ordered=old+new
                picked=[]
                for r in ordered:
                    k=key(r['question'])
                    if k in seen:continue
                    seen.add(k);picked.append(r)
                    if len(picked)==n:break
                out.extend(picked)
                if len(picked)<n:missing.append({'split':s,'label':c,'subtype':i,'missing':n-len(picked)})
        result[s]=out
    return result,missing


def generation_jobs(missing,workers):
    jobs=[]
    for s in SPLITS:
        req=[];total=0
        for m in missing:
            if m['split']!=s:continue
            left=max(4,int(m['missing']*1.6)+2)
            while left>0:
                take=min(80-total,left)
                req.append({'label':m['label'],'subtype':m['subtype'],'n':take})
                total+=take;left-=take
                if total==80:
                    jobs.append({'split':s,'requests':req});req=[];total=0
                    if len(jobs)>=workers:return jobs
        if req:jobs.append({'split':s,'requests':req})
        if len(jobs)>=workers:return jobs[:workers]
    return jobs[:workers]


def gen_class_batch(client,plan,sub,avoid,round_id):
    req=plan['requests'];n=sum(x['n'] for x in req)
    payload={'split':plan['split'],'requests':req,'round':round_id,'avoid':avoid}
    requested=[{**x,'description':sub[x['label']][x['subtype']]} for x in req]
    prompt=(f'Gera {n} perguntas naturais e diversas PT-PT para uma receita selecionada, sem histórico. '+RULES+
            '\nDistribuição pedida por classe/subtipo: '+compact(requested)+
            '\nVariar a estrutura, não só ingredientes e números. Incluir perguntas curtas, coloquiais, indiretas inequívocas, diretas e poucos lapsos ortográficos naturais. '
            'Para C não indicar a quantidade prevista na receita na grande maioria das perguntas. Para B indicar ajuste claro. '
            'Não repetir nem parafrasear de perto: '+compact(avoid)+'\nDevolve questions, lista de objetos label, subtype e question. Não respondas às perguntas.')
    props={'label':{'type':'string','enum':list(CLASSES)},'subtype':{'type':'integer'},'question':{'type':'string'}}
    schema={'type':'object','properties':{'questions':{'type':'array','items':{'type':'object','properties':props,'required':list(props),'additionalProperties':False}}},'required':['questions'],'additionalProperties':False}
    raw=client.call('gen',payload,prompt,schema).get('questions',[])
    if not isinstance(raw,list):return []
    out=[];allowed={x['label'] for x in req}
    for r in raw:
        if not isinstance(r,dict):continue
        c,i,q=r.get('label'),r.get('subtype'),r.get('question')
        if not isinstance(c,str) or c not in allowed or type(i) is not int or not 0<=i<len(sub[c]):continue
        if not isinstance(q,str) or not q.strip() or '\n' in q or len(q)>400:continue
        q=q.strip()
        out.append({'question':q,'label':c,'subtype':i,'split':plan['split'],'source':'stage4_generated','group':f'{plan["split"]}_v2_gen_{c}_{i}_{digest(q)[:16]}'})
    return out

def validate_final(data):
    group_split={}; question_split={}; prompts=set();counts={}; question_labels={}
    for s,rr in data.items():
        cc=Counter(r['task'] for r in rr)
        expected={'classify':CLASS_TARGET[s]*len(CLASSES),**{t:TARGET[s] for t in TASKS if t!='classify'}}
        if cc!=expected:raise ValueError(f'Quotas multitarefa divergentes {s}: {cc} != {expected}')
        classes=Counter(r['completion'] for r in rr if r['task']=='classify')
        if classes!=dict.fromkeys(CLASSES,CLASS_TARGET[s]):raise ValueError('Quotas classificação divergentes')
        for r in rr:
            k=key(r['question']);p=key(r['prompt']);g=r['group']
            c=r['completion'] if r['task']=='classify' else r['task'][-1]
            if question_labels.setdefault(k,c)!=c:raise ValueError(f'Intenções incompatíveis para a mesma pergunta: {r["question"]}')
            if question_split.setdefault(k,s)!=s or group_split.setdefault(g,s)!=s or p in prompts:
                raise ValueError(f'Fuga ou duplicado: {s} {r["question"]}')
            prompts.add(p)
        counts[s]=dict(cc)
    return counts


def assemble(selected,classes,sub,out,report):
    data={}
    for s in SPLITS:
        cls=[{**r,'task':'classify','prompt':classification_prompt(r['question']),'completion':r['label']} for r in classes[s]]
        rr=cls+selected[s];random.Random(42).shuffle(rr);data[s]=rr
    counts=validate_final(data);out.mkdir(parents=True,exist_ok=True)
    manifest={'version':'multitarefa_v2','classification_taxonomy':sub,'splits':{},
              'note':'Revisão cega por Codex das perguntas afetadas e candidatos sintéticos; restantes conservam auditoria Stage3. Não é revisão humana. Respostas sintéticas com cálculos exatos. Sem garantia de independência semântica.'}
    for s,rr in data.items():
        f=out/(s+'.jsonl');atomic_rows(f,rr)
        manifest['splits'][s]={'sha256':hashlib.sha256(f.read_bytes()).hexdigest(),'tasks':counts[s],'n':len(rr)}
    atomic_json(out/'manifest.json',manifest)
    # Use the actual training loader to verify the produced dataset and manifest.
    read_data(out)
    report['final_counts']=counts;report['status']='READY_FOR_KAGGLE_CHECK'
    return data


def similarity_check(data,report,work):
    """Repeat exact TF-IDF audit if sklearn is installed; do not ignore if absent."""
    try:
        import numpy as np
        from sklearn.feature_extraction.text import TfidfVectorizer
    except ImportError:
        report['similarity_check']={'status':'not_run','reason':'scikit-learn/numpy não disponíveis; verificar antes de treino'}
        return
    train=list(dict.fromkeys(r['question'] for r in data['train']));hold=list(dict.fromkeys(r['question'] for s in ('validation','test') for r in data[s]))
    vec=TfidfVectorizer(analyzer='char',ngram_range=(3,5),lowercase=True,sublinear_tf=True,dtype=np.float32)
    X=vec.fit_transform(train+hold);T=X[:len(train)];H=X[len(train):];pairs=[]
    for i in range(0,len(train),256):
        sim=(T[i:i+256]@H.T).toarray();j=sim.argmax(axis=1);v=sim.max(axis=1)
        for k,(idx,value) in enumerate(zip(j,v)):
            if value>=.85:pairs.append({'train_question':train[i+k],'holdout_question':hold[idx],'similarity':float(value)})
    pairs.sort(key=lambda r:-r['similarity']);atomic_json(work/'semelhancas_finais.json',pairs)
    report['similarity_check']={'status':'completed','threshold':.85,'matches':len(pairs),'at_least_90':sum(x['similarity']>=.90 for x in pairs),'at_least_95':sum(x['similarity']>=.95 for x in pairs),'note':'Semelhança textual não equivale a fuga semântica; rever pares.'}
    if pairs:report['status']='REVIEW_SIMILARITY_BEFORE_TRAINING'


def package(out,report,work):
    """Create a portable Kaggle ZIP only when assembled. The report flags review needs."""
    dest=ROOT/'c0_multitarefa_v2_kaggle.zip';tmp=dest.with_suffix('.tmp')
    with zipfile.ZipFile(tmp,'w',compression=zipfile.ZIP_DEFLATED) as z:
        for name in ('classificador_c0.py','tools_c1.py','tools_c1_legacy.py','treinar_multitarefa_c0.py'):
            z.write(ROOT/'code'/name,name)
        for f in out.glob('*.json*'):z.write(f,'dataset_multitarefa_v2/'+f.name)
        z.write(work/'relatorio_revisao.json','relatorio_revisao.json')
        if (work/'semelhancas_finais.json').exists():z.write(work/'semelhancas_finais.json','semelhancas_finais.json')
    tmp.replace(dest);print('ZIP:',dest,flush=True)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--model',default='gpt-6-luna');p.add_argument('--reasoning',default='low',choices=['low','medium','high'])
    p.add_argument('--workers',type=int,default=8);p.add_argument('--batch-size',type=int,default=80)
    p.add_argument('--timeout',type=int,default=1200);p.add_argument('--attempts',type=int,default=3)
    p.add_argument('--max-new-calls',type=int,default=0);p.add_argument('--codex',default='codex')
    p.add_argument('--plan',action='store_true',help='Relatório local sem chamadas Codex')
    p.add_argument('--work',type=Path,default=ROOT/'revisao_v2');a=p.parse_args()
    if not 1<=a.workers<=16 or not 10<=a.batch_size<=100 or a.timeout<60 or not 1<=a.attempts<=5 or a.max_new_calls<0:p.error('Limites inválidos')
    source=ROOT/'originais'/'dataset_stage3_original.zip';old=load_stage3(source);sub=taxonomy(source)
    work=a.work.resolve();work.mkdir(parents=True,exist_ok=True)
    lockfile=(work/'coordinator.lock').open('a')
    try:fcntl.flock(lockfile,fcntl.LOCK_EX|fcntl.LOCK_NB)
    except BlockingIOError:p.error('Já existe um coordenador ativo nesta pasta.')
    cpath=ROOT/'candidatos';candidates=load_candidates(cpath)
    saved=work/'candidates_topup.json'
    if saved.exists():candidates=read(saved)
    blacklist={key(r['question']) for r in read(ROOT/'relatorios'/'semelhancas_candidatos.json')['matches'] if r['score']>=.85}
    review,kept_c=review_old_keys(old)
    old_questions=[r['question'] for rr in old.values() for r in rr if key(r['question']) in review and not(r['split']=='train' and key(r['question']) in blacklist)]
    new_questions=[r['question'] for s in SPLITS for r in candidates[s]['extraction']+candidates[s]['A'] if not(s=='train' and key(r['question']) in blacklist)]
    questions=list({key(q):q for q in old_questions+new_questions}.values())
    report={'status':'PLANNED','source_sha256':hashlib.sha256(source.read_bytes()).hexdigest(),'old_questions_to_review':len(set(map(key,old_questions))),
            'new_unique_questions_to_review':len(set(map(key,new_questions))),'unique_audit_queue':len(questions),'initial_training_quarantine':len(blacklist),'targets':TARGET,'classification_targets':CLASS_TARGET}
    print(json.dumps(report,ensure_ascii=False,indent=2),flush=True)
    if a.plan:
        atomic_json(work/'plano.json',report);return 0
    config={'version':VERSION,'model':a.model,'reasoning':a.reasoning,'rules_sha256':digest([RULES,sub]),'source_sha256':report['source_sha256']}
    if (work/'config.json').exists() and read(work/'config.json')!=config:p.error('Configuração alterada; usar --work diferente para não misturar auditorias.')
    atomic_json(work/'config.json',config)
    votes=read(work/'votes.json') if (work/'votes.json').exists() else {}
    extra=rows(work/'class_extra.jsonl') if (work/'class_extra.jsonl').exists() else []
    client=Codex(a,work/'calls')
    try:
        review_questions(client,questions+[r['question'] for r in extra],sub,votes,work,a.workers,a.batch_size)
        for round_id in range(4):
            selected,missing=select_tasks(candidates,votes,blacklist)
            report['task_shortages']=missing;report['task_selected']={s:dict(Counter(r['task'] for r in selected[s])) for s in SPLITS}
            print('Tarefas selecionadas:',report['task_selected'],'défices:',missing,flush=True)
            if not missing:break
            if round_id==3:raise Pause('Restam défices nas tarefas. Rever relatório; não será criado dataset incompleto.')
            added=task_topup(missing,candidates,old,7000+round_id+len(votes))
            if not added:raise Pause('Sem novas perguntas distintas para completar as tarefas.')
            atomic_json(saved,candidates)
            review_questions(client,added,sub,votes,work,a.workers,a.batch_size)
        for round_id in range(15):
            pool=classification_pool(old,candidates,selected,votes,review,kept_c,sub,blacklist,extra)
            classes,missing=pick_classification(pool,sub)
            report['class_shortages']=missing;report['classification_counts']={s:dict(Counter(r['label'] for r in classes[s])) for s in SPLITS}
            print('Classificador:',{s:len(r) for s,r in classes.items()},'subtipos em falta:',len(missing),flush=True)
            if not missing:break
            if round_id==14:raise Pause('Restam défices de classificação. Retomar para completar.')
            # Preserve split boundaries, never present held-out questions to a training generation request.
            wave=generation_jobs(missing,a.workers);seen={key(r['question']) for rr in old.values() for r in rr}
            seen.update(key(r['question']) for s in SPLITS for r in candidates[s]['extraction']+candidates[s]['A'])
            seen.update(key(r['question']) for r in extra)
            jobs=[];rng=random.Random(2000+len(extra));epoch=len(extra)
            for j,m in enumerate(wave):
                labels={x['label'] for x in m['requests']}
                prior=[r['question'] for r in pool[m['split']] if r['label'] in labels]
                avoid=rng.sample(prior,min(25,len(prior)))
                jobs.append((m,avoid,f'{epoch}_{round_id}_{j}'))
            added=[];errors=[]
            with ThreadPoolExecutor(max_workers=a.workers) as executor:
                fs=[executor.submit(gen_class_batch,client,m,sub,avoid,ri) for m,avoid,ri in jobs]
                for f in fs:
                    try:
                        for r in f.result():
                            k=key(r['question'])
                            if k in seen:continue
                            seen.add(k);extra.append(r);added.append(r['question'])
                    except Pause as e:errors.append(str(e))
                    atomic_rows(work/'class_extra.jsonl',extra)
            if errors:raise Pause(errors[0])
            if not added:raise Pause('Geração não produziu perguntas novas. Retoma para novos lotes.')
            review_questions(client,added,sub,votes,work,a.workers,a.batch_size)
        # Record how much of Stage3 was retained and relabelled; preserve provenance.
        report['classification_sources']={s:dict(Counter(r['source'] for r in rr)) for s,rr in classes.items()}
        report['classification_styles']={s:dict(Counter(r['style'] for r in rr)) for s,rr in classes.items()}
        report['relabelled']={s:sum(r.get('original_label',r['label'])!=r['label'] for r in rr) for s,rr in classes.items()}
        report['audit_decisions']=len(votes);report['new_calls_this_run']=client.calls
        out=ROOT/'dataset_multitarefa_v2';data=assemble(selected,classes,sub,out,report)
        similarity_check(data,report,work)
        if report['similarity_check']['status']!='completed':report['status']='REVIEW_SIMILARITY_BEFORE_TRAINING'
        atomic_json(work/'relatorio_revisao.json',report);package(out,report,work)
        print('PRONTO:',report['status'],flush=True)
        return 0
    except (Pause,KeyboardInterrupt,ValueError,AssertionError) as e:
        client.stopped.set();report['status']='PAUSED';report['reason']=str(e) or 'Interrupção pelo utilizador'
        report['audit_decisions']=len(votes);report['new_calls_this_run']=client.calls
        atomic_json(work/'votes.json',votes);atomic_json(work/'relatorio_revisao.json',report)
        print('PAUSA:',report['reason'],'| relatório:',work/'relatorio_revisao.json',flush=True);return 1

if __name__=='__main__':raise SystemExit(main())
