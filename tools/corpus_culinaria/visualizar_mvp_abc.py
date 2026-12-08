"""Relatório HTML autónomo, sem servidor, bibliotecas ou ligação à Internet."""
import argparse
import json
from pathlib import Path
from html import escape
from collections import Counter, defaultdict
from statistics import median

def render(root):
    root=Path(root)
    rows=[json.loads(line) for line in (root/"resultados.jsonl").read_text().splitlines() if line.strip()]
    if not rows:raise ValueError("Sem resultados")
    def esc(x):return escape(str(x if x is not None else "—"))
    def status(x):return "OK" if x is True else "Falha" if x is False else "N/A"
    def cell(x):return '<td class="'+("ok" if x is True else "bad" if x is False else "na")+'">'+status(x)+'</td>'
    groups=defaultdict(list)
    for r in rows:groups[r["cls"] if r["kind"]=="supported" else r["kind"]].append(r)
    passed=sum(r["final_ok"] is True for r in rows)
    failed=sum(r["final_ok"] is False for r in rows)
    unique=len({r["q"] for r in rows})
    h=['''<!doctype html><html lang="pt"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>TinyLLM — Avaliação MVP</title><style>
    *{box-sizing:border-box}body{font:15px system-ui,sans-serif;background:#f4f6f8;color:#182b3a;margin:24px auto;padding:0 20px;max-width:1450px}h1{font-size:27px}h2{font-size:20px;margin-top:30px}.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:12px}.card{background:white;border:1px solid #d6dfe6;padding:16px;border-radius:8px}.card strong{display:block;font-size:26px}table{width:100%;border-collapse:collapse;background:white}td,th{padding:9px 10px;text-align:left;border-bottom:1px solid #dde4ea;vertical-align:top}th{background:#e8eef3}.ok{color:#176442}.bad{color:#a92323;font-weight:600}.na{color:#687783}select,input{font:inherit;padding:8px;margin:4px 8px 8px 0;border:1px solid #b7c5d1;border-radius:5px;background:white}details{max-width:620px}summary{cursor:pointer;color:#285d90}pre{white-space:pre-wrap;overflow-wrap:anywhere;font:13px system-ui;max-height:380px;overflow:auto;padding:8px;background:#f4f6f8}small{color:#586a79}.scroll{overflow:auto}tr[hidden]{display:none}
    </style><h1>TinyLLM PT-PT — Avaliação do MVP</h1><p>Diagnóstico local · Resultados exploratórios · Sem publicação de dados</p><div class="cards">''']
    for label,v in [("Perguntas executadas",len(rows)),("Perguntas distintas",unique),("Receitas",len({r["recipe"] for r in rows})),("Respostas corretas",passed),("Falhas",failed),("Não avaliadas",len(rows)-passed-failed),("Tempo mediano",f'{median(r["seconds"] for r in rows):.3f} s')]:
        h.append(f'<div class="card">{esc(label)}<strong>{esc(v)}</strong></div>')
    h.append('</div><h2>Resultados por competência</h2><div class="scroll"><table><thead><tr><th>Grupo</th><th>N</th><th>Classificação</th><th>Extração</th><th>Ferramenta</th><th>Verificação independente</th><th>Geração</th><th>Resposta final</th><th>Tempo mediano</th></tr></thead><tbody>')
    for g,rr in groups.items():
        h.append(f'<tr><td>{esc(g)}</td><td>{len(rr)}</td>')
        for f in ("class_ok","parameter_ok","tool_ok","independent_ok","generation_ok","final_ok"):
            vv=[r[f] for r in rr if r.get(f) is not None]
            h.append(f'<td>{sum(vv)}/{len(vv)} ({sum(vv)/len(vv):.1%})</td>' if vv else '<td>—</td>')
        h.append(f'<td>{median(r["seconds"] for r in rr):.3f} s</td></tr>')
    h.append('</tbody></table></div><p><small>Fidelidade à ferramenta não equivale a auditoria independente. Perguntas repetidas entre receitas não são observações linguísticas independentes.</small></p><h2>Inspecionar perguntas</h2><label>Grupo <select id="group"><option value="">Todos</option>')
    for g in groups:h.append(f'<option>{esc(g)}</option>')
    h.append('''</select></label><label>Resultado <select id="state"><option value="">Todos</option><option>Falha</option><option>OK</option><option>N/A</option></select></label><label>Pesquisar <input id="query" placeholder="Pergunta ou receita"></label><p id="count"></p><div class="scroll"><table id="cases"><thead><tr><th>#</th><th>Receita / pergunta</th><th>Classe esperada / obtida</th><th>Extração</th><th>Final</th><th>Tempo</th><th>Diagnóstico</th></tr></thead><tbody>''')
    for r in rows:
        g=r["cls"] if r["kind"]=="supported" else r["kind"]
        h.append(f'<tr data-group="{esc(g)}" data-state="{status(r["final_ok"])}"><td>{r["id"]}</td><td><small>{esc(r.get("title"))}</small><br>{esc(r["q"])}</td><td>{esc(r["cls"])} / {esc(r.get("observed"))}</td>{cell(r.get("parameter_ok"))}{cell(r["final_ok"])}<td>{r["seconds"]:.3f}s</td><td><details><summary>Ver detalhes</summary>')
        for label,key in [("Parâmetro esperado","p"),("Parâmetro extraído","extraction"),("Resposta esperada","reference"),("Resposta apresentada","final"),("Log completo","log")]:
            h.append(f'<strong>{label}</strong><pre>{esc(r.get(key))}</pre>')
        h.append('</details></td></tr>')
    h.append('''</tbody></table></div><script>
    const rows=[...document.querySelectorAll('#cases tbody tr')];
    const g=document.getElementById('group'),s=document.getElementById('state'),q=document.getElementById('query');
    function filter(){let n=0;for(const r of rows){r.hidden=!!((g.value&&r.dataset.group!==g.value)||(s.value&&r.dataset.state!==s.value)||(q.value&&!r.cells[1].textContent.toLowerCase().includes(q.value.toLowerCase())));if(!r.hidden)n++;}document.getElementById('count').textContent=n+' de '+rows.length+' perguntas';}
    for(const x of [g,s,q])x.addEventListener('input',filter);filter();
    </script></html>''')
    out=root/"relatorio.html"
    out.write_text("".join(h),encoding="utf-8")
    print("[OK] Relatório HTML:",out.resolve(),flush=True)
    return out

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("folder")
    render(p.parse_args().folder)
