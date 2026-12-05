import sys,unittest,tempfile,types,collections
from pathlib import Path
from fractions import Fraction
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'code'))
import rever_stage4 as r

class TestReview(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root=r.ROOT;cls.old=r.load_stage3(root/'originais'/'dataset_stage3_original.zip')
        cls.sub=r.taxonomy(root/'originais'/'dataset_stage3_original.zip');cls.candidates=r.load_candidates(root/'candidatos')
        cls.blacklist={r.key(x['question']) for x in r.read(root/'relatorios'/'semelhancas_candidatos.json')['matches']}
    def test_equivalent_units(self):
        self.assertEqual(r.param_signature('C','Tenho 0,5 kg de açúcar.'),r.param_signature('C','Tenho 500 g de açúcar.'))
        self.assertEqual(r.param_signature('C','Tenho 1 limão.'),r.param_signature('C','Tenho 1 limões.'))
        self.assertNotEqual(r.param_signature('C','Tenho 500 g de açúcar.'),r.param_signature('C','Tenho 500 ml de açúcar.'))
    def test_factor(self):
        self.assertEqual(r.param_signature('B','Fator: 0,75'),r.param_signature('B','Fator: 3/4'))
        self.assertEqual(r.param_signature('B','Metade da receita'),r.param_signature('B','Fator: 1/2'))
        self.assertIsNone(r.param_signature('B','Fator: 0'));self.assertIsNone(r.param_signature('B','Fator: 1/0'))
        self.assertEqual(r.param_signature('B','Ajustar a: Tenho 3 limões.'),('ingredient','unidade','limão',Fraction(3)))
    def test_audit_invalid_ids(self):
        def d(i):return dict(id=i,label='A',subtype=0,parameters='',certain=True,natural=True,style='direta')
        invalid={**d(2),'subtype':99}
        mock=types.SimpleNamespace(call=lambda *a:{'decisions':[d(0),d(1),d(1),invalid,d(10)]})
        good=r.audit_batch(mock,['Pergunta 0?','Pergunta 1?','Pergunta 2?'],self.sub,0)
        self.assertEqual([x['id'] for x in good],[0])
    def test_grouped_generation(self):
        missing=[{'split':'train','label':'A','subtype':i,'missing':2} for i in range(5)]+[{'split':'test','label':'J','subtype':0,'missing':2}]
        plans=r.generation_jobs(missing,8);self.assertEqual(len(plans),2)
        self.assertEqual(len(plans[0]['requests']),5);self.assertTrue(all(sum(x['n'] for x in p['requests'])<=80 for p in plans))
    def test_reject_semantically_wrong(self):
        q='Tenho 3 limões. Chegam?';v={r.key(q):{'certain':True,'natural':True,'label':'C','parameters':'Tenho 4 limões.'}}
        self.assertFalse(r.approved(q,'C',v,'Tenho 3 limões.'))
    def test_mock_assembly(self):
        # An offline structural test only. Simulated votes are never persisted
        # as actual audit results or packaged as training data.
        votes={}
        for s in r.SPLITS:
            for x in self.candidates[s]['extraction']+self.candidates[s]['A']:
                c=x['task'][-1];votes[r.key(x['question'])]={'question':x['question'],'label':c,'certain':True,'natural':True,'parameters':x['completion'] if c in 'BC' else '', 'style':'direta','subtype':0}
        selected,missing=r.select_tasks(self.candidates,votes,self.blacklist)
        self.assertFalse(missing)
        with tempfile.TemporaryDirectory() as d:
            report={};data=r.assemble(selected,self.old,self.sub,Path(d)/'data',report)
            self.assertEqual({s:len(x) for s,x in data.items()},{'train':10500,'validation':1050,'test':2100})
    def test_cross_split_conflict(self):
        # Verify the full-data test catches a duplicated question across partitions
        # even if it is only punctuation/case that differs.
        self.assertEqual(r.key('Tenho 3 limões. Chegam?'),r.key('tenho 3 LIMÕES chegam'))

if __name__=='__main__':unittest.main(verbosity=2)
