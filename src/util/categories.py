SHARED_CATEGORY = "Shared Expense"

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
    # Money moved on behalf of shared expenses (paying a group bill, settling up with friends).
    # The real spending is recorded through the shared expenses entry instead.
    "SHR": SHARED_CATEGORY,
    # Ignore / Uncategorized
    "OTH": "Other"
}

# Entering one of these categories requires a note
NOTE_REQUIRED_CATEGORIES = {
    "Wants", "Needs", "Activity", "Health", "Exercise", "Transport", "Travel", "Accomodation", SHARED_CATEGORY,
}
