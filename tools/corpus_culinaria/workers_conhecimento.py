"""Bounded concurrent Codex batches; stop dispatching after failure, preserve completed work."""
from concurrent.futures import ThreadPoolExecutor, wait, FIRST_COMPLETED
import time, json
from pathlib import Path
from threading import Lock

def run_batches(jobs, worker, workers):
    jobs=iter(jobs)
    running={}
    stopped=False
    completed=failed=0
    start=time.monotonic()
    with ThreadPoolExecutor(max_workers=workers) as pool:
        def fill():
            while not stopped and len(running)<workers:
                try: job=next(jobs)
                except StopIteration: break
                running[pool.submit(worker,*job)]=job[0]
        fill()
        try:
            while running:
                done,_=wait(running,return_when=FIRST_COMPLETED)
                for f in done:
                    index=running.pop(f)
                    try: ok=f.result()
                    except Exception as e:
                        print("Lote",index+1,"falhou:",repr(e),flush=True)
                        ok=False
                    if ok: completed+=1
                    else:
                        failed+=1
                        stopped=True
                fill()
        except KeyboardInterrupt:
            stopped=True
            print("Interrupção: não serão iniciados novos lotes. A terminar os pedidos ativos.",flush=True)
            for f in running: f.cancel()
            for f in running:
                if f.cancelled():continue
                try:
                    if f.result():completed+=1
                    else:failed+=1
                except Exception:failed+=1
    return {"workers":workers,"completed_this_run":completed,"failed_this_run":failed,"stopped":stopped,"wall_seconds":round(time.monotonic()-start,2)}

def record_usage(root, filename, stdout, elapsed, success):
    """Save usage per attempt, when emitted by Codex JSON events."""
    totals={}
    for line in stdout.splitlines():
        try: event=json.loads(line)
        except ValueError:continue
        usage=event.get("usage")
        if event.get("type")=="turn.completed" and isinstance(usage,dict):
            for k,v in usage.items():
                if isinstance(v,int):totals[k]=totals.get(k,0)+v
    path=Path(root)/"usage"
    path.mkdir(exist_ok=True)
    file=path/(filename+".json")
    # Unique filenames prevent accidental replacement on resumption.
    import uuid
    file=path/(filename+"_"+uuid.uuid4().hex+".json")
    tmp=file.with_suffix(".tmp")
    tmp.write_text(json.dumps({"usage":totals,"usage_available":bool(totals),"seconds":round(elapsed,2),"success":success},ensure_ascii=False)+"\n")
    tmp.replace(file)
