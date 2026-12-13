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


def _client(tmp_path, monkeypatch):
    monkeypatch.setenv(
        "SPLITBILL_DB",
        os.path.join(tmp_path, "contract.db"),
    )
    return TestClient(create_app())


def _group(client, participants):
    response = client.post(
        "/groups",
        json={"name": "Contract", "participants": participants},
    )
    assert response.status_code == 201
    return response.json()


def test_missing_and_invalid_requests(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)

    assert client.get("/groups/999/settlement").status_code == 404
    assert client.get("/groups/999/summary").status_code == 404
    assert client.get("/groups/999").status_code == 404
    assert client.post(
        "/groups/999/expenses",
        json={"payer": "Asha", "amount": "10.00", "description": "bill"},
    ).status_code == 404
    assert client.post(
        "/groups",
        json={"name": " ", "participants": ["Asha"]},
    ).status_code in (400, 422)
    assert client.post(
        "/groups",
        json={"name": "Contract", "participants": [" "]},
    ).status_code in (400, 422)

    group = _group(client, ["Asha", "O'Brien"])
    group_id = group["id"]
    assert group["participants"] == ["Asha", "O'Brien"]
    assert client.post(
        f"/groups/{group_id}/expenses",
        json={"payer": "Nobody", "amount": "10.00", "description": "bill"},
    ).status_code in (400, 422)
    assert client.post(
        f"/groups/{group_id}/expenses",
        json={"payer": "Asha", "amount": "10", "description": "bill"},
    ).status_code in (400, 422)


def test_self_expense_summary_and_payloads(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    group = _group(client, ["Asha"])
    group_id = group["id"]
    assert client.get(f"/groups/{group_id}").json()["participants"] == ["Asha"]

    response = client.post(
        f"/groups/{group_id}/expenses",
        json={"payer": "Asha", "amount": "25.00", "description": "self"},
    )
    assert response.status_code == 201
    assert client.get(f"/groups/{group_id}/settlement").json() == {"transfers": []}
    summary = client.get(f"/groups/{group_id}/summary")
    assert summary.status_code == 200
    assert summary.json()["summary"].endswith("is settled")

    assert group_payload(1, "Contract", ["Asha"])["participants"] == ["Asha"]
    assert expense_payload(1, "Asha", "25.00", "self", ["Asha"])[
        "amount"
    ] == "25.00"
    assert transfer_payload("Asha", "Dev", "25.00")["amount"] == "25.00"
    assert format_summary("Contract", []) == "Contract is settled"
    assert "Asha pays" in format_summary(
        "Contract",
        [{"from": "Asha", "to": "Dev", "amount": "25.00"}],
    )


def test_currency_helpers(monkeypatch):
    monkeypatch.setenv("SPLITBILL_DB", "contract.db")
    monkeypatch.setenv("SPLITBILL_CURRENCY", "₹")
    monkeypatch.setenv("CURRENCY", "₹")

    assert config.database_path() == "contract.db"
    assert config.currency_label() == "₹"
    assert parse_rupees("100.25") == Decimal("100.25")
    assert rupees_to_cents("100.25") == 10025
    assert cents_to_money(10025) == "100.25"
    assert to_float("100.25") == 100.25
    assert round_rupees("100.25") == 100.25
    assert round_rupees(100.25) == 100.25
    assert as_money("100.25") == "100.25"
    assert as_money(100.25) == "100.25"

    for value in (None, 100.25, "", "100", "0.00", "-1.00", "100.2"):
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


def test_expense_validation_helpers():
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


def test_group_validation_helpers():
    assert _require_name(
        {"name": "Contract", "participants": ["Asha"]},
    ) == ("Contract", ["Asha"])

    invalid_cases = [
        lambda: _require_name(None),
        lambda: _require_name({"name": " ", "participants": ["Asha"]}),
        lambda: _require_name({"name": "Contract", "participants": []}),
        lambda: _require_name({"name": "Contract", "participants": [123]}),
        lambda: _require_name(
            {"name": "Contract", "participants": ["Asha", "Asha"]},
        ),
    ]
    for invalid_case in invalid_cases:
        try:
            invalid_case()
        except ValueError:
            pass
        else:
            raise AssertionError("group validation accepted invalid data")
