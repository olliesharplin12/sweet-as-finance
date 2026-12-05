import re
from datetime import datetime
from decimal import Decimal

from .categories import NOTE_REQUIRED_CATEGORIES
from .util import is_valid_date

AMOUNT_RE = re.compile(r'^\d+(\.\d{1,2})?$')
TOLERANCE = Decimal('0.005')

USAGE = (
    "Single category: \"H\", \"H 26/04/2026\", \"H - some note\", \"H 26/04/2026 some note\". "
    "Split across categories: \"EO 30, F 45.50, H rest\" "
    "(each part is CATEGORY AMOUNT [DATE or -] [note]; \"rest\" takes the remainder)."
)


def _is_amount_token(token):
    return token.lower() == 'rest' or bool(AMOUNT_RE.match(token))


def _parse_date(token, default_date):
    if token == '-':
        return default_date
    if not is_valid_date(token):
        raise ValueError("Please enter a valid date in the format DD/MM/YYYY (or - for the transaction date).")
    return datetime.strptime(token, '%d/%m/%Y').strftime('%Y-%m-%d')


def _parse_part(part, categories, default_date, is_split):
    tokens = part.split()
    if not tokens or tokens[0].upper() not in categories:
        raise ValueError(f"Unknown or missing category in \"{part.strip()}\". {USAGE}")

    category = categories[tokens[0].upper()]
    amount = None
    rest = tokens[1:]

    if is_split:
        if not rest or not _is_amount_token(rest[0]):
            raise ValueError(f"Expected an amount (e.g. 30 or 12.50) or \"rest\" after \"{tokens[0]}\".")
        amount = None if rest[0].lower() == 'rest' else Decimal(rest[0])
        rest = rest[1:]

    effective_date = _parse_date(rest[0], default_date) if rest else default_date
    note = " ".join(rest[1:]) or None
    return {'category': category, 'amount': amount, 'effective_date': effective_date, 'note': note}


def parse_allocation_input(text, total, transaction_date, categories):
    """Turn a line of user input into allocations that sum to `total`.

    Amounts in the input are entered as positive values; the returned
    `amount_nzd` values carry the same sign as `total`.
    Returns a list of dicts: category, amount_nzd, effective_date, note.
    """
    text = text.strip()
    if not text:
        raise ValueError(USAGE)

    first_tokens = text.split(',')[0].split()
    is_split = len(first_tokens) >= 2 and _is_amount_token(first_tokens[1])

    segments = text.split(',') if is_split else [text]
    parts = [_parse_part(s, categories, transaction_date, is_split) for s in segments]

    for part in parts:
        if part['category'] in NOTE_REQUIRED_CATEGORIES and not part['note']:
            raise ValueError(
                f"A note is required for {part['category']}. Add it after the date, using - for the transaction date "
                f"(e.g. \"H - bought socks\" or \"H 30 - bought socks, F rest\")."
            )
    total_abs = abs(Decimal(str(total)))
    sign = -1 if total < 0 else 1

    if is_split:
        rest_parts = [p for p in parts if p['amount'] is None]
        if len(rest_parts) > 1:
            raise ValueError("Only one part can use \"rest\".")
        explicit = sum((p['amount'] for p in parts if p['amount'] is not None), Decimal(0))

        if rest_parts:
            remainder = total_abs - explicit
            if remainder < -TOLERANCE:
                raise ValueError(f"Amounts exceed the transaction total of {total_abs}.")
            rest_parts[0]['amount'] = max(remainder, Decimal(0))
        elif abs(total_abs - explicit) > TOLERANCE:
            raise ValueError(f"Amounts add up to {explicit} but the transaction total is {total_abs}. Use \"rest\" for the remainder.")
        else:
            # Absorb any sub-cent difference (e.g. converted Wise amounts) in the last part
            parts[-1]['amount'] = total_abs - sum((p['amount'] for p in parts[:-1]), Decimal(0))
    else:
        parts[0]['amount'] = total_abs

    return [
        {
            'category': p['category'],
            'amount_nzd': float(sign * p['amount']),
            'effective_date': p['effective_date'],
            'note': p['note'],
        }
        for p in parts
    ]
