
from __future__ import annotations

from mcp.server.fastmcp import FastMCP

from .delegation import DelegationError, DelegationScope, DelegationStore
from .matching import TfidfBackend
from .models import QuestStatus
from .store import Store

mcp = FastMCP("questmcp")

store = Store()
delegations = DelegationStore()
matcher = TfidfBackend()


# ---------------------------------------------------------------------------
# Delegation lifecycle (normally issued by the human's client app / wallet,
# exposed here as tools so the whole flow is demoable end-to-end)
# ---------------------------------------------------------------------------

@mcp.tool()
def create_delegation(
    principal_id: str,
    agent_id: str,
    scopes: list[str],
    spend_cap_cents: int,
    ttl_seconds: int = 3600,
) -> dict:
    """Issue a signed, scoped, spend-capped delegation letting an agent act
    on a principal's behalf. scopes must be a subset of:
    quest:post, quest:assign, payment:release, quest:cancel"""
    try:
        d = delegations.issue(principal_id, agent_id, scopes, spend_cap_cents, ttl_seconds)
    except DelegationError as e:
        return {"ok": False, "error": str(e)}
    store.log(agent_id, "create_delegation", f"scopes={scopes} cap={spend_cap_cents}", True)
    return {"ok": True, "delegation": d.to_public_dict(), "token": d.as_token()}


@mcp.tool()
def revoke_delegation(delegation_id: str, principal_id: str) -> dict:
    """Immediately revoke a delegation. Only the issuing principal should call this."""
    d = delegations.get(delegation_id)
    if not d or d.principal_id != principal_id:
        return {"ok": False, "error": "Delegation not found for this principal."}
    delegations.revoke(delegation_id)
    store.log(principal_id, "revoke_delegation", delegation_id, True, delegation_id=delegation_id)
    return {"ok": True}


# ---------------------------------------------------------------------------
# Core quest workflow
# ---------------------------------------------------------------------------

@mcp.tool()
def post_quest(
    delegation_id: str,
    agent_id: str,
    title: str,
    description: str,
    location: str,
    required_skills: list[str],
    budget_cents: int,
) -> dict:
    """Agent posts a new quest (task) on behalf of its principal. Requires
    the quest:post scope; does not touch the spend cap yet -- that's
    enforced at payment release time."""
    try:
        d = delegations.check(delegation_id, DelegationScope.QUEST_POST)
    except DelegationError as e:
        store.log(agent_id, "post_quest", str(e), False, delegation_id=delegation_id)
        return {"ok": False, "error": str(e)}

    if budget_cents > d.spend_cap_cents:
        msg = f"Budget {budget_cents}c exceeds delegation spend cap {d.spend_cap_cents}c."
        store.log(agent_id, "post_quest", msg, False, delegation_id=delegation_id)
        return {"ok": False, "error": msg}

    q = store.create_quest(
        principal_id=d.principal_id,
        agent_id=agent_id,
        title=title,
        description=description,
        location=location,
        required_skills=required_skills,
        budget_cents=budget_cents,
    )
    store.log(agent_id, "post_quest", f"quest_id={q.quest_id}", True,
              quest_id=q.quest_id, delegation_id=delegation_id)
    return {"ok": True, "quest_id": q.quest_id, "status": q.status.value}


@mcp.tool()
def find_heroes(quest_id: str, top_k: int = 3) -> dict:
    """Semantic-match a quest to the best available Heroes using an
    embedding-similarity backend. Read-only, no authorization required."""
    q = store.get_quest(quest_id)
    if not q:
        return {"ok": False, "error": "Quest not found."}
    available = [h for h in store.heroes.values()]
    ranked = matcher.rank(q, available)[:top_k]
    return {
        "ok": True,
        "quest_id": quest_id,
        "matches": [
            {
                "hero_id": h.hero_id,
                "name": h.name,
                "skills": h.skills,
                "location": h.location,
                "rating": h.rating,
                "score": score,
            }
            for h, score in ranked
        ],
    }


@mcp.tool()
def assign_hero(delegation_id: str, agent_id: str, quest_id: str, hero_id: str) -> dict:
    """Agent assigns a Hero to a quest. Requires quest:assign scope. Funds
    are conceptually escrowed at this point (not yet spent from the cap)."""
    try:
        delegations.check(delegation_id, DelegationScope.QUEST_ASSIGN)
    except DelegationError as e:
        store.log(agent_id, "assign_hero", str(e), False, quest_id=quest_id, delegation_id=delegation_id)
        return {"ok": False, "error": str(e)}

    q = store.get_quest(quest_id)
    if not q:
        return {"ok": False, "error": "Quest not found."}
    if q.status != QuestStatus.OPEN:
        msg = f"Quest is '{q.status.value}', not open for assignment."
        store.log(agent_id, "assign_hero", msg, False, quest_id=quest_id, delegation_id=delegation_id)
        return {"ok": False, "error": msg}
    if hero_id not in store.heroes:
        return {"ok": False, "error": "Hero not found."}

    q.assigned_hero_id = hero_id
    q.status = QuestStatus.ASSIGNED
    store.log(agent_id, "assign_hero", f"hero={hero_id}", True, quest_id=quest_id, delegation_id=delegation_id)
    return {"ok": True, "quest_id": quest_id, "status": q.status.value, "hero_id": hero_id}


@mcp.tool()
def submit_deliverable(quest_id: str, hero_id: str, note: str) -> dict:
    """Hero-side action: mark work as done with a completion note. In
    production this would be authenticated as the Hero, not the agent."""
    q = store.get_quest(quest_id)
    if not q:
        return {"ok": False, "error": "Quest not found."}
    if q.assigned_hero_id != hero_id:
        return {"ok": False, "error": "This hero is not assigned to this quest."}
    if q.status != QuestStatus.ASSIGNED:
        return {"ok": False, "error": f"Quest is '{q.status.value}', cannot submit."}

    q.deliverable_note = note
    q.status = QuestStatus.SUBMITTED
    store.log(hero_id, "submit_deliverable", note, True, quest_id=quest_id)
    return {"ok": True, "quest_id": quest_id, "status": q.status.value}


@mcp.tool()
def release_payment(delegation_id: str, agent_id: str, quest_id: str) -> dict:
    """Agent releases escrowed payment to the Hero. This is the highest-risk
    action in the whole flow, so it is gated on: valid + unexpired + unrevoked
    delegation, the payment:release scope specifically, a hard spend-cap
    check, AND the quest actually being in 'submitted' state (can't pay for
    work that wasn't delivered)."""
    q = store.get_quest(quest_id)
    if not q:
        return {"ok": False, "error": "Quest not found."}
    if q.status != QuestStatus.SUBMITTED:
        msg = f"Cannot release payment: quest status is '{q.status.value}', expected 'submitted'."
        store.log(agent_id, "release_payment", msg, False, quest_id=quest_id, delegation_id=delegation_id)
        return {"ok": False, "error": msg}

    try:
        delegations.check(delegation_id, DelegationScope.PAYMENT_RELEASE, amount_cents=q.budget_cents)
    except DelegationError as e:
        store.log(agent_id, "release_payment", str(e), False, quest_id=quest_id, delegation_id=delegation_id)
        return {"ok": False, "error": str(e)}

    delegations.commit_spend(delegation_id, q.budget_cents)
    q.status = QuestStatus.COMPLETED
    store.heroes[q.assigned_hero_id].completed_quests += 1
    store.log(agent_id, "release_payment", f"{q.budget_cents}c to {q.assigned_hero_id}",
              True, quest_id=quest_id, delegation_id=delegation_id)
    return {"ok": True, "quest_id": quest_id, "status": q.status.value, "paid_cents": q.budget_cents}


@mcp.tool()
def get_quest_status(quest_id: str) -> dict:
    """Read-only status check for a quest."""
    q = store.get_quest(quest_id)
    if not q:
        return {"ok": False, "error": "Quest not found."}
    return {
        "ok": True,
        "quest_id": q.quest_id,
        "status": q.status.value,
        "assigned_hero_id": q.assigned_hero_id,
        "budget_cents": q.budget_cents,
        "deliverable_note": q.deliverable_note,
    }


@mcp.tool()
def get_audit_log(quest_id: str | None = None) -> dict:
    """Read-only audit trail of every authorization check (allowed or
    denied) for a quest, or the whole system if quest_id is omitted."""
    entries = store.audit_log
    if quest_id:
        entries = [e for e in entries if e.quest_id == quest_id]
    return {
        "ok": True,
        "entries": [
            {
                "action": e.action,
                "actor": e.actor,
                "allowed": e.allowed,
                "detail": e.detail,
                "timestamp": e.timestamp,
            }
            for e in entries
        ],
    }


if __name__ == "__main__":
    mcp.run(transport="stdio")
