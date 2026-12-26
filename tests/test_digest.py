import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

import ai
import rules
import telegram

SALES = Path(__file__).parent.parent / "data" / "sales.csv"


def product(orders=(20, 20, 20), ads=(0, 0, 0), stock=1000, price=100, cost=50, sku="A-1"):
    return [{"date": date(2026, 10, 4 + i), "sku": sku, "name": "Товар", "orders": o, "revenue": o * price,
             "ads": a, "stock": stock, "unit_cost": cost} for i, (o, a) in enumerate(zip(orders, ads))]


class DemoData(unittest.TestCase):
    """В тестовой таблице ответ известен заранее."""

    def setUp(self):
        self.day, self.products = rules.load(SALES)
        self.items = rules.analyze(self.products)
        self.signals = {i["sku"]: set(i["signals"]) for i in self.items}

    def test_expected_signals(self):
        self.assertEqual(self.signals, {
            "PILLOW-05": {"drop"},
            "KNIFE-06": {"drop", "ads"},
            "BOX-09": {"stock"},
            "PAN-07": {"ads"},
            "MUG-12": {"stock", "ads"},
        })

    def test_high_margin_product_may_spend_over_15_percent(self):
        last = self.products["CANDLE-02"][-1]
        self.assertGreater(last["ads"] / last["revenue"], 0.15)
        self.assertNotIn("CANDLE-02", self.signals)

    def test_small_product_noise_is_ignored(self):
        self.assertNotIn("HOOK-11", self.signals)

    def test_most_expensive_problem_first(self):
        self.assertEqual([i["sku"] for i in self.items], ["PILLOW-05", "KNIFE-06", "BOX-09", "PAN-07", "MUG-12"])


class Losses(unittest.TestCase):
    """Суммы посчитаны вручную: маржа 50 ₽ за штуку, 20 заказов в день."""

    def test_stock(self):  # запас на 2 дня, 5 дней без товара: 5 * 20 * 50
        self.assertEqual(rules.check(product(stock=40))["loss"], 5000)

    def test_ads(self):  # маржа 1000 в день, лимит 500, реклама 800: 300 * 7
        self.assertEqual(rules.check(product(ads=(0, 0, 800)))["loss"], 2100)

    def test_drop(self):  # потеряно 10 заказов: 10 * 50 * 7
        self.assertEqual(rules.check(product(orders=(20, 20, 10)))["loss"], 3500)

    def test_two_problems_do_not_double_count(self):  # 5000 за склад и 300 * 2 дня за рекламу
        self.assertEqual(rules.check(product(ads=(0, 0, 800), stock=40))["loss"], 5600)

    def test_empty_stock_is_one_problem(self):
        self.assertEqual(rules.check(product(orders=(20, 20, 0), stock=0))["signals"], ["stock"])

    def test_no_sales(self):
        self.assertIsNone(rules.check(product(orders=(0, 0, 0))))


class BadTable(unittest.TestCase):
    def load(self, text):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "sales.csv"
            path.write_text(text, encoding="utf-8")
            return rules.load(path)

    def test_errors_are_readable(self):
        lines = SALES.read_text(encoding="utf-8").splitlines()
        cases = {
            "нет колонок": "date,sku\n2026-10-04,A",
            "строка 2": "\n".join([lines[0], lines[1].replace(",40,", ",сорок,")] + lines[2:]),
            "одна строка на каждый день": "\n".join(lines[:-1]),
            "минимум за 2 дня": "\n".join(lines[:13]),
        }
        for message, text in cases.items():
            with self.subTest(message), self.assertRaisesRegex(rules.DataError, message):
                self.load(text)


class AiAnswers(unittest.TestCase):
    def setUp(self):
        self.item = rules.check(product(ads=(0, 0, 7900), stock=40, sku="MUG-12"))

    def advice(self, sku="MUG-12", reason="Реклама 7 900 ₽ слишком дорогая.", action="Снизить ставки."):
        with mock.patch("ai.ask", return_value=({sku: {"sku": sku, "reason": reason, "action": action}}, {})):
            ai.add_advice([self.item])
        return self.item

    def test_number_from_facts_is_accepted(self):
        self.assertEqual(self.advice()["source"], "ai")

    def test_invented_number_is_rejected(self):
        item = self.advice(action="Заказать 300 штук.")
        self.assertEqual(item["source"], "template")
        self.assertIn("300", item["rejected"])

    def test_unknown_sku_is_rejected(self):
        self.assertEqual(self.advice(sku="MUG-99")["source"], "template")

    def test_digest_survives_ai_failure(self):
        with mock.patch("ai.ask", side_effect=OSError("нет сети")):
            info = ai.add_advice([self.item])
        self.assertIn("нет сети", info["error"])
        self.assertIn("поставка", self.item["action"])


class Message(unittest.TestCase):
    def test_only_five_products_in_detail(self):
        items = rules.analyze({f"S-{n}": product(stock=n, sku=f"S-{n}") for n in range(1, 8)})
        ai.add_advice(items[:telegram.TOP], use_ai=False)
        text = telegram.render(date(2026, 10, 6), items, 9)
        self.assertEqual(text.count("👉"), 5)
        self.assertIn("Ещё с сигналами: S-6, S-7.", text)
        self.assertIn("Без сигналов: 2.", text)

    def test_calm_day(self):
        self.assertIn("Сигналов нет", telegram.render(date(2026, 10, 6), [], 12))


if __name__ == "__main__":
    unittest.main()
