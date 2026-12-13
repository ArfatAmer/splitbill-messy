from app.ledger import net_balances
from app.models import transfer_payload


def _money(paise: int) -> str:
    whole, cents = divmod(paise, 100)
    return f"{whole}.{cents:02d}"


def _by_outstanding(
    balances: dict[str, int],
    group: list[str],
    positive: bool,
) -> list[tuple[int, str]]:
    rank = {name: index for index, name in enumerate(group)}
    rows = []
    for name, amount in balances.items():
        if positive and amount > 0:
            rows.append((amount, name))
        if not positive and amount < 0:
            rows.append((-amount, name))
    rows.sort(key=lambda item: rank.get(item[1], len(group)))
    return rows


def settle(
    expenses: list[dict],
    participants: list[str],
) -> list[dict[str, str]]:
    balances = net_balances(expenses)
    debtors = _by_outstanding(balances, participants, positive=False)
    creditors = _by_outstanding(balances, participants, positive=True)
    owed = [amount for amount, _name in debtors]
    due = [amount for amount, _name in creditors]
    transfers: list[dict[str, str]] = []
    debtor_index = 0
    creditor_index = 0
    while debtor_index < len(debtors) and creditor_index < len(creditors):
        paid = min(owed[debtor_index], due[creditor_index])
        transfers.append(
            transfer_payload(
                debtors[debtor_index][1],
                creditors[creditor_index][1],
                _money(paid),
            )
        )
        owed[debtor_index] -= paid
        due[creditor_index] -= paid
        if owed[debtor_index] == 0:
            debtor_index += 1
        if due[creditor_index] == 0:
            creditor_index += 1
    return transfers
