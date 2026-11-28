"""Interface local de revisão. Apenas biblioteca padrão."""
import argparse
import csv
import json
import sqlite3
import html
import re
from pathlib import Path
from http.server import HTTPServer, BaseHTTPRequestHandler
from urllib.parse import parse_qs, urlsplit
from datetime import datetime, timezone

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--audit", default="dados/culinaria/auditoria_v3")
    p.add_argument("--port", type=int, default=8765)
    a = p.parse_args()
    folder = Path(a.audit)
    with (folder/"revisao.csv").open(encoding="utf-8-sig") as f:
        rows = [r for r in csv.DictReader(f) if r["issue"] in {"quantity_uncertain","quantity_position_review"}]
    recipes = {}
    entries = {}
    with (folder/"receitas_normalizadas.jsonl").open(encoding="utf-8") as f:
        for line in f:
            r = json.loads(line)
            recipes[r["url"]] = r["original"]
            entries[r["url"]] = r["normalized"].get("ingredient_entries", [])
    flagged_count = len(rows)
    existing = {(r["url"], r["field"]) for r in rows}
    for url, recipe in recipes.items():
        for i, original in enumerate(recipe["ingredients"]):
            field = f"ingredients[{i}]"
            if (url, field) not in existing:
                rows.append(dict(url=url, field=field, original=original, issue="manual_review"))
    lookup = {(r["url"], r["field"]): i for i,r in enumerate(rows)}
    db = sqlite3.connect(folder/"correcoes.sqlite")
    db.execute("""CREATE TABLE IF NOT EXISTS history (
        id INTEGER PRIMARY KEY, url TEXT, field TEXT, issue TEXT,
        original TEXT, corrected TEXT, decision TEXT, note TEXT, timestamp TEXT)""")
    db.commit()
    def key(r):
        return (r["url"],r["field"],r["original"])
    def latest():
        return {tuple(r[:3]):r[3:] for r in db.execute("SELECT url,field,original,corrected,decision,note FROM history ORDER BY id")}
    def export():
        with (folder/"correcoes.csv").open("w",encoding="utf-8-sig",newline="") as f:
            w=csv.writer(f)
            w.writerow(["url","field","issue","original","corrected","decision","note","timestamp"])
            w.writerows(db.execute("SELECT url,field,issue,original,corrected,decision,note,timestamp FROM history ORDER BY id"))
    e = lambda x: html.escape(str(x),quote=True)
    class Handler(BaseHTTPRequestHandler):
        def page(self, body):
            data=('<!doctype html><html lang="pt"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Revisão culinária</title><style>body{font:17px system-ui;max-width:1000px;margin:32px auto;padding:0 18px;background:#f5f6f7;color:#18232d}section{background:white;padding:22px;border-radius:12px;margin:16px 0}input,textarea,select,button{font:inherit;padding:10px;box-sizing:border-box}textarea,input{width:100%}button{background:#17664b;color:white;border:0;border-radius:6px;cursor:pointer}mark{background:#ffe5a0}a{color:#17664b}li{margin:8px 0}label{display:block;margin:12px 0 5px}progress{width:100%}</style>'+body+'</html>').encode()
            self.send_response(200);self.send_header("Content-Type","text/html; charset=utf-8");self.send_header("Content-Length",str(len(data)));self.end_headers();self.wfile.write(data)
        def do_GET(self):
            done=latest()
            q=parse_qs(urlsplit(self.path).query)
            pending=[i for i,r in enumerate(rows[:flagged_count]) if key(r) not in done]
            if "i" in q:
                try: i=int(q["i"][0])
                except ValueError: i=-1
            else: i=pending[0] if pending else -1
            n=flagged_count-len(pending)
            top=f"<h1>Revisão de ingredientes</h1><p>{n} de {flagged_count} revistos · {len(pending)} pendentes</p><progress value='{n}' max='{max(1,flagged_count)}'></progress><p><a href='/'>Próximo pendente</a></p>"
            if not 0<=i<len(rows):
                self.page(top+"<section>Sem caso selecionado. <a href='/?i=0'>Rever desde o início</a></section>");return
            r=rows[i]; recipe=recipes[r["url"]]; old=done.get(key(r))
            idx=int(r["field"].split("[")[1].split("]")[0])
            def expand(text):
                def spoon(m):
                    number, unit = m.groups()
                    plural = number.isdigit() and int(number)>1
                    return number+" "+("colheres" if plural else "colher")+" de "+unit
                text = re.sub(r"(\d+)\s+(?:c\. de|colher de)\s+(chá|sopa|café|sobremesa)", spoon, text)
                text = re.sub(r"\bc\. de (chá|sopa|café|sobremesa)", r"colher de \1", text)
                text = re.sub(r"\b(\d+)\s+unid\.", lambda m: m[1]+(" unidades" if int(m[1])>1 else " unidade"), text)
                text = re.sub(r"(\bcolher(?:es)? de (?:chá|sopa|café|sobremesa))\s+(?!de\b)(?=[a-záàâãéêíóôõúç])", r"\1 de ", text)
                return text.replace("q.b.", "quanto baste")
            parts=[]
            for j,v in enumerate(recipe["ingredients"]):
                field=f"ingredients[{j}]"
                entry=entries[r["url"]][j] if j<len(entries[r["url"]]) else {}
                saved=done.get((r["url"],field,v))
                kind=entry.get("kind")
                value=entry.get("text",v)
                if saved:
                    value=saved[0]
                    if saved[1]=="section": kind="section"
                    elif saved[1]=="equipment": kind="equipment"
                    elif saved[1]=="exclude": kind="excluded"
                    elif saved[1]=="corrected": kind="ingredient"
                link=f" <a href='/?i={lookup[(r['url'],field)]}'>Editar</a>"
                label=e(expand(value))
                if j==idx: label="<mark>"+label+"</mark>"
                if kind=="section": parts.append("<h3>"+label+link+"</h3>")
                elif kind=="excluded": parts.append("<p><del>"+e(v)+"</del>"+link+"</p>")
                else: parts.append("<p>• "+label+link+"</p>")
            ingredients="".join(parts)
            steps="".join("<li>"+e(v)+"</li>" for v in recipe["steps"])
            options=[("corrected","Corrigir"),("unknown","Quantidade não indicada"),("valid","Já está correto"),("section","Título de secção"),("equipment","Utensílio"),("exclude","Excluir entrada")]
            opts="".join(f"<option value='{v}'"+(" selected" if old and old[1]==v else "")+f">{label}</option>" for v,label in options)
            self.page(top+f"""<section><p>{f"Caso {i+1} de {flagged_count}" if i<flagged_count else "Revisão adicional"} · <a href='/?i={max(0,i-1)}'>Anterior</a> · <a href='/?i={min(len(rows)-1,i+1)}'>Seguinte</a></p><h2>{e(recipe['title'])}</h2><p><a href='{e(r['url'])}' target='_blank' rel='noopener'>Consultar receita original</a></p><p>Problema: {e(r['issue'])}</p><p>Original: <mark>{e(r['original'])}</mark></p><form method='post'><input type='hidden' name='i' value='{i}'><label>Decisão</label><select name='decision'>{opts}</select><label>Texto corrigido (obrigatório para corrigir)</label><input name='corrected' value='{e(old[0] if old else expand(entries[r['url']][idx].get('text',r['original']) if idx<len(entries[r['url']]) else r['original']))}'><label>Observações / fonte da correção</label><textarea name='note'>{e(old[2] if old else '')}</textarea><p><button>Guardar e avançar</button></p></form></section><section><h2>Ingredientes</h2>{ingredients}<h2>Preparação</h2><ol>{steps}</ol></section>""")
        def do_POST(self):
            try:
                form=parse_qs(self.rfile.read(int(self.headers["Content-Length"])).decode(),keep_blank_values=True)
                i=int(form["i"][0])
                if not 0<=i<len(rows): raise ValueError()
                r=rows[i]; decision=form["decision"][0]; corrected=form["corrected"][0].strip()
                if decision not in {"corrected","unknown","valid","section","equipment","exclude"}: raise ValueError()
                if decision=="corrected" and not corrected: raise ValueError()
                if decision in {"unknown","valid"}: corrected=r["original"]
                if decision=="exclude": corrected=""
                if decision in {"section","equipment"} and not corrected: raise ValueError()
                db.execute("INSERT INTO history(url,field,issue,original,corrected,decision,note,timestamp) VALUES(?,?,?,?,?,?,?,?)",(r["url"],r["field"],r["issue"],r["original"],corrected,decision,form.get("note",[""])[0],datetime.now(timezone.utc).isoformat()))
                db.commit();export()
            except (ValueError,KeyError,IndexError):
                self.send_error(400,"Invalid review");return
            self.send_response(303);self.send_header("Location","/");self.end_headers()
    export()
    print(f"Revisão: http://127.0.0.1:{a.port} ({len(rows)} casos)")
    try: HTTPServer(("127.0.0.1",a.port),Handler).serve_forever()
    except KeyboardInterrupt: pass
    finally: db.close()

if __name__=="__main__":
    main()
