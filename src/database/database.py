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

    # 5. SHARED EXPENSES: expenses split with other people (via any cost-sharing app), entered manually.
    # Not tied to a bank transaction; your share becomes 'own' allocations (spending).
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS shared_expenses (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            expense_date DATE NOT NULL,
            description TEXT NOT NULL,
            platform TEXT,                 -- App or group the expense is tracked in
            total_cost_nzd REAL NOT NULL,  -- Full cost of the expense
            paid_by TEXT NOT NULL,         -- 'me' or the payer's name
            my_share_nzd REAL NOT NULL,
            participants TEXT,             -- Free text, who the cost was shared with
            note TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')

    # 6. ALLOCATIONS: what a payment was actually for. A bank transaction can be split
    # across several categories; amounts of a transaction's allocations sum to its amount.
    # Allocations belong to exactly one of a bank transaction or a shared expense (enforced by the CHECK).
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS allocations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            transaction_id INTEGER REFERENCES transactions(id),
            shared_expense_id INTEGER REFERENCES shared_expenses(id),
            category TEXT NOT NULL,        -- 'Shared Expense' marks bank money moved for shared expenses (not spending)
            amount_nzd REAL NOT NULL,      -- Signed, negative = spending
            effective_date DATE NOT NULL,  -- Your "Date of Use" (for accrual)
            note TEXT,
            CHECK ((transaction_id IS NULL) <> (shared_expense_id IS NULL))
        )
    ''')
    cursor.execute('CREATE INDEX IF NOT EXISTS ix_allocations_transaction_id ON allocations(transaction_id)')
    cursor.execute('CREATE INDEX IF NOT EXISTS ix_allocations_shared_expense_id ON allocations(shared_expense_id)')
    cursor.execute('CREATE INDEX IF NOT EXISTS ix_allocations_effective_date ON allocations(effective_date)')
    cursor.execute('CREATE INDEX IF NOT EXISTS ix_allocations_category ON allocations(category)')

    # Your actual spending: bank allocations and shared expense shares, excluding money moved for shared expenses
    # (keep the category name in sync with SHARED_CATEGORY in util/categories.py)
    cursor.execute('''
        CREATE VIEW IF NOT EXISTS v_spend AS
        SELECT a.*,
               t.source,
               COALESCE(t.description, s.description) AS description,
               COALESCE(t.transaction_date, s.expense_date) AS transaction_date
        FROM allocations a
        LEFT JOIN transactions t ON t.id = a.transaction_id
        LEFT JOIN shared_expenses s ON s.id = a.shared_expense_id
        WHERE a.category <> 'Shared Expense'
    ''')

    conn.commit()
    print(f"Database '{DATABASE_NAME}' initialized with Raw and Unified tables.")
    conn.close()

if __name__ == "__main__":
    setup_database()
