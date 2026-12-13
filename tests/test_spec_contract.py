import os
from decimal import Decimal

from fastapi.testclient import TestClient

from app import config
from app.currency_utils import (
    as_money,
    cents_to_money,
    parse_rupees,
    round_rupees,
    rupees_to_cents,
    to_float,
)
from app.main import create_app
from app.models import expense_payload, group_payload, transfer_payload
from app.notifications import format_summary
from app.routes_expenses import (
    _check_expense,
    _require_amount,
    _require_description,
    _require_participants,
    _require_payer,
)
from app.routes_groups import _require_name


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


def test_config_model_currency_and_payload_helpers(monkeypatch):
    monkeypatch.setenv("SPLITBILL_DB", "custom.db")
    monkeypatch.setenv("SPLITBILL_CURRENCY", "₹")
    monkeypatch.setenv("CURRENCY", "₹")

    assert config.database_path() == "custom.db"
    assert config.currency_label() == "₹"
    assert group_payload(1, "Dinner", ["Asha"]) == {
        "id": 1,
        "name": "Dinner",
        "participants": ["Asha"],
    }
    assert expense_payload(2, "Asha", "10.00", "Cab", ["Asha"])["payer"] == "Asha"
    assert transfer_payload("Dev", "Asha", "10.00") == {
        "from": "Dev",
        "to": "Asha",
        "amount": "10.00",
    }
    assert format_summary("Dinner", []) == "Dinner is settled"
    assert "Dev pays Asha" in format_summary(
        "Dinner",
        [{"from": "Dev", "to": "Asha", "amount": "10.00"}],
    )


def test_currency_helpers_cover_valid_and_invalid_values():
    assert parse_rupees("100.25") == parse_rupees("100.25")
    assert rupees_to_cents("100.25") == 10025
    assert cents_to_money(10025) == "100.25"
    assert to_float("100.25") == 100.25
    assert round_rupees("100.25") == 100.25
    assert round_rupees(100.25) == 100.25
    assert as_money("100.25") == "100.25"
    assert as_money(100.25) == "100.25"

    invalid_values = [None, 100.25, "", "100", "0.00", "-1.00", "100.2"]
    for value in invalid_values:
        try:
            parse_rupees(value)
        except ValueError:
            pass
        else:
            raise AssertionError(f"accepted invalid amount: {value}")

    try:
        as_money(object())
    except ValueError:
        pass
    else:
        raise AssertionError("accepted unsupported money value")


def test_expense_validation_helpers_cover_branches():
    members = ["Asha", "Dev"]

    assert _require_payer({"payer": "Asha"}, members) == "Asha"
    assert _require_amount({"amount": "10.00"}) == "10.00"
    assert _require_description({"description": "Cab"}) == "Cab"
    assert _require_description({}) == ""
    assert _require_participants({}, members) == members
    assert _require_participants({"participants": ["Dev"]}, members) == ["Dev"]

    invalid_cases = [
        lambda: _check_expense(None, members),
        lambda: _require_payer({"payer": ""}, members),
        lambda: _require_payer({"payer": "Nobody"}, members),
        lambda: _require_amount({"amount": "10"}),
        lambda: _require_description({"description": 123}),
        lambda: _require_participants({"participants": []}, members),
        lambda: _require_participants({"participants": ["Nobody"]}, members),
        lambda: _require_participants({"participants": ["Asha", "Asha"]}, members),
    ]
    for invalid_case in invalid_cases:
        try:
            invalid_case()
        except (ValueError, TypeError):
            pass
        else:
            raise AssertionError("validation helper accepted invalid data")


def test_group_validation_and_summary_routes(tmp_path, monkeypatch):
    client = make_client(tmp_path, monkeypatch)

    try:
        _require_name(None)
    except ValueError:
        pass
    else:
        raise AssertionError("group validation accepted no body")

    try:
        _require_name({"name": " ", "participants": ["Asha"]})
    except ValueError:
        pass
    else:
        raise AssertionError("group validation accepted blank name")

    try:
        _require_name({"name": "Dinner", "participants": []})
    except ValueError:
        pass
    else:
        raise AssertionError("group validation accepted no participants")

    try:
        _require_name({"name": "Dinner", "participants": ["Asha", "Asha"]})
    except ValueError:
        pass
    else:
        raise AssertionError("group validation accepted duplicate participants")

    group_id = create_group(client)
    assert client.get(f"/groups/{group_id}").status_code == 200
    assert client.get("/groups/999999").status_code == 404

    client.post(
        f"/groups/{group_id}/expenses",
        json={"payer": "Asha", "amount": "100.00", "description": "Dinner"},
    )
    summary = client.get(f"/groups/{group_id}/summary")
    assert summary.status_code == 200
    assert "Asha" in summary.json()["summary"]
    assert client.get("/groups/999999/summary").status_code == 404


def test_fractional_rupee_settlement(tmp_path, monkeypatch):
    client = make_client(tmp_path, monkeypatch)
    group_id = create_group(client)

    response = client.post(
        f"/groups/{group_id}/expenses",
        json={
            "payer": "Asha",
            "amount": "100.01",
            "description": "dinner",
        },
    )

    assert response.status_code == 201
    settlement = client.get(f"/groups/{group_id}/settlement")
    assert settlement.status_code == 200
    total = sum(
        (Decimal(item["amount"]) for item in settlement.json()["transfers"]),
        Decimal("0"),
    )
    assert total == Decimal("67.01")
