import sqlite3
from datetime import datetime
from decimal import Decimal

from ..database.database import DATABASE_FULL_PATH
from ..util.allocations import AMOUNT_RE, parse_allocation_input
from ..util.categories import CATEGORIES, SHARED_CATEGORY
from ..util.util import is_valid_date, print_categories


def add_shared_expense(conn, expense, allocation_input):
    """Save a shared expense and your share of it as spending allocations.

    `expense` has: expense_date (YYYY-MM-DD), description, platform, total_cost, paid_by,
    my_share, participants, note. `allocation_input` uses the same syntax as categorising
    a bank transaction and is split across `my_share`, e.g. "EO 20, F rest".
    The caller commits.
    """
    if expense['my_share'] <= 0 or expense['my_share'] > expense['total_cost']:
        raise ValueError("Your share must be above 0 and no more than the total cost.")

    # Spending is negative, matching bank transactions
    allocations = parse_allocation_input(
        allocation_input, -expense['my_share'], expense['expense_date'], CATEGORIES
    )
    if any(a['category'] == SHARED_CATEGORY for a in allocations):
        raise ValueError("Your share of a shared expense must be given a spending category.")

    cursor = conn.cursor()
    cursor.execute(
        """
        INSERT INTO shared_expenses
            (expense_date, description, platform, total_cost_nzd, paid_by, my_share_nzd, participants, note)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            expense['expense_date'], expense['description'], expense['platform'],
            expense['total_cost'], expense['paid_by'], expense['my_share'],
            expense['participants'], expense['note'],
        )
    )
    shared_expense_id = cursor.lastrowid

    cursor.executemany(
        """
        INSERT INTO allocations (shared_expense_id, category, amount_nzd, effective_date, note)
        VALUES (?, ?, ?, ?, ?)
        """,
        [(shared_expense_id, a['category'], a['amount_nzd'], a['effective_date'], a['note']) for a in allocations]
    )
    return shared_expense_id


class Cancelled(Exception):
    pass


def _ask(label, parse=lambda value: value, default=None, required=True):
    """Prompt until `parse` accepts the answer. Typing 'cancel' abandons the entry."""
    suffix = f" [{default}]" if default else ""
    while True:
        answer = input(f"{label}{suffix}: ").strip()
        if answer.lower() == 'cancel':
            raise Cancelled()
        if not answer:
            answer = default or ""
        if not answer:
            if required:
                print("A value is required.")
                continue
            return None
        try:
            return parse(answer)
        except ValueError as e:
            print(f"Invalid input: {e}")


def _parse_date(value):
    if not is_valid_date(value):
        raise ValueError("Please enter a valid date in the format DD/MM/YYYY.")
    return datetime.strptime(value, '%d/%m/%Y').strftime('%Y-%m-%d')


def _parse_amount(value):
    if not AMOUNT_RE.match(value):
        raise ValueError("Please enter a positive amount such as 45 or 45.50.")
    return float(Decimal(value))


def prompt_shared_expense(conn):
    today = datetime.now().strftime('%d/%m/%Y')
    expense = {
        'expense_date': _ask("Date (DD/MM/YYYY)", _parse_date, default=today),
        'description': _ask("Description"),
        'platform': _ask("App or group (optional)", required=False),
        'total_cost': _ask("Total cost", _parse_amount),
        'paid_by': _ask("Paid by (\"me\" or a name)", default="me"),
    }
    expense['my_share'] = _ask("Your share", _parse_amount)
    expense['participants'] = _ask("Shared with (optional)", required=False)
    expense['note'] = _ask("Note (optional)", required=False)

    print(f"\nAssign your share of ${expense['my_share']:.2f} to categories, e.g. \"EO\" or \"EO 20, F rest\":")
    while True:
        allocation_input = _ask("Categories")
        try:
            return add_shared_expense(conn, expense, allocation_input)
        except ValueError as e:
            print(f"Invalid input: {e}")


def run():
    conn = sqlite3.connect(DATABASE_FULL_PATH)
    print_categories(CATEGORIES)
    print("\nType 'cancel' at any prompt to discard the current entry.\n")
    try:
        while True:
            try:
                prompt_shared_expense(conn)
                conn.commit()
                print("Saved.")
            except Cancelled:
                conn.rollback()
                print("Cancelled.")
            if input("\nAdd another? [Y/n]: ").strip().lower() == 'n':
                break
    finally:
        conn.close()


if __name__ == "__main__":
    run()
