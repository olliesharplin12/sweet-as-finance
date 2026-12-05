import os
import sqlite3
import tempfile
import unittest

from src.database.database import setup_database
from src.importers.transformer import CATEGORIES, ANZDebitTransformer
from src.util.allocations import parse_allocation_input


def parse(text, total=-100.0, date='2026-04-02'):
    return parse_allocation_input(text, total, date, CATEGORIES)


class ParseAllocationInputTests(unittest.TestCase):
    def test_single_category_defaults_to_transaction_date_and_full_amount(self):
        self.assertEqual(parse("H"), [
            {'category': 'Health', 'amount_nzd': -100.0, 'effective_date': '2026-04-02', 'note': None}
        ])

    def test_single_category_with_date_and_note(self):
        result = parse("h 26/04/2026 new, shoes")
        self.assertEqual(result[0]['effective_date'], '2026-04-26')
        self.assertEqual(result[0]['note'], 'new, shoes')

    def test_dash_keeps_transaction_date(self):
        self.assertEqual(parse("H - a note")[0]['effective_date'], '2026-04-02')

    def test_split_with_rest(self):
        result = parse("EO 30, F 45.50, H rest")
        self.assertEqual([a['amount_nzd'] for a in result], [-30.0, -45.5, -24.5])
        self.assertEqual([a['category'] for a in result], ['Eat Out', 'Food', 'Health'])

    def test_split_without_rest_must_sum_to_total(self):
        self.assertEqual(sum(a['amount_nzd'] for a in parse("EO 60, F 40")), -100.0)
        with self.assertRaises(ValueError):
            parse("EO 60, F 30")

    def test_split_keeps_positive_sign_for_income(self):
        result = parse("INC 40, TRF rest", total=100.0)
        self.assertEqual([a['amount_nzd'] for a in result], [40.0, 60.0])

    def test_split_per_part_date_and_note(self):
        result = parse("EO 30 - lunch, F rest 05/05/2026")
        self.assertEqual(result[0]['note'], 'lunch')
        self.assertEqual(result[1]['effective_date'], '2026-05-05')

    def test_sub_cent_difference_absorbed_by_last_part(self):
        result = parse("EO 10, F 2.35", total=-12.3456)
        self.assertAlmostEqual(sum(a['amount_nzd'] for a in result), -12.3456)

    def test_rejects_bad_input(self):
        for text in ["", "ZZ", "EO 30, F rest, H rest", "EO 200, F rest", "EO 30, F", "H 99/99/2026", "EO abc, F rest"]:
            with self.subTest(text=text), self.assertRaises(ValueError):
                parse(text)


class DatabaseTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.dir.name, 'test.db')

    def tearDown(self):
        self.dir.cleanup()

    def test_insert_into_unified_writes_transaction_and_allocations(self):
        setup_database(self.path)
        conn = sqlite3.connect(self.path)
        data = {
            'source': 'ANZ_DEBIT', 'row_hash': 'h', 'amount_nzd': -100.0,
            'transaction_date': '2026-04-02', 'description': 'x', 'raw_json': '{}',
            'allocations': parse("EO 30, F rest"),
        }
        ANZDebitTransformer().insert_into_unified(conn, data)
        conn.commit()

        self.assertEqual(conn.execute("SELECT category, amount_nzd FROM allocations ORDER BY id").fetchall(),
                         [('Eat Out', -30.0), ('Food', -70.0)])
        self.assertEqual(conn.execute("SELECT SUM(amount_nzd) FROM v_spend").fetchone()[0], -100.0)
        conn.close()



if __name__ == '__main__':
    unittest.main()
