## Design Decisions

#### Transaction Type

> Below description is out of date. Decided to remove field and just use categories.

Transaction type's will be used when forming the groups of transactions upon querying. For example, if someone wants to know all of the expenses they have had over a time period, segregated by categories, then the expense type will be filted on.

Keeping this in mind, the transaction types are as follows:
- EXPENSE: Any spending related transactions
- INCOME: Any income related transactions
- TRANSFER: Any transactions which move money between personal accounts or banks
- OTHER: Any miscellaneous transactions
- IGNORE: Transactions to intentionally ignore


#### Transaction Category




#### Misc

- Wise transactions are in UTC, while ANZ is in NZT.


#### Bugs

- ANZ Debit payment to TransferWise on 23/03/2026 happened twice (as I did it twice IRL). Need to make it so the same import is allowed within the same transaction file.
