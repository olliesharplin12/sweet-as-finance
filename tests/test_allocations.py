import os
import sqlite3
import tempfile
import unittest

import pandas as pd

from src.database.database import setup_database
from src.importers.transformer import CATEGORIES, ANZCreditTransformer, ANZDebitTransformer, WiseTransformer
from src.shared_expenses.shared_expenses import add_shared_expense
from src.util.allocations import parse_allocation_input


def parse(text, total=-100.0, date='2026-04-02'):
    return parse_allocation_input(text, total, date, CATEGORIES)


class ParseAllocationInputTests(unittest.TestCase):
    def test_single_category_defaults_to_transaction_date_and_full_amount(self):
        self.assertEqual(parse("F"), [
            {'category': 'Food', 'amount_nzd': -100.0, 'effective_date': '2026-04-02', 'note': None}
        ])

    def test_note_required_for_some_categories(self):
        for text in ["H", "H 26/04/2026", "W - ", "EO 30, TRV rest", "SHR"]:
            with self.subTest(text=text), self.assertRaisesRegex(ValueError, "note is required"):
                parse(text)
        self.assertEqual(parse("H - physio")[0]['note'], 'physio')
        self.assertEqual(parse("EO 30, TRV rest 05/05/2026 flights")[1]['note'], 'flights')

    def test_single_category_with_date_and_note(self):
        result = parse("h 26/04/2026 new, shoes")
        self.assertEqual(result[0]['effective_date'], '2026-04-26')
        self.assertEqual(result[0]['note'], 'new, shoes')

    def test_dash_keeps_transaction_date(self):
        self.assertEqual(parse("H - a note")[0]['effective_date'], '2026-04-02')

    def test_split_with_rest(self):
        result = parse("EO 30, F 45.50, OTH rest")
        self.assertEqual([a['amount_nzd'] for a in result], [-30.0, -45.5, -24.5])
        self.assertEqual([a['category'] for a in result], ['Eat Out', 'Food', 'Other'])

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

    def test_allocation_must_belong_to_exactly_one_parent(self):
        setup_database(self.path)
        conn = sqlite3.connect(self.path)
        conn.execute("INSERT INTO transactions (source, row_hash, amount_nzd, transaction_date) VALUES ('WISE', 'h', -1, '2026-04-01')")
        conn.execute("INSERT INTO shared_expenses (expense_date, description, total_cost_nzd, paid_by, my_share_nzd) VALUES ('2026-04-01', 'x', 2, 'me', 1)")
        insert = ("INSERT INTO allocations (transaction_id, shared_expense_id, category, amount_nzd, effective_date) "
                  "VALUES (?, ?, 'Food', -1, '2026-04-01')")
        for args in [(None, None), (1, 1)]:
            with self.subTest(args=args), self.assertRaises(sqlite3.IntegrityError):
                conn.execute(insert, args)
        conn.execute(insert, (1, None))
        conn.execute(insert, (None, 1))
        conn.close()

    def test_wise_out_amount_includes_source_fee(self):
        row = {'direction': 'OUT', 'status': 'COMPLETED', 'wise_id': 'TRANSFER-1', 'created_on': '2026-04-03 13:07:47',
               'source_amount_after_fees': 88.02, 'source_fee_amount': 0.88, 'source_fee_currency': 'NZD',
               'source_currency': 'NZD', 'target_currency': 'NPR', 'target_name': 'Sam', 'source_name': 'Me',
               'reference': None, 'row_hash': 'h'}
        data = WiseTransformer().transform_row(pd.Series(row))
        self.assertAlmostEqual(data['amount_nzd'], -88.90)
        row['source_fee_amount'] = float('nan')
        self.assertAlmostEqual(WiseTransformer().transform_row(pd.Series(row))['amount_nzd'], -88.02)

    def test_unprocessed_rows_are_returned_earliest_date_first(self):
        setup_database(self.path)
        conn = sqlite3.connect(self.path)
        for row_hash, date in [('a', '02/12/2026'), ('b', '25/11/2026'), ('c', '01/12/2026'), ('d', '30/10/2026')]:
            conn.execute("INSERT INTO raw_anz_debit (row_hash, date) VALUES (?, ?)", (row_hash, date))
        rows = ANZDebitTransformer().get_unprocessed_rows(conn)
        self.assertEqual(rows['row_hash'].tolist(), ['d', 'b', 'c', 'a'])
        self.assertTrue(ANZCreditTransformer().get_unprocessed_rows(conn).empty)
        conn.close()

    def test_shared_category_on_bank_transaction_is_excluded_from_spend(self):
        setup_database(self.path)
        conn = sqlite3.connect(self.path)
        data = {
            'source': 'ANZ_DEBIT', 'row_hash': 'h', 'amount_nzd': -100.0,
            'transaction_date': '2026-04-02', 'description': 'x', 'raw_json': '{}',
            'allocations': parse("SHR - group dinner"),
        }
        ANZDebitTransformer().insert_into_unified(conn, data)
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM allocations").fetchone()[0], 1)
        self.assertIsNone(conn.execute("SELECT SUM(amount_nzd) FROM v_spend").fetchone()[0])
        conn.close()

    def test_add_shared_expense_records_expense_and_own_share(self):
        setup_database(self.path)
        conn = sqlite3.connect(self.path)
        expense = {
            'expense_date': '2026-04-02', 'description': 'Dinner', 'platform': 'App', 'total_cost': 100.0,
            'paid_by': 'me', 'my_share': 40.0, 'participants': 'Sam', 'note': None,
        }
        add_shared_expense(conn, expense, "EO 25, F rest")
        rows = conn.execute("SELECT shared_expense_id, category, amount_nzd, transaction_id FROM allocations ORDER BY id").fetchall()
        self.assertEqual(rows, [(1, 'Eat Out', -25.0, None), (1, 'Food', -15.0, None)])
        self.assertEqual(conn.execute("SELECT SUM(amount_nzd), MIN(description) FROM v_spend").fetchone(), (-40.0, 'Dinner'))
        conn.close()

    def test_add_shared_expense_rejects_invalid_entries(self):
        setup_database(self.path)
        conn = sqlite3.connect(self.path)
        expense = {
            'expense_date': '2026-04-02', 'description': 'Dinner', 'platform': None, 'total_cost': 100.0,
            'paid_by': 'me', 'my_share': 40.0, 'participants': None, 'note': None,
        }
        for share, text in [(40.0, "SHR"), (40.0, "EO 30"), (150.0, "EO rest"), (0.0, "EO rest")]:
            with self.subTest(share=share, text=text), self.assertRaises(ValueError):
                add_shared_expense(conn, {**expense, 'my_share': share}, text)
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM shared_expenses").fetchone()[0], 0)
        conn.close()



if __name__ == '__main__':
    unittest.main()
