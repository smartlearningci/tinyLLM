import unittest
from tools_c1 import executar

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

if __name__=="__main__":
    unittest.main()
