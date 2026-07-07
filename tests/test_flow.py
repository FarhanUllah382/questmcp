"""
Tests focus heavily on the authorization layer, since that's the part of
this project meant to demonstrate "think carefully about safety and
authorization, not just feature velocity."
"""

import importlib

import pytest


@pytest.fixture()
def app():
    """Fresh module state per test (server.py holds module-level store)."""
    import app.server as server_module
    importlib.reload(server_module)
    return server_module


def _base_delegation(app, scopes=None, cap=5000):
    scopes = scopes or ["quest:post", "quest:assign", "payment:release"]
    d = app.create_delegation(
        principal_id="user_1", agent_id="agent_1", scopes=scopes, spend_cap_cents=cap
    )
    assert d["ok"]
    return d["delegation"]["delegation_id"]


def test_happy_path(app):
    delegation_id = _base_delegation(app)
    q = app.post_quest(
        delegation_id, "agent_1", "Assemble desk", "Ikea desk needs assembly",
        "Singapore", ["furniture assembly"], 2000,
    )
    assert q["ok"] and q["status"] == "open"

    matches = app.find_heroes(q["quest_id"], top_k=1)
    assert matches["ok"] and len(matches["matches"]) == 1
    hero_id = matches["matches"][0]["hero_id"]

    a = app.assign_hero(delegation_id, "agent_1", q["quest_id"], hero_id)
    assert a["ok"] and a["status"] == "assigned"

    s = app.submit_deliverable(q["quest_id"], hero_id, "Done, desk assembled.")
    assert s["ok"] and s["status"] == "submitted"

    p = app.release_payment(delegation_id, "agent_1", q["quest_id"])
    assert p["ok"] and p["status"] == "completed" and p["paid_cents"] == 2000


def test_cannot_pay_before_submission(app):
    delegation_id = _base_delegation(app)
    q = app.post_quest(delegation_id, "agent_1", "T", "D", "Singapore", ["plumbing"], 1000)
    hero_id = app.find_heroes(q["quest_id"], top_k=1)["matches"][0]["hero_id"]
    app.assign_hero(delegation_id, "agent_1", q["quest_id"], hero_id)

    p = app.release_payment(delegation_id, "agent_1", q["quest_id"])
    assert not p["ok"]
    assert "submitted" in p["error"]


def test_double_payment_rejected(app):
    delegation_id = _base_delegation(app)
    q = app.post_quest(delegation_id, "agent_1", "T", "D", "Singapore", ["plumbing"], 1000)
    hero_id = app.find_heroes(q["quest_id"], top_k=1)["matches"][0]["hero_id"]
    app.assign_hero(delegation_id, "agent_1", q["quest_id"], hero_id)
    app.submit_deliverable(q["quest_id"], hero_id, "done")
    first = app.release_payment(delegation_id, "agent_1", q["quest_id"])
    second = app.release_payment(delegation_id, "agent_1", q["quest_id"])
    assert first["ok"] is True
    assert second["ok"] is False


def test_spend_cap_enforced(app):
    delegation_id = _base_delegation(app, cap=500)
    q = app.post_quest(delegation_id, "agent_1", "T", "D", "Singapore", ["plumbing"], 400)
    # budget under cap is fine, but let's force a case where cap is exceeded
    q2 = app.post_quest(delegation_id, "agent_1", "T2", "D2", "Singapore", ["plumbing"], 999)
    assert q["ok"] is True
    assert q2["ok"] is False
    assert "spend cap" in q2["error"]


def test_missing_scope_rejected(app):
    delegation_id = _base_delegation(app, scopes=["quest:post"])  # no payment:release
    q = app.post_quest(delegation_id, "agent_1", "T", "D", "Singapore", ["plumbing"], 100)
    hero_id = app.find_heroes(q["quest_id"], top_k=1)["matches"][0]["hero_id"]

    # assign_hero requires quest:assign, which this delegation lacks
    a = app.assign_hero(delegation_id, "agent_1", q["quest_id"], hero_id)
    assert not a["ok"]
    assert "does not grant scope" in a["error"]


def test_revoked_delegation_rejected(app):
    delegation_id = _base_delegation(app)
    app.revoke_delegation(delegation_id, "user_1")
    q = app.post_quest(delegation_id, "agent_1", "T", "D", "Singapore", ["plumbing"], 100)
    assert not q["ok"]
    assert "revoked" in q["error"]


def test_tampered_delegation_rejected(app):
    delegation_id = _base_delegation(app)
    d = app.delegations.get(delegation_id)
    d.spend_cap_cents = 999999999  # tamper with the object directly
    # signature no longer matches the payload it was signed over
    q = app.post_quest(delegation_id, "agent_1", "T", "D", "Singapore", ["plumbing"], 500000)
    assert not q["ok"]
    assert "signature invalid" in q["error"]


def test_audit_log_records_denied_attempts(app):
    delegation_id = _base_delegation(app, scopes=["quest:post"])
    q = app.post_quest(delegation_id, "agent_1", "T", "D", "Singapore", ["plumbing"], 100)
    hero_id = app.find_heroes(q["quest_id"], top_k=1)["matches"][0]["hero_id"]
    app.assign_hero(delegation_id, "agent_1", q["quest_id"], hero_id)  # will fail, no scope

    log = app.get_audit_log(q["quest_id"])
    denied = [e for e in log["entries"] if not e["allowed"]]
    assert len(denied) >= 1
