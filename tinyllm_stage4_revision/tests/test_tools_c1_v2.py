import sys,unittest,copy
from fractions import Fraction
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'code'))
from tools_c1 import *

class TestC1(unittest.TestCase):
    def setUp(self):
        self.r={'title':'Receita sintética','servings':4,'ingredients':['4 limões','200 g de açúcar','300 g de farinha','100 g de manteiga','400 ml de leite','sal quanto baste']}
    def test_compare_limões(self):
        d=comparar(self.r,'Tenho 3 limões.')
        self.assertTrue(d['ok']); self.assertEqual(d['missing'],1); self.assertEqual(d['factor'],Fraction(3,4))
        self.assertIn('1 limão',falta(self.r,'Tenho 3 limões.')); self.assertIn('3/4 da receita',falta(self.r,'Tenho 3 limões.'))
    def test_single_alias(self):
        self.assertEqual(comparar(self.r,'Tenho 1 limão.')['factor'],Fraction(1,4))
    def test_scale_ingredient(self):
        before=copy.deepcopy(self.r)
        got=escala(self.r,'Ajustar a: Tenho 3 limões.')
        self.assertEqual(got,'3 limões\n150 g de açúcar\n225 g de farinha\n75 g de manteiga\n300 ml de leite\nsal quanto baste')
        self.assertEqual(self.r,before)
    def test_fraction(self):
        self.assertEqual(escala(self.r,'Fator: 3/4'),escala(self.r,'Ajustar a: Tenho 3 limões.'))
        self.assertEqual(escala(self.r,'Fator: 0,75'),escala(self.r,'Fator: 3/4'))
    def test_expansion(self): self.assertIn('6 limões',escala(self.r,'Fator: 3/2'))
    def test_legacy_modes(self):
        self.assertIn('8 limões',escala(self.r,'Dobro da receita'))
        self.assertIn('2 limões',escala(self.r,'Metade da receita'))
        self.assertIn('1 limão',escala(self.r,'1 pessoa'))
        self.assertIn('7 limões',escala(self.r,'7 pessoas'))
    def test_unit_conversion(self):
        d=comparar(self.r,'Tenho 0,15 kg de açúcar.')
        self.assertEqual(d['missing'],50); self.assertEqual(d['factor'],Fraction(3,4))
        self.assertEqual(comparar(self.r,'Tenho 3 dl de leite.')['missing'],100)
    def test_incompatible(self): self.assertFalse(comparar(self.r,'Tenho 3 ml de açúcar.')['ok'])
    def test_missing_ingredient(self): self.assertFalse(comparar(self.r,'Tenho 3 ovos.')['ok'])
    def test_duplicate(self):
        r={**self.r,'ingredients':self.r['ingredients']+['2 limões']}
        self.assertFalse(comparar(r,'Tenho 3 limões.')['ok'])
    def test_pending(self):
        r={**self.r,'ingredient_entries':[{'text':'4 limões','kind':'numeric','c1_quantity_review':'pending'}]}
        self.assertFalse(comparar(r,'Tenho 3 limões.')['ok'])
    def test_qualified(self):
        r={**self.r,'ingredients':self.r['ingredients']+['100 ml de sumo de limão']}
        self.assertFalse(comparar(r,'Tenho 3 limões.')['ok'])
    def test_zero(self):
        self.assertEqual(comparar(self.r,'Tenho 0 limões.')['missing'],4)
        self.assertEqual(escala(self.r,'Ajustar a: Tenho 0 limões.'),BAD_SCALE)
        self.assertEqual(escala(self.r,'Fator: 0'),BAD_SCALE)
    def test_fraction_invalid(self): self.assertEqual(escala(self.r,'Fator: 1/0'),BAD_SCALE)
    def test_enough(self): self.assertIn('suficiente',falta(self.r,'Tenho 5 limões.'))
    def test_no_servings(self):
        r={**self.r,'servings':'desconhecido'}
        self.assertIn('Não foi possível',escala(r,'4 pessoas'))
        self.assertIn('3 limões',escala(r,'Fator: 3/4'))
    def test_partial(self):
        r={**self.r,'ingredients':self.r['ingredients']+['uma pitada de ervas']}
        self.assertIn('Ajuste parcial',escala(r,'Fator: 3/4'))
    def test_no_unsupported_guess(self): self.assertFalse(comparar(self.r,'Tenho 2 colheres de limão.')['ok'])
    def test_execute(self): self.assertEqual(executar('SCALE_QUANTITIES',self.r,'',lambda a,b:'Fator: 3/4'),escala(self.r,'Fator: 3/4'))
    def test_real_format(self):
        r={'servings':4,'ingredients':['4 unidades limão','200 g açúcar']}
        self.assertTrue(comparar(r,'Tenho 3 limões.')['ok'])
        self.assertIn('150 g açúcar',escala(r,'Ajustar a: Tenho 3 limões.'))

if __name__=='__main__': unittest.main(verbosity=2)
