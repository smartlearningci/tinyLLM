import unittest
from tools_c1 import executar, ajustar_linha, quantidade
from fractions import Fraction

class TestC1(unittest.TestCase):
    def setUp(self):
        self.r={"servings":4,"ingredients":["3 ovos","150 g de açúcar","200 g de farinha","sal quanto baste"]}
    def run_tool(self,intent,extracted):
        return executar(intent,self.r,"Pergunta de teste",lambda instruction,question:extracted)
    def test_ingredients(self):
        self.assertEqual(executar("INGREDIENTS",self.r),"\n".join(self.r["ingredients"]))
    def test_scale(self):
        self.assertEqual(self.run_tool("SCALE_QUANTITIES","8 pessoas"),"6 ovos\n300 g de açúcar\n400 g de farinha\nsal quanto baste")
    def test_half(self):
        self.assertIn("75 g de açúcar",self.run_tool("SCALE_QUANTITIES","Metade da receita"))
    def test_missing(self):
        self.assertEqual(self.run_tool("MISSING_QUANTITY","Tenho 2 ovos."),"Quantidade em falta: 1 ovos.")
    def test_conversion(self):
        self.assertEqual(self.run_tool("MISSING_QUANTITY","Tenho 0,1 kg de açúcar."),"Quantidade em falta: 50 g de açúcar.")
    def test_enough(self):
        self.assertEqual(self.run_tool("MISSING_QUANTITY","Tenho 4 ovos."),"A quantidade disponível é suficiente.")
    def test_unknown(self):
        self.assertIn("confirmar",self.run_tool("MISSING_QUANTITY","Quantidade desconhecida"))
    def test_incompatible(self):
        self.assertIn("Não foi possível",self.run_tool("MISSING_QUANTITY","Tenho 100 ml de açúcar."))
    def test_fallback(self):
        for intent in ("OUT_OF_DOMAIN","UNSUPPORTED","UNCLEAR"):
            self.assertTrue(executar(intent))
    def test_unknown_servings(self):
        self.r["servings"]=None
        self.assertIn("confirmar",self.run_tool("SCALE_QUANTITIES","8 pessoas"))

class TestQuantidades(unittest.TestCase):
    def test_fraction(self):
        self.assertEqual(quantidade("½ colher de chá sal")[0],Fraction(1,2))
        self.assertEqual(quantidade("1⁄3 kg farinha")[0],Fraction(1,3))
    def test_mixed(self):
        self.assertEqual(ajustar_linha("1 ½ colher de sopa azeite",2),"3 colher de sopa azeite")
    def test_decimal(self):
        self.assertEqual(ajustar_linha("1 g sal",Fraction(1,2)),"0,5 g sal")
    def test_joined(self):
        self.assertEqual(ajustar_linha("50g farinha",2),"100 g farinha")
    def test_range(self):
        self.assertEqual(ajustar_linha("1-2 unidades cebola",2),"2-4 unidades cebola")
    def test_approx(self):
        self.assertEqual(ajustar_linha("± 700 ml caldo",2),"aproximadamente 1400 ml caldo")
    def test_approved_spoon_units(self):
        for nome,tipo in (("azeite","sopa"),("sal","chá"),("açúcar mascavado","chá"),("mostarda","chá"),("colorau","chá")):
            for n in (1,2):
                with self.subTest(nome=nome,n=n):
                    self.assertEqual(ajustar_linha(f"{n} {nome}",2),f"{2*n} "+("colher" if n==1 else "colheres")+f" de {tipo} de {nome}")
                    self.assertEqual(executar("INGREDIENTS",{"ingredients":[f"{n} {nome}"]}),f"{n} "+("colher" if n==1 else "colheres")+f" de {tipo} de {nome}")
    def test_ambiguous(self):
        for t in ("2 farinha","1 emb. (200 g) tomate","1 colher de chá + 1 colher de sopa sal"):
            self.assertIsNone(ajustar_linha(t,2))

if __name__=="__main__":
    unittest.main()
