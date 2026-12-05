import datetime
import requests


def print_categories(categories):
    print("Available Categories:")
    max_id_len = max([len(id) for id in categories.keys()])
    for id in categories.keys():
        print(f"{id.rjust(max_id_len)}: {categories[id]}")

def is_valid_date(date_string):
    try:
        date = datetime.datetime.strptime(date_string, '%d/%m/%Y')
        return date >= datetime.datetime(2020, 1, 1) and date < datetime.datetime(2050, 1, 1)
    except ValueError:
        return False
    
def display_currency(amount):
    return f"${amount:.2f}" if amount >= 0 else f"-${abs(amount):.2f}"

def get_conversion_rate(source_currency, target_currency, date):
    if source_currency.upper() == target_currency.upper():
        return 1

    # Call the Frankfurter API
    # URL format: https://api.frankfurter.app/YYYY-MM-DD?amount=X&from=USD&to=EUR
    url = f"https://api.frankfurter.app/{date}"
    params = {
        "amount": 1,
        "from": source_currency.upper(),
        "to": target_currency.upper()
    }

    response = requests.get(url, params=params)
    response.raise_for_status() # Check for HTTP errors
    data = response.json()
    
    # The API returns rates in a dictionary: {"amount": 10.0, "base": "USD", "date": "...", "rates": {"EUR": 9.21}}
    return round(data['rates'][target_currency.upper()], 2)
