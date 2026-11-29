"""Testes offline para a producao continua; nao chamam o Codex nem a rede."""
import gzip
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import producao_final_codex as auto


class TestProducaoFinal(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.run = self.root/'producao'
        (self.run/'batches').mkdir(parents=True)
        self.batches = self.run/'batches'

    def test_scan_ignora_historico_e_concluidos(self):
        (self.batches/'batch_000000.json').write_text('{}')
        (self.batches/'batch_000000.error.txt').write_text('Erro resolvido')
        (self.batches/'batch_000001.error.txt').write_text('Codex exit=1')
        (self.batches/'batch_000002.events.jsonl').write_text('{}')
        (self.batches/'batch_000001.attempt_001.error.txt').write_text('Historico')
        (self.batches/'batch_000099.error.txt').write_text('Fora do limite')
        result = auto.scan(self.batches, 3)
        self.assertEqual(result.done, {0})
        self.assertEqual(result.pending, {1, 2})
        self.assertEqual(result.errors, {1:'Codex exit=1'})

    def test_quota_nao_tenta_repetir(self):
        progress = auto.Progress(set(), {2}, {2:'Limite de utilizacao Codex: suspender novos lotes.'})
        self.assertTrue(auto.quota_error(progress))
        self.assertFalse(auto.quota_error(auto.Progress(set(), {3}, {3:'Codex exit=1'})))

    def test_retry_apenas_pendentes_e_registo_de_tentativas(self):
        queue = self.root/'fila.jsonl'
        rows = [{'id':f'tinystories:{i}', 'sha_original':str(i),
                 'text_original':'historia'} for i in range(40)]
        queue.write_text(''.join(json.dumps(r)+'\n' for r in rows), encoding='utf-8')
        args = SimpleNamespace(queue=queue, out=self.run, batch_size=10, workers=2,
                               retry_errors=True)
        cfg = {'model':'test', 'batch_size':10}
        saved = {'meta': {'limit':40,'queue_sha256':'test'}, 'repeticoes':{}}
        state_path = self.run/'producao_final_estado.json'
        progress = auto.Progress(done={0,2}, pending={1,3}, errors={1:'erro',3:'erro'})
        called = []
        def fake_call(i, batch, args, cfg, stop):
            called.append(i)
            self.assertEqual(len(batch), 10)
            return 'ok', f'batch_{i:06d}'
        with patch.object(auto.pipeline,'codex_call',side_effect=fake_call):
            auto.repetir_pendentes(args, cfg, progress, saved, state_path, 2)
            self.assertEqual(set(called), {1,3})
            self.assertEqual(saved['repeticoes'], {'1':1,'3':1})
            state = json.loads(state_path.read_text(encoding='utf-8'))
            self.assertEqual(state['repeticoes']['3'],1)
            auto.repetir_pendentes(args, cfg, progress, saved, state_path, 2)
            with self.assertRaisesRegex(RuntimeError,'Limite de repeticoes'):
                auto.repetir_pendentes(args, cfg, progress, saved, state_path, 2)

    def test_esperar_rede_faz_pausa(self):
        calls = iter([False,False,True])
        sleeps = []
        auto.esperar_rede(2, check=lambda:next(calls), sleep=sleeps.append)
        self.assertEqual(sleeps,[2,2])

    def test_paragem_codex_cli_quando_rede_falha(self):
        batch = [{'id':'tinystories:123456789012345678901234',
                  'sha_original':'123456789012345678901234',
                  'text_original':'Uma historia simples.'}]
        args = SimpleNamespace(out=self.run, codex='codex', reasoning='low',
                               model='teste', timeout=2, retry_errors=False,
                               stop_on_cli_error=True)
        import threading
        stop = threading.Event()
        failure = SimpleNamespace(returncode=1, stdout='', stderr='network unreachable')
        with patch.object(auto.pipeline.subprocess,'run',return_value=failure):
            status, name = auto.pipeline.codex_call(0,batch,args,{},stop)
        self.assertEqual(status,'error')
        self.assertTrue(stop.is_set())
        self.assertTrue((self.batches/'batch_000000.error.txt').exists())

    def test_login_exige_chatgpt_sem_chave_api(self):
        login = SimpleNamespace(returncode=0, stdout='Logged in with ChatGPT',
                                stderr='')
        with patch.dict(auto.os.environ, {'OPENAI_API_KEY':'teste'}):
            with self.assertRaisesRegex(RuntimeError,'Remover OPENAI_API_KEY'):
                auto.exigir_login_chatgpt()
        with patch.dict(auto.os.environ, {'OPENAI_API_KEY':'', 'CODEX_API_KEY':''}):
            with patch.object(auto.subprocess,'run',return_value=login) as run:
                auto.exigir_login_chatgpt()
                self.assertEqual(run.call_args.args[0],['codex','login','status'])
            with patch.object(auto.subprocess,'run',return_value=SimpleNamespace(
                    returncode=0, stdout='API key authentication', stderr='')):
                with self.assertRaisesRegex(RuntimeError,'codex login'):
                    auto.exigir_login_chatgpt()

    def test_verificar_exportacao_gzip(self):
        path = self.root/'saida.gz'
        with gzip.open(path,'wt',encoding='utf-8') as f:
            for n in range(2):
                f.write(json.dumps({'id':n})+'\n')
        auto.verificar_gzip(path, 2)
        with self.assertRaisesRegex(RuntimeError,'esperados 3'):
            auto.verificar_gzip(path, 3)


if __name__ == '__main__':
    unittest.main()
