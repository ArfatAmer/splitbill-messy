import os

from fastapi.testclient import TestClient

from app.main import create_app


def make_client(tmp_path, monkeypatch):
    monkeypatch.setenv("SPLITBILL_DB", os.path.join(tmp_path, "contract.db"))
    return TestClient(create_app())


def create_group(client, name="Dinner", participants=None):
    if participants is None:
        participants = ["Dev", "Rhea", "Asha"]
    response = client.post(
        "/groups",
        json={"name": name, "participants": participants},
    )
    assert response.status_code == 201
    return response.json()["id"]


def test_split_remainder_goes_to_earliest_participants(tmp_path, monkeypatch):
    client = make_client(tmp_path, monkeypatch)
    group_id = create_group(client)

    response = client.post(
        f"/groups/{group_id}/expenses",
        json={
            "payer": "Asha",
            "amount": "100.00",
            "description": "dinner",
            "participants": ["Dev", "Rhea", "Asha"],
        },
    )

    assert response.status_code == 201
    settlement = client.get(f"/groups/{group_id}/settlement")
    assert settlement.status_code == 200
    assert settlement.json() == {
        "transfers": [
            {"from": "Dev", "to": "Asha", "amount": "34.00"},
            {"from": "Rhea", "to": "Asha", "amount": "33.00"},
        ]
    }


def test_expense_without_participants_uses_group_order(tmp_path, monkeypatch):
    client = make_client(tmp_path, monkeypatch)
    group_id = create_group(client)

    response = client.post(
        f"/groups/{group_id}/expenses",
        json={"payer": "Asha", "amount": "100.00", "description": "dinner"},
    )

    assert response.status_code == 201
    assert response.json()["participants"] == ["Dev", "Rhea", "Asha"]


def test_apostrophe_in_name_is_preserved(tmp_path, monkeypatch):
    client = make_client(tmp_path, monkeypatch)
    group_id = create_group(client, participants=["Asha", "O'Brien"])

    group = client.get(f"/groups/{group_id}")

    assert group.status_code == 200
    assert group.json()["participants"] == ["Asha", "O'Brien"]


def test_missing_group_returns_not_found(tmp_path, monkeypatch):
    client = make_client(tmp_path, monkeypatch)

    settlement = client.get("/groups/999999/settlement")
    expense = client.post(
        "/groups/999999/expenses",
        json={"payer": "Asha", "amount": "10.00", "description": "missing"},
    )

    assert settlement.status_code == 404
    assert expense.status_code == 404


def test_bad_amount_unknown_payer_and_blank_names_are_rejected(tmp_path, monkeypatch):
    client = make_client(tmp_path, monkeypatch)
    group_id = create_group(client)

    bad_amount = client.post(
        f"/groups/{group_id}/expenses",
        json={"payer": "Asha", "amount": "100", "description": "bad"},
    )
    unknown_payer = client.post(
        f"/groups/{group_id}/expenses",
        json={"payer": "Nobody", "amount": "100.00", "description": "bad"},
    )
    blank_group_name = client.post(
        "/groups",
        json={"name": "   ", "participants": ["Asha"]},
    )
    blank_participant = client.post(
        "/groups",
        json={"name": "Dinner", "participants": ["Asha", " "]},
    )

    assert bad_amount.status_code in (400, 422)
    assert unknown_payer.status_code in (400, 422)
    assert blank_group_name.status_code in (400, 422)
    assert blank_participant.status_code in (400, 422)


def test_paying_only_for_self_creates_no_transfer(tmp_path, monkeypatch):
    client = make_client(tmp_path, monkeypatch)
    group_id = create_group(client, participants=["Asha"])

    expense = client.post(
        f"/groups/{group_id}/expenses",
        json={"payer": "Asha", "amount": "25.00", "description": "solo"},
    )
    settlement = client.get(f"/groups/{group_id}/settlement")

    assert expense.status_code == 201
    assert settlement.status_code == 200
    assert settlement.json() == {"transfers": []}
