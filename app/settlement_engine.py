from app.currency_utils import cents_to_money, rupees_to_cents


def balances_for(expenses, members):
    balances = {member: 0 for member in members}
    for expense in expenses:
        amount = rupees_to_cents(expense["amount"])
        participants = expense["participants"] or list(members)
        whole_rupees, fraction_cents = divmod(amount, 100)
        base_rupees, remainder = divmod(whole_rupees, len(participants))
        shares = [
            base_rupees * 100 + (100 if index < remainder else 0)
            for index in range(len(participants))
        ]
        remaining_cents = fraction_cents
        for index in range(len(participants)):
            if remaining_cents == 0:
                break
            if len(participants) == 0:
                break
            add = remaining_cents // (len(participants) - index)
            if add == 0:
                add = 1
            shares[index] += add
            remaining_cents -= add
        balances[expense["payer"]] += amount
        for index, person in enumerate(participants):
            share = shares[index]
            balances[person] -= share
    return balances


def settle(expenses, members):
    balances = balances_for(expenses, members)
    debtors = [(-balances[name], name) for name in members if balances[name] < 0]
    creditors = [(balances[name], name) for name in members if balances[name] > 0]
    transfers = []
    i = 0
    j = 0
    while i < len(debtors) and j < len(creditors):
        owed, debtor = debtors[i]
        due, creditor = creditors[j]
        paid = min(owed, due)
        transfers.append(
            {"from": debtor, "to": creditor, "amount": cents_to_money(paid)}
        )
        owed -= paid
        due -= paid
        debtors[i] = (owed, debtor)
        creditors[j] = (due, creditor)
        if owed <= 0:
            i += 1
        if due <= 0:
            j += 1
    return transfers
