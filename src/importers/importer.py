import collections
import pandas as pd
import hashlib
import sqlite3
import os
import sys

from ..database.database import DATABASE_FULL_PATH


# WARNING: Changing the hash fields may cause previously ingested rows
# to be treated as new rows on the next import, leading to duplicates.
ANZ_DEBIT_COLUMN_MAPPING = {
    'Type': { 'field': 'type', 'in_hash': True },
    'Details': { 'field': 'details', 'in_hash': True },
    'Particulars': { 'field': 'particulars', 'in_hash': True },
    'Code': { 'field': 'code', 'in_hash': True },
    'Reference': { 'field': 'reference', 'in_hash': True },
    'Amount': { 'field': 'amount', 'in_hash': True },
    'Date': { 'field': 'date', 'in_hash': True },
    'ForeignCurrencyAmount': { 'field': 'foreign_currency_amount', 'in_hash': True },
    'ConversionCharge': { 'field': 'conversion_charge', 'in_hash': False },
}

ANZ_CREDIT_COLUMN_MAPPING = {
    'Card': { 'field': 'card', 'in_hash': True },
    'Type': { 'field': 'type', 'in_hash': True },
    'Amount': { 'field': 'amount', 'in_hash': True },
    'Details': { 'field': 'details', 'in_hash': True },
    'TransactionDate': { 'field': 'transaction_date', 'in_hash': True },
    'ProcessedDate': { 'field': 'processed_date', 'in_hash': False },
    'ForeignCurrencyAmount': { 'field': 'foreign_currency_amount', 'in_hash': True },
    'ConversionCharge': { 'field': 'conversion_charge', 'in_hash': False },
}

WISE_COLUMN_MAPPING = {
    'ID': { 'field': 'wise_id', 'in_hash': True },
    'Status': { 'field': 'status', 'in_hash': False },
    'Direction': { 'field': 'direction', 'in_hash': False },
    'Created on': { 'field': 'created_on', 'in_hash': False },
    'Finished on': { 'field': 'finished_on', 'in_hash': False },
    'Source fee amount': { 'field': 'source_fee_amount', 'in_hash': False },
    'Source fee currency': { 'field': 'source_fee_currency', 'in_hash': False },
    'Target fee amount': { 'field': 'target_fee_amount', 'in_hash': False },
    'Target fee currency': { 'field': 'target_fee_currency', 'in_hash': False },
    'Source name': { 'field': 'source_name', 'in_hash': False },
    'Source amount (after fees)': { 'field': 'source_amount_after_fees', 'in_hash': False },
    'Source currency': { 'field': 'source_currency', 'in_hash': False },
    'Target name': { 'field': 'target_name', 'in_hash': False },
    'Target amount (after fees)': { 'field': 'target_amount_after_fees', 'in_hash': False },
    'Target currency': { 'field': 'target_currency', 'in_hash': False },
    'Exchange rate': { 'field': 'exchange_rate', 'in_hash': False },
    'Reference': { 'field': 'reference', 'in_hash': False },
    'Batch': { 'field': 'batch', 'in_hash': False },
    'Created by': { 'field': 'created_by', 'in_hash': False },
    'Category': { 'field': 'category', 'in_hash': False },
    'Note': { 'field': 'note', 'in_hash': False },
}

MAPPING_REGISTRY = {
    "raw_anz_debit":  ANZ_DEBIT_COLUMN_MAPPING,
    "raw_anz_credit": ANZ_CREDIT_COLUMN_MAPPING,
    "raw_wise":       WISE_COLUMN_MAPPING,
}

def detect_mapping(headers):
    header_set = set(headers)
    for table_name, mapping in MAPPING_REGISTRY.items():
        if set(mapping.keys()) == header_set:
            return table_name, mapping
    raise ValueError(f"No matching mapping found for headers: {list(headers)}")

def extract_rename_dict(mapping):
    return { src: meta['field'] for src, meta in mapping.items() }

def extract_hash_columns(mapping):
    return [meta['field'] for meta in mapping.values() if meta.get('in_hash')]

def generate_row_hash(row_series, hash_columns, occurrence_index):
    subset = row_series[hash_columns]
    # We include the occurrence_index in the string to ensure the 
    # second identical transaction gets a different hash than the first.
    combined_string = "|".join(subset.fillna('').astype(str).values) + f"|idx_{occurrence_index}"
    return hashlib.sha256(combined_string.encode()).hexdigest()

def process_csv(file_path, mapping, table_name):
    df = pd.read_csv(file_path)

    df = df.rename(columns=extract_rename_dict(mapping))
    hash_columns = extract_hash_columns(mapping)

    # This dictionary keeps track of how many times a set of transaction details
    # has appeared in this specific file processing run.
    counts = collections.Counter()
    row_hashes = []

    for _, row in df.iterrows():
        # If there are duplicate transactions in the export file ensure they are all saved using an index
        row_content_key = "|".join(row[hash_columns].fillna('').astype(str).values)
        occurrence = counts[row_content_key]
        
        # Generate the hash using that index
        new_hash = generate_row_hash(row, hash_columns, occurrence)
        row_hashes.append(new_hash)
        
        # Increment the index
        counts[row_content_key] += 1

    df['row_hash'] = row_hashes
    
    conn = sqlite3.connect(DATABASE_FULL_PATH)
    df.to_sql(f'{table_name}_temp', conn, if_exists='replace', index=False)
    
    # SQL to move from temp to raw_wise ignoring duplicates
    cursor = conn.cursor()
    temp_table_columns = ", ".join(df.columns)
    cursor.execute(f"""
        INSERT OR IGNORE INTO {table_name} ({temp_table_columns})
        SELECT {temp_table_columns} FROM {table_name}_temp
    """)
    rows = cursor.rowcount
    cursor.execute(f"DROP TABLE {table_name}_temp")
    conn.commit()
    conn.close()
    print(f"Successfully ingested {rows} new rows into {table_name}.")


def import_file(file_path):
    """Auto-detect the CSV type from its headers and ingest into the correct table."""
    if not os.path.exists(file_path):
        print(f"Error: File not found at {file_path}")
        return
    headers = pd.read_csv(file_path, nrows=0).columns.tolist()
    table_name, mapping = detect_mapping(headers)
    print(f"Detected file type: {table_name}")
    process_csv(file_path, mapping, table_name)

if __name__ == "__main__":
    args = sys.argv[1:]
    file_path = args[0] if len(args) > 0 else None
    if len(args) > 0:
        file_path = args[0]
        import_file(file_path)
    else:
        print("No file path provided. Please run the script with a CSV file path as an argument.")
