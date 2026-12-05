import sqlite3
import os

PATH_TO_DATABASE = "C:\\Users\\Oliver.Sharplin\\OneDrive\\Documents\\Money Stuff\\Sweet as Finance"
DATABASE_NAME = "sweet_as_finance.db"
DATABASE_FULL_PATH = os.path.join(PATH_TO_DATABASE, DATABASE_NAME)

def setup_database(db_path=DATABASE_FULL_PATH):
    # Connect to the SQLite database (it will be created if it doesn't exist)
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()

    # 1. RAW TABLE: ANZ DEBIT
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS raw_anz_debit (
            row_hash TEXT PRIMARY KEY,
            type TEXT,
            details TEXT,
            particulars TEXT,
            code TEXT,
            reference TEXT,
            amount REAL,
            date TEXT,
            foreign_currency_amount TEXT,
            conversion_charge TEXT,
            ingested_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')

    # 2. RAW TABLE: ANZ CREDIT
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS raw_anz_credit (
            row_hash TEXT PRIMARY KEY,
            card TEXT,
            type TEXT,
            amount REAL,
            details TEXT,
            transaction_date TEXT,
            processed_date TEXT,
            foreign_currency_amount TEXT,
            conversion_charge TEXT,
            ingested_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')

    # 3. RAW TABLE: WISE
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS raw_wise (
            row_hash TEXT PRIMARY KEY,
            wise_id TEXT,
            status TEXT,
            direction TEXT,
            created_on TEXT,
            finished_on TEXT,
            source_fee_amount REAL,
            source_fee_currency TEXT,
            target_fee_amount REAL,
            target_fee_currency TEXT,
            source_name TEXT,
            source_amount_after_fees REAL,
            source_currency TEXT,
            target_name TEXT,
            target_amount_after_fees REAL,
            target_currency TEXT,
            exchange_rate REAL,
            reference TEXT,
            batch TEXT,
            created_by TEXT,
            category TEXT,
            note TEXT,
            ingested_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')

    # 4. THE UNIFIED TABLE (The "Silver" Layer for Analysis)
    # This is the table you will actually query for your reports.
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS transactions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            source TEXT,                   -- 'ANZ_DEBIT', 'ANZ_CREDIT', 'WISE'
            row_hash TEXT,
            amount_nzd REAL,               -- Everything normalized to NZD
            transaction_date DATE,         -- When the bank says it happened
            description TEXT,              -- Normalized/Cleaned description
            raw_json TEXT,                 -- The original CSV row for ultimate flexibility
            processed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')

    # 5. ALLOCATIONS: what a payment was actually for. A transaction can be split
    # across several categories; amounts of a transaction's allocations sum to its amount.
    # Rows not backed by a bank transaction (e.g. manual Splitwise entries) have a NULL transaction_id.
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS allocations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            transaction_id INTEGER REFERENCES transactions(id),
            splitwise_expense_id INTEGER,  -- Reserved for manual Splitwise entries
            origin TEXT NOT NULL DEFAULT 'bank',  -- 'bank' | 'splitwise'
            kind TEXT NOT NULL DEFAULT 'own',     -- 'own' | 'receivable' | 'settlement'
            category TEXT NOT NULL,
            amount_nzd REAL NOT NULL,      -- Signed, same sign as the parent transaction
            effective_date DATE NOT NULL,  -- Your "Date of Use" (for accrual)
            note TEXT
        )
    ''')
    cursor.execute('CREATE INDEX IF NOT EXISTS ix_allocations_transaction_id ON allocations(transaction_id)')
    cursor.execute('CREATE INDEX IF NOT EXISTS ix_allocations_effective_date ON allocations(effective_date)')
    cursor.execute('CREATE INDEX IF NOT EXISTS ix_allocations_category ON allocations(category)')

    cursor.execute('''
        CREATE VIEW IF NOT EXISTS v_spend AS
        SELECT a.*, t.source, t.description, t.transaction_date
        FROM allocations a
        LEFT JOIN transactions t ON t.id = a.transaction_id
        WHERE a.kind = 'own'
    ''')

    conn.commit()
    print(f"Database '{DATABASE_NAME}' initialized with Raw and Unified tables.")
    conn.close()

if __name__ == "__main__":
    setup_database()
