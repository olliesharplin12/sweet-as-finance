import re
import sqlite3
import json
from sys import prefix
import pandas as pd
from datetime import datetime
from abc import ABC, abstractmethod

from ..database.database import DATABASE_FULL_PATH
from ..util.util import display_currency, print_categories, is_valid_date, get_conversion_rate


CATEGORIES = {
    # Daily living
    "R": "Rent",
    "F": "Food",
    "EO": "Eat Out",
    "EX": "Exercise",
    "TP": "Transport",
    "ACT": "Activity",
    "P": "Party",
    "H": "Health",
    "N": "Needs",
    # Wants and travel
    "W": "Wants",
    "TRV": "Travel",
    "ACC": "Accomodation",
    # Earnings & Transfers
    "INC": "Income",
    "INV": "Investing",
    "TRF": "Transfer",
    # Ignore / Uncategorized
    "OTH": "Other"
}

class BaseTransformer(ABC):
    def __init__(self, raw_table_name):
        self.raw_table_name = raw_table_name

    def get_unprocessed_rows(self, conn):
        """Finds rows in the raw table that aren't in the unified transactions table yet."""
        query = f"""
            SELECT r.* FROM {self.raw_table_name} r
            LEFT JOIN transactions t ON r.row_hash = t.row_hash
            WHERE t.row_hash IS NULL
        """
        return pd.read_sql_query(query, conn)

    @abstractmethod
    def transform_row(self, row):
        """Each transaction class must implement its own mapping logic."""
        pass

    def run(self):
        conn = sqlite3.connect(DATABASE_FULL_PATH)
        df = self.get_unprocessed_rows(conn)
        
        if df.empty:
            print(f"\nNo new rows to process for {self.raw_table_name}.")
            return

        print(f"\nTransforming {len(df)} rows from {self.raw_table_name}...\n")

        print_categories(CATEGORIES)
        
        processed_data_indexes = dict()
        index = 0
        rows = [row for _, row in df.iterrows()]
        while index < len(rows):
            row = rows[index]
            data = self.transform_row(row)

            return_code, data = self.get_metadata(data)
            if return_code == "QUIT":
                return return_code
            elif return_code == "SAVE":
                break
            elif return_code == "NEXT":
                index += 1
                continue
            elif return_code == "BACK":
                index = max(0, index - 1)
                continue
            
            processed_data_indexes[str(index)] = data
            index += 1

        for index, data in processed_data_indexes.items():
            self.insert_into_unified(conn, data)
        
        conn.commit()
        conn.close()
        return return_code
    
    def get_metadata(self, data):
        print(f"\n{data['transaction_date']} {display_currency(data['amount_nzd'])} | {data['description']} | Enter category and effective date (opt): [\"H\" or \"H 26/04/2026\"]")
            
        return_code = None
        while True:
            user_input = input().strip()
            if user_input.lower() in ["quit", "save", "next", "back"]:
                return user_input.upper(), None

            try:
                parts = [p.strip() for p in user_input.split(' ')]
                if len(parts) < 1 or parts[0].upper() not in CATEGORIES:
                    raise ValueError("Please enter either just a category (e.g. \"H\") or a category followed by an effective date (e.g. \"H 26/04/2026\").")
    
                data['category'] = CATEGORIES[parts[0].upper()]

                if len(parts) >= 2 and parts[1].lower() != "-":
                    if is_valid_date(parts[1]):
                        data['effective_date'] = datetime.strptime(parts[1], '%d/%m/%Y').strftime('%Y-%m-%d')
                    else:
                        raise ValueError("Please enter a valid date in the format DD/MM/YYYY.")
                else:
                    data['effective_date'] = data['transaction_date']
                
                if len(parts) >= 3:
                    data['custom_note'] = " ".join(parts[2:])
                break
            except Exception as e:
                print(f"Invalid input: {e}")
        
        return return_code, data


    def insert_into_unified(self, conn, data):
        cursor = conn.cursor()
        columns = ', '.join(data.keys())
        placeholders = ', '.join(['?'] * len(data))
        sql = f"INSERT INTO transactions ({columns}) VALUES ({placeholders})"
        cursor.execute(sql, list(data.values()))

# --- Concrete Implementations ---

class ANZDebitTransformer(BaseTransformer):
    def __init__(self):
        super().__init__("raw_anz_debit")

    def generate_description(self, row):
        direction = "to" if row['amount'] < 0 else "from"
        info = [item for item in [row['particulars'], row['code'], row['reference']] if item]

        if row['type'] == 'Transfer':
            # Only particulars from info fields is useful
            return f"{row['type']} {direction} {row['details']} - [{row['particulars']}]"

        if row['type'] in ['Visa Purchase']:
            # We ignore the card digits in detail, only code is useful
            return f"{row['type']} {direction} {row['code']}"

        # Default
        return f"{row['type']} {direction} {row['details']} - {info}"

    def transform_row(self, row):
        # ANZ Date: 02/04/2026 -> 2026-04-02
        transaction_date = datetime.strptime(row['date'], '%d/%m/%Y').strftime('%Y-%m-%d')

        description = self.generate_description(row)
        
        return {
            'source': 'ANZ_DEBIT',
            'row_hash': row['row_hash'],
            'amount_nzd': row['amount'],
            'transaction_date': transaction_date,
            'description': description,
            'raw_json': json.dumps(row.to_dict())
        }

class ANZCreditTransformer(BaseTransformer):
    def __init__(self):
        super().__init__("raw_anz_credit")

    def transform_row(self, row):
        # ANZ Credit Date: 25/03/2026 -> 2026-03-25
        transaction_date = datetime.strptime(row['transaction_date'], '%d/%m/%Y').strftime('%Y-%m-%d')

        # Credit card 'Amount' is usually positive for spending
        # The type field indicates D = Debit (Expense), C = Credit (Refund)
        normalized_amount = -abs(row['amount']) if row['type'] == 'D' else abs(row['amount'])

        prefix = "Payment to" if row['type'] == 'D' else "Credit from"
        suffix = ""
        if row['foreign_currency_amount']:
            # Parses original currency
            suffix = f" - {row['foreign_currency_amount'].split(' ')[0]}"
        description = f"{prefix} {row['details']}{suffix}"

        return {
            'source': 'ANZ_CREDIT',
            'row_hash': row['row_hash'],
            'amount_nzd': normalized_amount,
            'transaction_date': transaction_date,
            'description': description,
            'raw_json': json.dumps(row.to_dict())
        }

class WiseTransformer(BaseTransformer):
    def __init__(self):
        super().__init__("raw_wise")

    def transform_row(self, row):
        # Wise Date: 2026-04-03 13:07:47 -> 2026-04-03
        # This will give UTC date, which is fine for now
        transaction_date = datetime.strptime(row['created_on'], '%Y-%m-%d %H:%M:%S').strftime('%Y-%m-%d')

        # Build description
        transaction_type = row['wise_id'].split('-')[0]
        status = f" {row['status']}" if row['status'] != "COMPLETED" else ""
        prefix = f"{transaction_type}{status}"

        info = [item for item in [row['reference'], f"{row['source_currency']} -> {row['target_currency']}"] if item]

        if row['direction'] == 'OUT':
            description = f"{prefix} to {row['target_name']} - {info}"
        elif row['direction'] == 'IN':
            description = f"{prefix} from {row['source_name']} - {info}"
        elif row['direction'] == 'NEUTRAL':
            description = f"{prefix} fee - {info}"
        else:
            raise ValueError(f"Unconsidered Wise direction: {row['direction']}")
        
        # Calculate amount in NZD
        if row['status'] == 'REFUNDED':
            # As far as I can tell, refunded|out transactions mean
            # money has gone out and come back in the same transaction
            if row['direction'] == 'OUT':
                amount_nzd = 0
            else:
                raise ValueError(f"Unconsidered Wise status: {row['status']} - {row['direction']}")
        # Spending from NZD currency
        elif row['direction'] == 'OUT' and row['source_currency'] == 'NZD':
            amount_nzd = -float(row['source_amount_after_fees'])
        # Receiving into NZD currency
        elif row['direction'] == 'IN' and row['target_currency'] == 'NZD':
            amount_nzd = float(row['target_amount_after_fees'])
        # Spending from non-NZD currency
        elif row['direction'] == 'OUT':
            conversion_rate = get_conversion_rate(row['source_currency'], 'NZD', transaction_date)
            amount_nzd = -float(row['source_amount_after_fees']) * conversion_rate
        # Receiving into non-NZD currency
        elif row['direction'] == 'IN':
            conversion_rate = get_conversion_rate(row['target_currency'], 'NZD', transaction_date)
            amount_nzd = float(row['target_amount_after_fees']) * conversion_rate
        # Fee for converting between currencies within Wise
        elif row['direction'] == 'NEUTRAL':
            conversion_rate = 1
            if row['source_fee_currency'] != 'NZD':
                conversion_rate = get_conversion_rate(row['source_fee_currency'], 'NZD', transaction_date)
            amount_nzd = -float(row['source_fee_amount']) * conversion_rate
        else:
            raise ValueError(f"Unconsidered Wise direction: {row['direction']}")

        return {
            'source': 'WISE',
            'row_hash': row['row_hash'],
            'amount_nzd': amount_nzd,
            'transaction_date': transaction_date,
            'description': description,
            'raw_json': json.dumps(row.to_dict())
        }

def run_all_transformations():
    transformers = [
        ANZDebitTransformer(),
        ANZCreditTransformer(),
        WiseTransformer()
    ]
    for t in transformers:
        return_code = t.run()
        if return_code == "QUIT":
            break

if __name__ == "__main__":
    run_all_transformations()
