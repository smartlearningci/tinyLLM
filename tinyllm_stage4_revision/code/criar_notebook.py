"""Gera o notebook Kaggle portátil, sem dependências além da biblioteca padrão."""
import json
from pathlib import Path
cells=[]
def cell(t,s):
    obj={'cell_type':t,'id':f'v2-cell-{len(cells):02d}','metadata':{},'source':s.strip().splitlines(keepends=True)}
    if t=='code':obj.update(execution_count=None,outputs=[])
    cells.append(obj)
cell('markdown','''# Tiny LLM PT-PT — treino multitarefa V2
**F_h512_L12 | 51 294 720 parâmetros | vocabulário 8000 | contexto 512**

Treino a partir do checkpoint **original de 400 milhões de tokens**, não do modelo anterior já afinado. Associa ao notebook o output de pré-treino e um dataset privado com `c0_multitarefa_v2_kaggle.zip`, produzido pela revisão local. Ativa GPU. Não executes se a revisão ainda estiver pendente. A base de receitas reais não é usada para treino.

Metas: 5500 exemplos de classificação + 1000 por cada uma das cinco tarefas adicionais (10500 treino), 1050 validação, 2100 teste. A validação escolhe o checkpoint; o teste não escolhe hiperparâmetros.''')
cell('code','''from pathlib import Path
import sys, subprocess, json, zipfile, time, gc, re
from collections import Counter
from fractions import Fraction
import torch, pandas as pd, transformers
from IPython.display import display, FileLink
ROOT=Path('/kaggle/input'); WORK=Path('/kaggle/working')
assert torch.cuda.is_available(), 'Ativa GPU'
print('GPU:',torch.cuda.get_device_name(0),'Torch:',torch.__version__,'Transformers:',transformers.__version__)
MODEL_PATH='' # preencher apenas se existirem múltiplos checkpoints originais
REVIEWED_SIMILARITY=False # só True depois da revisão explícita dos pares finais
models=[p for p in ROOT.rglob('tokens_400000000') if p.is_dir() and (p/'config.json').is_file()]
if MODEL_PATH: MODEL=Path(MODEL_PATH)
else:
    assert len(models)==1, f'Esperava um único checkpoint original: {models}'
    MODEL=models[0]
zips=list(ROOT.rglob('c0_multitarefa_v2_kaggle.zip'))
assert len(zips)==1, 'Anexa apenas o ZIP V2 produzido pelo revisor local'
DEST=WORK/'multitarefa_v2_input'; DEST.mkdir(exist_ok=True)
with zipfile.ZipFile(zips[0]) as z:
    for member in z.infolist():
        assert (DEST/member.filename).resolve().is_relative_to(DEST.resolve())
    z.extractall(DEST)
review=json.loads((DEST/'relatorio_revisao.json').read_text(encoding='utf-8'))
assert review['status']=='READY_FOR_KAGGLE_CHECK' or (review['status']=='REVIEW_SIMILARITY_BEFORE_TRAINING' and REVIEWED_SIMILARITY), 'Termina a auditoria/revisão da semelhança antes de treinar'
DATA=DEST/'dataset_multitarefa_v2'; SCRIPT=DEST/'treinar_multitarefa_c0.py'
sys.path.insert(0,str(DEST))
print('Modelo:',MODEL,'Dados:',DATA)
print(json.dumps(review,ensure_ascii=False,indent=2))''')
cell('markdown','''## 1. Validar o tokenizer, as quotas e o contexto
Não truncamos perguntas nem respostas para forçar a execução. Se o limite de contexto não for cumprido, rever os exemplos. A revisão semântica foi feita localmente; este notebook verifica novamente a integridade e tokenização.''')
cell('code','''from treinar_multitarefa_c0 import read_data,encode_row,clean
from classificador_c0 import CLASSES,label_ids,prompt
from transformers import AutoTokenizer,AutoModelForCausalLM
data=read_data(DATA)
tok=AutoTokenizer.from_pretrained(str(MODEL)); ids=label_ids(tok)
assert len(tok)==8000 and tok.eos_token_id is not None
assert {s:len(rows) for s,rows in data.items()}=={'train':10500,'validation':1050,'test':2100}
encoded=[encode_row(tok,r,ids) for rows in data.values() for r in rows]
MAX_NEW=max(96,max(len(r['target_ids']) for r in encoded if r['task']!='classify')+8)
print('Maior resposta (tokens):',max(len(r['target_ids']) for r in encoded),'limite geração:',MAX_NEW)
assert all(len(r['prefix_ids'])+MAX_NEW<=512 for r in encoded if r['task']!='classify'), 'Contexto excedido; não truncar automaticamente'
print('Tokens de classe:',dict(zip(CLASSES,ids)))
print('Contexto máximo treino:',max(len(r['prefix_ids'])+len(r['target_ids']) for r in encoded))''')
cell('markdown','''## 2. Treinar o modelo original
Ponto de partida proposto: AdamW, taxa 5e-5, batch 16, até oito épocas, paragem antecipada após duas épocas consecutivas sem melhoria na validação. É uma escolha experimental conservadora face ao melhor checkpoint anterior na época 2, não uma garantia de melhor resultado. Alterar hiperparâmetros apenas a partir de validação, nunca do teste.''')
cell('code','''OUT=WORK/'c0_multitarefa_v2'
assert not OUT.exists(), 'Usa um diretório de saída novo para não sobrescrever um treino'
cmd=[sys.executable,str(SCRIPT),'--model',str(MODEL),'--data',str(DATA),'--output',str(OUT),
     '--epochs','8','--patience','2','--batch','16','--eval-batch','16','--lr','5e-5','--max-new-tokens',str(MAX_NEW)]
print(' '.join(cmd))
subprocess.run(cmd,check=True)''')
cell('markdown','''## 3. Resultados e métricas complementares
Exact match continua a ser a métrica de seleção. A equivalência dos parâmetros B/C é medida em frações exatas e unidades de base. A igualdade do multiconjunto numérico de uma resposta é apenas um diagnóstico: não garante que os valores foram associados aos ingredientes corretos.''')
cell('code','''from tools_c1 import parse_disponivel,normalizar,numero,NUM,executar,escala,falta,resposta_comparacao
report=json.loads((OUT/'report.json').read_text()); history=json.loads((OUT/'history.json').read_text())
display(pd.DataFrame([{'task':k,**v} for k,v in report['test']['tasks'].items()]))
print('Macro F1:',report['test']['classification_macro_f1'])
h=pd.DataFrame([{'epoch':x['epoch'],'loss':x['train_loss'],'validation':x['validation']['selection_score']} for x in history]);display(h)
h.plot(x='epoch',y='validation',marker='o',title='Seleção por validação');

def signature(c,text):
    text=' '.join(text.split())
    if c=='C' or (c=='B' and text.startswith('Ajustar a: ')):
        d=parse_disponivel(text.removeprefix('Ajustar a: ') if c=='B' else text)
        return ('ingredient',d['type'],d['key'],d['value']) if d else None
    if text=='Dobro da receita':return ('factor',Fraction(2))
    if text=='Metade da receita':return ('factor',Fraction(1,2))
    m=re.fullmatch(r'(\\d+) pessoa(?:s)?',text)
    if m:return ('people',int(m[1]))
    m=re.fullmatch(r'Fator: ('+NUM+r')',normalizar(text))
    if m:
        try:return ('factor',numero(m[1]))
        except (ValueError,ZeroDivisionError):pass
    return None

def numbers(text):
    out=[]
    for t in re.findall(NUM,normalizar(text or '')):
        try:out.append(str(numero(t)))
        except (ValueError,ZeroDivisionError):out.append('INVALID:'+t)
    return Counter(out)

preds=[json.loads(line) for line in (OUT/'predictions_after.jsonl').read_text(encoding='utf-8').splitlines()]
extra=[]
for row in preds:
    r=dict(row);task=r['task']
    if task.startswith('extract_'):
        a=signature(task[-1],r['expected']);b=signature(task[-1],r['predicted'])
        r['semantic_parameters_ok']=bool(r.get('eos') and a is not None and a==b)
    elif task.startswith('answer_'):
        r['numeric_multiset_equal']=bool(r.get('eos') and numbers(r['expected'])==numbers(r['predicted']))
    extra.append(r)
df=pd.DataFrame(extra)
for task in ('extract_B','extract_C'):
    t=df[df.task==task]; print(task,'parâmetros semanticamente corretos:',int(t.semantic_parameters_ok.sum()),'/',len(t))
for task in ('answer_A','answer_B','answer_C'):
    t=df[df.task==task]; print(task,'igualdade multiconjunto numérico:',int(t.numeric_multiset_equal.sum()),'/',len(t))
df.to_csv(OUT/'avaliacao_detalhada_v2.csv',index=False)
with pd.option_context('display.max_colwidth',140):display(df[df.correct==False][['task','question','expected','predicted']].head(35))''')
cell('markdown','''## 4. Integração: testar as novas funcionalidades
Casos diagnósticos sintéticos, incluindo exemplos já discutidos. O notebook assinala coincidências exatas com o treino; estes casos não substituem o teste reservado. A referência conhecida bloqueia a cadeia se a classificação ou extração falhar apenas para medir o erro de cada etapa; não é injetada como resposta do LLM. A execução real deve validar parâmetros e respostas, usando fallback determinístico quando necessário. Não pressupomos histórico de conversa: um simples «sim» não permite inferir um ajuste.''')
cell('code','''model=AutoModelForCausalLM.from_pretrained(str(OUT/'best')).to('cuda').eval()
tok=AutoTokenizer.from_pretrained(str(OUT/'best'));ids=label_ids(tok)
eos=tok.eos_token_id;pad=tok.pad_token_id if tok.pad_token_id is not None else eos
@torch.inference_mode()
def classify(q):
    x=torch.tensor([tok.encode(prompt(q),add_special_tokens=False)],device='cuda')
    z=model(input_ids=x).logits[0,-1].float();ps=z[ids].softmax(0).cpu().tolist()
    i=max(range(len(ps)),key=lambda j:ps[j]);return list(CLASSES)[i],ps[i]
@torch.inference_mode()
def generate_text(text,cap=MAX_NEW):
    x=tok.encode(text,add_special_tokens=False)
    if len(x)+cap>512:return None,False
    t=torch.tensor([x],device='cuda')
    y=model.generate(input_ids=t,attention_mask=torch.ones_like(t),max_new_tokens=cap,do_sample=False,pad_token_id=pad,eos_token_id=eos,use_cache=True)
    seq=y[0,t.shape[1]:].tolist();ended=eos in seq
    if ended:seq=seq[:seq.index(eos)]
    return tok.decode(seq,skip_special_tokens=True).strip(),ended

def extract(c,q):
    h='Extrair parâmetros de ajuste' if c=='B' else 'Extrair quantidade disponível'
    return generate_text('Tarefa: '+h+'.\\nPergunta: '+q+'\\nParâmetros:')
def formulate(q,result):
    return generate_text('Tarefa: Responder em português de Portugal. Usa apenas os dados da ferramenta. Não inventes quantidades.\\nPergunta: '+q+'\\nDados da ferramenta:\\n'+result+'\\nResposta:')
R={'title':'Receita sintética','servings':4,'ingredients':['4 limões','200 g de açúcar','300 g de farinha','100 g de manteiga','400 ml de leite','sal quanto baste']}
CASES=[('Tenho três limões. Chegam?','C','Tenho 3 limões.'),('Ajusta a receita para três limões.','B','Ajustar a: Tenho 3 limões.'),
       ('Quero fazer três quartos da receita.','B','Fator: 3/4'),('Faz só um terço da dose.','B','Fator: 1/3'),
       ('Tenho 150 g de açúcar; quanto falta?','C','Tenho 150 g de açúcar.'),('Tenho meio litro de leite; chega?','C','Tenho 0,5 l de leite.'),
       ('Faz para sete pessoas.','B','7 pessoas'),('Que quantidade de farinha leva?','A',None),
       ('Que quantidades de açúcar e leite uso?','A',None),('Não tenho limões.','K',None),('O que posso usar em vez do leite?','D',None),
       ('Quero fazer 20 bolachas.','J',None),('Tenho 3 limões e 50 g de açúcar; adapta a receita.','J',None),('Como configuro uma rede Wi-Fi?','I',None)]
from classificador_c0 import key as class_key
train_questions={class_key(x['question']) for x in data['train']}
results=[]
for q,expected,params in CASES:
    c,prob=classify(q);r={'question':q,'expected_class':expected,'predicted_class':c,'relative_probability':prob,'expected_params':params,'exact_question_in_train':class_key(q) in train_questions}
    if c!=expected:r['status']='classification_error'
    elif c not in 'ABC':r['status']='class_ok_no_tool'
    else:
        got=None;stop=True
        if c in 'BC':got,stop=extract(c,q);r.update(predicted_params=got,extraction_eos=stop)
        if c in 'BC' and (not stop or got is None or signature(c,got)!=signature(c,params)):r['status']='extraction_error'
        else:
            output=executar(CLASSES[c],R,q,lambda a,b:got);r['tool_result']=output
            expected_tool=executar(CLASSES[c],R,q,lambda a,b:params)
            if output!=expected_tool:r['status']='tool_error'
            else:
                reply,end=formulate(q,output);r.update(predicted_response=reply,response_eos=end,status='tool_ok_review_response' if end else 'response_no_eos')
                if c=='C':r['deterministic_fallback']=resposta_comparacao(R,got)
                if c=='B':r['deterministic_fallback']='Quantidades ajustadas:\\n'+output
    results.append(r)
display(pd.DataFrame(results));(OUT/'integracao_v2.json').write_text(json.dumps(results,ensure_ascii=False,indent=2),encoding='utf-8')''')
cell('markdown','''## 5. Exportar resultados
Guarda uma versão Kaggle para preservar os pesos de `best`. O ZIP de resultados não inclui os pesos; inclui métricas e todas as previsões. A comparação com o modelo antigo exige o mesmo conjunto de avaliação e os mesmos contratos: os resultados Stage 2 já observados não são diretamente comparáveis ao novo teste.''')
cell('code','''bundle=WORK/'resultados_c0_multitarefa_v2.zip'
with zipfile.ZipFile(bundle,'w',compression=zipfile.ZIP_DEFLATED) as z:
    for name in ['config_run.json','report.json','history.json','predictions_before.jsonl','predictions_after.jsonl','avaliacao_detalhada_v2.csv','integracao_v2.json']:
        z.write(OUT/name,name)
    z.write(DATA/'manifest.json','dataset_manifest.json');z.write(DEST/'relatorio_revisao.json','relatorio_revisao.json')
display(FileLink(str(bundle)))''')
nb={'cells':cells,'metadata':{'kernelspec':{'display_name':'Python 3','language':'python','name':'python3'},'language_info':{'name':'python','version':'3.11'}},'nbformat':4,'nbformat_minor':5}
# Validate the Python source in each cell before writing.
for i,c in enumerate(cells):
    if c['cell_type']=='code':compile(''.join(c['source']),f'cell_{i}','exec')
path=Path(__file__).resolve().parents[1]/'notebooks'/'C0_TinyLLM_Multitarefa_V2_Kaggle.ipynb';path.write_text(json.dumps(nb,ensure_ascii=False,indent=2),encoding='utf-8');print(path)
