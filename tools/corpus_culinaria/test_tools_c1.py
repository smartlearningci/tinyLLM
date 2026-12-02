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
    def test_new_units(self):
        for unidade in ("hastes","rodelas","cubos","tiras","vagens","cápsulas"):
            self.assertEqual(ajustar_linha("2 "+unidade+" ingrediente",2),"4 "+unidade+" ingrediente")
    def test_parenthetical(self):
        self.assertEqual(ajustar_linha("2 unidades (240 g) pepino",2),"4 unidades pepino")
        self.assertEqual(ajustar_linha("250 g (2 unidades) cebola",2),"500 g cebola")
        self.assertIsNone(ajustar_linha("½ emb. (200 g) abóbora",2))
    def test_compound(self):
        self.assertEqual(ajustar_linha("1 + ½ colher de sopa azeite",2),"3 colher de sopa azeite")
        self.assertEqual(ajustar_linha("100 ml + 1 colher de sopa azeite",2),"200 ml + 2 colher de sopa azeite")
    def test_extended_spoon_rules(self):
        self.assertEqual(ajustar_linha("2 farinha",2),"4 colheres de sopa de farinha")
        self.assertEqual(ajustar_linha("2 fermento em pó",2),"4 colheres de chá de fermento em pó")
    def test_extended_formats(self):
        self.assertEqual(ajustar_linha("3x170 g atum",2),"6 unidades (170 g cada) atum")
        self.assertEqual(ajustar_linha("100 a 120 g manteiga",2),"200-240 g manteiga")
        self.assertEqual(ajustar_linha("4 unidades (100 g cada) atum",2),"8 unidades (100 g cada) atum")
    def test_leftovers(self):
        t="sobras de arroz branco cozido"
        self.assertEqual(ajustar_linha(t,2),t+" quanto baste")
        self.assertEqual(executar("INGREDIENTS",{"ingredients":[t]}),t+" quanto baste")
        self.assertEqual(ajustar_linha("250 g sobras de arroz",2),"500 g sobras de arroz")
    def test_package_weight(self):
        t="1 emb. (400 g) mistura chinesa"
        self.assertEqual(executar("INGREDIENTS",{"ingredients":[t]}),"1 embalagem de 400 g de mistura chinesa")
        self.assertEqual(ajustar_linha(t,2),"2 embalagens de 400 g de mistura chinesa")
        self.assertIsNone(ajustar_linha("2 emb. (400 g) mistura chinesa",2))
    def test_ambiguous(self):
        for t in ("2 ingrediente desconhecido","1 emb. (200 g aproximadamente cada) tomate","1 colher de chá + sal"):
            self.assertIsNone(ajustar_linha(t,2))

class TestRevisaoFinal(unittest.TestCase):
    def setUp(self):
        self.r={"servings":4,"ingredients":["150 g de açúcar","2 ovos"],"ingredient_entries":[{"text":"150 g de açúcar","kind":"numeric"},{"text":"2 ovos","kind":"numeric","c1_quantity_review":"pending"}]}
    def test_partial(self):
        out=executar("SCALE_QUANTITIES",self.r,"",lambda a,b:"Dobro da receita")
        self.assertTrue(out.startswith("Ajuste parcial:"))
        self.assertIn("300 g de açúcar",out)
        self.assertIn("2 ovos (quantidade original; por confirmar, não ajustada)",out)
        self.assertNotIn("4 ovos",out)
    def test_pending_missing(self):
        self.assertIn("Não foi possível",executar("MISSING_QUANTITY",self.r,"",lambda a,b:"Tenho 1 ovos."))
    def test_pending_ingredients(self):
        self.assertIn("2 ovos (quantidade por confirmar)",executar("INGREDIENTS",self.r))

if __name__=="__main__":
    unittest.main()
