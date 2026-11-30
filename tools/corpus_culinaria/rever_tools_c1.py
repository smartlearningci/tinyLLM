"""Revisão manual C1. Não modifica a base original."""
import json, sqlite3, html, argparse
from pathlib import Path
from http.server import HTTPServer, BaseHTTPRequestHandler
from urllib.parse import parse_qs
from tools_c1 import receita, ajustar_linha

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--dir",default="dados/culinaria")
    p.add_argument("--port",type=int,default=8766)
    a=p.parse_args()
    base=Path(a.dir)
    rows=json.loads((base/"revisao_tools_c1.json").read_text())
    items=[(r,e) for r in rows for e in r["rejeicoes"]]
    con=sqlite3.connect(base/"correcoes_c1.sqlite")
    con.execute("CREATE TABLE IF NOT EXISTS history(id INTEGER PRIMARY KEY, url TEXT, source_index INTEGER, original TEXT, decision TEXT, corrected TEXT, note TEXT, created TEXT DEFAULT CURRENT_TIMESTAMP)")
    con.commit()
    def saved():
        return {(u,i,t):(d,c,n) for u,i,t,d,c,n in con.execute("SELECT url,source_index,original,decision,corrected,note FROM history ORDER BY id")}
    def key(r,e): return r["url"],e["source_index"],e["ingrediente"]
    esc=lambda x:html.escape(str(x),quote=True)
    class Handler(BaseHTTPRequestHandler):
        def page(self,body,status=200):
            self.send_response(status);self.send_header("Content-Type","text/html; charset=utf-8");self.end_headers()
            self.wfile.write(("<meta charset=utf-8><style>body{font:17px system-ui;max-width:1000px;margin:32px auto;padding:16px}input,textarea,select,button{font:inherit;padding:8px}textarea{width:95%}mark{background:#ffe5a0}li{margin:6px}a{color:#1765a0}</style>"+body).encode())
        def do_GET(self):
            done=saved()
            try:
                q=parse_qs(self.path.partition("?")[2])
                idx=int(q["i"][0]) if "i" in q else next((i for i,(r,e) in enumerate(items) if key(r,e) not in done),len(items))
            except ValueError: return self.page("Índice inválido",400)
            if idx==len(items): return self.page(f"<h1>Revisão concluída</h1>{len(done)} decisões guardadas. <a href='/?i=0'>Rever desde o início</a>")
            if not 0<=idx<len(items): return self.page("Índice inválido",400)
            r,e=items[idx]; k=key(r,e)
            data=receita(r["url"],str(base/"culinaria.sqlite")) or {}
            entries=data.get("ingredient_entries",[])
            ing="".join("<li>"+("<mark>"+esc(x["text"])+"</mark>" if x.get("source_index")==e["source_index"] else esc(x["text"]))+"</li>" for x in entries)
            steps="".join("<li>"+esc(x)+"</li>" for x in data.get("steps",[]))
            d,c,n=done.get(k,("corrected",e["ingrediente"],""))
            opts="".join(f'<option value="{v}"'+(" selected" if v==d else "")+f">{label}</option>" for v,label in [("corrected","Corrigir"),("exclude","Excluir artefacto"),("unknown","Quantidade desconhecida")])
            self.page(f'<h1>Revisão C1</h1><p>{sum(key(r,e) in done for r,e in items)}/{len(items)} revistos · Caso {idx+1}</p><h2>{esc(r["title"])}</h2><a href="{esc(r["url"])}" target="_blank" rel="noopener">Receita original</a><p>Motivo: {esc(e["motivo"])}</p><h3>{esc(e["ingrediente"])}</h3><form method="post"><input type="hidden" name="i" value="{idx}"><select name="decision">{opts}</select><p><textarea name="corrected" rows="2">{esc(c)}</textarea></p><p><textarea name="note" placeholder="Justificação / observações">{esc(n)}</textarea></p><button>Guardar e avançar</button></form><p><a href="/?i={max(0,idx-1)}">Anterior</a> · <a href="/?i={idx+1}">Seguinte</a> · <a href="/">Próximo pendente</a></p><h3>Ingredientes</h3><ul>{ing}</ul><h3>Preparação</h3><ol>{steps}</ol>')
        def do_POST(self):
            try:
                size=int(self.headers.get("Content-Length","0"))
                if not 0<size<20000: raise ValueError()
                q=parse_qs(self.rfile.read(size).decode(),keep_blank_values=True)
                i=int(q["i"][0])
                if not 0<=i<len(items): raise ValueError()
                r,e=items[i];d=q["decision"][0];c=q["corrected"][0].strip();n=q["note"][0].strip()
                if d not in {"corrected","exclude","unknown"}: raise ValueError()
                if d=="corrected" and (not c or ajustar_linha(c,2) is None): return self.page("Correção ainda não interpretável. <a href='/?i="+str(i)+"'>Voltar</a>",400)
                if d=="exclude" and not n: return self.page("Indica a justificação da exclusão. <a href='/?i="+str(i)+"'>Voltar</a>",400)
                if d=="exclude": c=""
                if d=="unknown": c=e["ingrediente"]
                con.execute("INSERT INTO history(url,source_index,original,decision,corrected,note) VALUES(?,?,?,?,?,?)",(*key(r,e),d,c,n));con.commit()
                out=[dict(url=u,source_index=j,original=t,decision=v[0],corrected=v[1],note=v[2]) for (u,j,t),v in saved().items()]
                tmp=base/"correcoes_c1.json.tmp";tmp.write_text(json.dumps(out,ensure_ascii=False,indent=2));tmp.replace(base/"correcoes_c1.json")
            except (ValueError,KeyError,IndexError,ZeroDivisionError): return self.page("Dados inválidos",400)
            self.send_response(303);self.send_header("Location","/");self.end_headers()
    print(f"Revisão: http://127.0.0.1:{a.port} — {len(items)} casos")
    HTTPServer(("127.0.0.1",a.port),Handler).serve_forever()
if __name__=="__main__": main()
