#!/usr/bin/env python3
"""Conclui as 110 000 adaptacoes Codex; exporta, audita e gera revisao.

Mantem a fila, a prompt, o modelo e os lotes da producao_v1.
Nunca aprova automaticamente historias para treino.
"""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
import fcntl
import gzip
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import sys
import time
from threading import Event
from types import SimpleNamespace

import codex_adapt_stories as pipeline

FILENAME = re.compile(r'^batch_(\d{6})\.(json|events\.jsonl|error\.txt)$')
QUOTA_TERMS = ('limite de utilizacao codex', 'usage limit', 'quota exceeded',
               'usage cap', 'weekly usage', 'usage_limit_reached', 'rate_limit_exceeded')


@dataclass
class Progress:
    done: set[int]
    pending: set[int]
    errors: dict[int, str]


def scan(batches_dir: Path, total_batches: int) -> Progress:
    done, partial, errors = set(), set(), {}
    for file in batches_dir.glob('batch_*'):
        found = FILENAME.fullmatch(file.name)
        if not found:
            continue
        index = int(found.group(1))
        if index >= total_batches:
            continue
        kind = found.group(2)
        if kind == 'json':
            done.add(index)
        else:
            partial.add(index)
            if kind == 'error.txt':
                errors[index] = file.read_text(encoding='utf-8', errors='replace').strip()
    return Progress(done, partial - done, {k: v for k, v in errors.items() if k not in done})


def internet() -> bool:
    """Apenas sinal indicativo de conectividade; nao confirma quota Codex."""
    for host in ('chatgpt.com', 'github.com'):
        try:
            with socket.create_connection((host, 443), timeout=6):
                return True
        except OSError:
            pass
    return False


def esperar_rede(intervalo: int, check=internet, sleep=time.sleep) -> None:
    while not check():
        print(f'REDE INDISPONIVEL; nova verificacao em {intervalo}s. Ctrl+C para parar.',
              flush=True)
        sleep(intervalo)


def exigir_login_chatgpt() -> None:
    """Nao permitir que a recuperacao direta use credenciais de API pagas."""
    if os.getenv('OPENAI_API_KEY') or os.getenv('CODEX_API_KEY'):
        raise RuntimeError('Remover OPENAI_API_KEY/CODEX_API_KEY: usar login ChatGPT Codex.')
    try:
        login = subprocess.run(['codex', 'login', 'status'], capture_output=True,
                               text=True, timeout=30, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise RuntimeError('Nao foi possivel confirmar o login Codex ChatGPT.') from exc
    if login.returncode or 'chatgpt' not in (login.stdout + login.stderr).casefold():
        raise RuntimeError('Executa codex login com a tua conta ChatGPT e repete.')


def guard_state(path: Path, state: dict) -> None:
    temp = path.with_suffix('.partial')
    temp.write_text(json.dumps(state, ensure_ascii=False, indent=2) + '\n',
                    encoding='utf-8')
    temp.replace(path)


def quota_error(progress: Progress) -> bool:
    return any(any(term in message.lower() for term in QUOTA_TERMS)
               for message in progress.errors.values())


def pending_batches(queue: Path, ids: set[int], batch_size: int):
    if not ids:
        return
    total = (max(ids) + 1) * batch_size
    for index, batch in pipeline.batches(queue, total, batch_size):
        if index in ids:
            yield index, batch


def recuperar(args, cfg, target) -> int:
    result = pipeline.recover_events(args, args.queue, target, cfg)
    if result:
        print(f'RECUPERADOS SEM CODEX: {result} lotes', flush=True)
    return result


def repetir_pendentes(args, cfg, progress: Progress, saved: dict,
                      state_path: Path, max_retries: int) -> None:
    retry_counts = saved.setdefault('repeticoes', {})
    pending = sorted(progress.pending)
    too_many = [idx for idx in pending if retry_counts.get(str(idx), 0) >= max_retries]
    if too_many:
        raise RuntimeError('Limite de repeticoes automaticas atingido nos lotes: ' +
                           ', '.join(f'{idx:06d}' for idx in too_many[:30]) +
                           '. Rever antes de gastar mais plafond.')
    stop = Event()
    tasks = list(pending_batches(args.queue, set(pending), args.batch_size))
    if len(tasks) != len(pending):
        raise RuntimeError('Nao foi possivel localizar todos os lotes pendentes na fila.')
    print(f'A repetir {len(tasks)} lotes incompletos (maximo {max_retries} tentativas '
          'novas por lote, guardadas entre execucoes).', flush=True)
    # O historico e atualizado antes de iniciar as chamadas para impedir ciclos
    # de despesa ao relancar o programa depois de uma interrupcao.
    for index, _ in tasks:
        retry_counts[str(index)] = retry_counts.get(str(index), 0) + 1
    guard_state(state_path, saved)
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        futures = [pool.submit(pipeline.codex_call, i, b, args, cfg, stop)
                   for i, b in tasks]
        for future in as_completed(futures):
            status, name = future.result()
            print(status, name, flush=True)
    if stop.is_set():
        raise RuntimeError('Limite de utilizacao Codex detetado. Paragem de seguranca.')


def verificar_gzip(path: Path, expected: int) -> None:
    with gzip.open(path, 'rt', encoding='utf-8') as f:
        n = sum(bool(line.strip()) for line in f)
    if n != expected:
        raise RuntimeError(f'{path}: {n} registos; esperados {expected}')


def finalizar(total: int) -> None:
    adapted = Path(f'dados/corpus_ptpt/historias/adaptados/codex_{total}.jsonl.gz')
    audited = Path(f'dados/corpus_ptpt/historias/auditoria/codex_{total}.jsonl.gz')
    review = Path(f'dados/corpus_ptpt/historias/revisao/codex_{total}.csv')
    cli = Path(pipeline.__file__).resolve()
    audit_script = cli.with_name('historias_ptpt.py')
    stages = [
        (adapted, [sys.executable, str(cli), 'exportar', '--limit', str(total),
                   '--out', str(adapted)]),
        (audited, [sys.executable, str(audit_script), 'auditar',
                   '--adaptados', str(adapted), '--out', str(audited)]),
        (review, [sys.executable, str(audit_script), 'amostrar',
                  '--auditados', str(audited), '--csv', str(review), '--por-lote', '20'])
    ]
    for path, command in stages:
        if path.is_file():
            print('JA EXISTE:', path, flush=True)
        else:
            print('A CRIAR:', path, flush=True)
            result = subprocess.run(command, check=False)
            if result.returncode:
                raise RuntimeError(f'Etapa final falhou: {path}')
        if path.suffix == '.gz':
            verificar_gzip(path, total)
    print('\nCONVERSAO, EXPORTACAO E AUDITORIA CONCLUIDAS.', flush=True)
    print('Revisao humana ainda pendente:', review, flush=True)
    print('Nenhuma historia foi aprovada automaticamente para treino.', flush=True)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--limit', type=int, default=110000)
    p.add_argument('--workers', type=int, default=4)
    p.add_argument('--por-ronda', type=int, default=250,
                   help='Maximo de chamadas novas por ronda (predefinido 250)')
    p.add_argument('--repeticoes', type=int, default=2,
                   help='Maximo de novas tentativas por lote, mesmo apos relancar')
    p.add_argument('--espera-rede', type=int, default=60)
    p.add_argument('--dry-run', action='store_true')
    a = p.parse_args(argv)
    if a.limit < 1 or a.limit % 10 or not 1 <= a.workers <= 12:
        p.error('limit deve ser multiplo de 10 e workers entre 1 e 12')
    if a.por_ronda < 1 or a.repeticoes < 0 or a.espera_rede < 1:
        p.error('por-ronda e espera-rede positivos; repeticoes >= 0')
    meta = pipeline.load_manifest(pipeline.DEFAULT_QUEUE)
    if a.limit > meta['count']:
        p.error('limit excede a fila disponivel')

    run = pipeline.DEFAULT_RUN
    cfg = json.loads((run/'run_config.json').read_text(encoding='utf-8'))
    if (cfg['queue_sha256'] != meta['queue_sha256']
            or cfg['batch_size'] != 10
            or cfg['prompt_version'] != pipeline.PROMPT_VERSION):
        raise RuntimeError('Fila ou batch-size incompatível com a producao anterior.')
    args = SimpleNamespace(out=run, queue=pipeline.DEFAULT_QUEUE,
                           batch_size=10, workers=a.workers,
                           model=cfg['model'], reasoning=cfg['reasoning'],
                           timeout=600, codex='codex', retry_errors=True,
                           max_new_batches=a.por_ronda, limit=a.limit,
                           dry_run=False, recover_events=False)
    target_batches = a.limit // 10
    state_path = run/'producao_final_estado.json'
    saved = json.loads(state_path.read_text(encoding='utf-8')) if state_path.exists() \
        else {'meta': {'limit': a.limit, 'queue_sha256': cfg['queue_sha256']}, 'repeticoes': {}}
    if saved.get('meta') != {'limit': a.limit, 'queue_sha256': cfg['queue_sha256']}:
        raise RuntimeError('Estado de producao final pertence a outra fila/meta.')

    if a.dry_run:
        status = scan(run/'batches', target_batches)
        print(f'SIMULACAO: {len(status.done)}/{target_batches} lotes validos, '
              f'{len(status.pending)} pendentes, {a.limit-len(status.done)*10} historias por completar.')
        print('Nenhuma chamada Codex nem escrita feita.')
        return

    run.mkdir(parents=True, exist_ok=True)
    with (run/'producao_final.lock').open('a') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise RuntimeError('Ja existe outra execucao automatica ativa.')
        guard_state(state_path, saved)
        while True:
            status = scan(run/'batches', target_batches)
            print(f'\nESTADO: {len(status.done)}/{target_batches} lotes; '
                  f'{len(status.pending)} pendentes; {a.limit-len(status.done)*10} '
                  'historias por concluir.', flush=True)
            if len(status.done) == target_batches:
                if status.pending:
                    raise RuntimeError('Inconsistencia: lotes pendentes apos conclusao.')
                finalizar(a.limit)
                return
            # So percorrer os eventos da parte ja tentada e apenas se houver
            # registos pendentes; evita reabrir as 110 000 historias por ronda.
            if status.pending:
                recovery_limit = (max(status.pending) + 1) * args.batch_size
                recovered = recuperar(args, cfg, recovery_limit)
                if recovered:
                    continue
            status = scan(run/'batches', target_batches)
            if quota_error(status):
                raise RuntimeError('Limite Codex detetado nos erros: parar e aguardar '
                                   'reposicao do plafond antes de retomar.')
            esperar_rede(a.espera_rede)
            exigir_login_chatgpt()
            if status.pending:
                repetir_pendentes(args, cfg, status, saved, state_path, a.repeticoes)
                continue
            previous = len(status.done)
            cmd = [sys.executable, str(Path(pipeline.__file__).resolve()), 'gerar',
                   '--limit', str(a.limit), '--batch-size', '10',
                   '--workers', str(a.workers), '--reasoning', cfg['reasoning'],
                   '--model', cfg['model'], '--max-new-batches', str(a.por_ronda),
                   '--stop-on-cli-error']
            print('NOVA RONDA:', ' '.join(cmd), flush=True)
            result = subprocess.run(cmd, check=False)
            current = scan(run/'batches', target_batches)
            if len(current.done) <= previous and not current.pending:
                raise RuntimeError('Ronda sem progresso nem erros identificados; parar.')
            if result.returncode:
                print('Ronda interrompida; a recuperar eventos antes de novas chamadas.',
                      flush=True)


if __name__ == '__main__':
    try:
        main()
    except KeyboardInterrupt:
        print('\nInterrompido. Pode retomar com o mesmo comando.', file=sys.stderr)
        sys.exit(130)
    except Exception as exc:
        print('\nPARAGEM SEGURA:', exc, file=sys.stderr)
        sys.exit(1)
