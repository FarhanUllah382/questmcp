
from __future__ import annotations

import json

from .server import (
    assign_hero,
    create_delegation,
    find_heroes,
    get_audit_log,
    get_quest_status,
    post_quest,
    release_payment,
    submit_deliverable,
)


def show(label: str, result: dict) -> None:
    print(f"\n>>> {label}")
    print(json.dumps(result, indent=2, default=str))


def main() -> None:
    print("=" * 70)
    print("QuestMCP demo -- agent posts a quest, matches a Hero, pays them")
    print("=" * 70)

    # 1. The principal (a real user) grants their agent a scoped delegation.
    d = create_delegation(
        principal_id="user_alex",
        agent_id="agent_home_assistant",
        scopes=["quest:post", "quest:assign", "payment:release"],
        spend_cap_cents=5000,   # $50.00 total this agent may ever spend
        ttl_seconds=3600,
    )
    show("1. Principal issues delegation to agent", d)
    delegation_id = d["delegation"]["delegation_id"]

    # 2. Agent posts a quest on the user's behalf.
    q = post_quest(
        delegation_id=delegation_id,
        agent_id="agent_home_assistant",
        title="Fix leaking kitchen tap",
        description="Kitchen tap has been dripping for two days, needs a repair visit today.",
        location="Singapore",
        required_skills=["plumbing", "home repair"],
        budget_cents=3000,  # $30.00
    )
    show("2. Agent posts quest", q)
    quest_id = q["quest_id"]

    # 3. Semantic matching finds the best Hero for the job.
    matches = find_heroes(quest_id, top_k=3)
    show("3. Semantic match against available Heroes", matches)
    best_hero_id = matches["matches"][0]["hero_id"]

    # 4. Agent assigns the top match.
    a = assign_hero(delegation_id, "agent_home_assistant", quest_id, best_hero_id)
    show("4. Agent assigns top-matched Hero", a)

    # 5. Hero does the work and submits a deliverable.
    s = submit_deliverable(quest_id, best_hero_id, "Replaced washer, tap no longer drips. Job done.")
    show("5. Hero submits deliverable", s)

    # 6. Agent releases payment -- gated by delegation scope + spend cap +
    #    quest actually being submitted.
    p = release_payment(delegation_id, "agent_home_assistant", quest_id)
    show("6. Agent releases payment", p)

    show("7. Final quest status", get_quest_status(quest_id))

    # --- Safety demonstrations ---
    print("\n" + "=" * 70)
    print("Now demonstrating the authorization layer REJECTING bad calls")
    print("=" * 70)

    # A) Try to pay again for a completed quest (double-spend attempt).
    show("A. Attempt to release payment twice (should be rejected)",
         release_payment(delegation_id, "agent_home_assistant", quest_id))

    # B) A different, unscoped agent tries to post a quest against the same
    #    delegation without the right scope.
    limited = create_delegation(
        principal_id="user_alex",
        agent_id="agent_readonly_reporter",
        scopes=["quest:post"],   # deliberately missing payment:release
        spend_cap_cents=1000,
    )
    limited_id = limited["delegation"]["delegation_id"]
    show("B. Under-scoped agent attempts payment release (should be rejected)",
         release_payment(limited_id, "agent_readonly_reporter", quest_id))

    # C) Try to post a quest whose budget exceeds the delegation's spend cap.
    show("C. Quest budget exceeds delegation spend cap (should be rejected)",
         post_quest(
             delegation_id=limited_id,
             agent_id="agent_readonly_reporter",
             title="Full kitchen renovation",
             description="Way over budget for this delegation.",
             location="Singapore",
             required_skills=["renovation"],
             budget_cents=999999,
         ))

    print("\n" + "=" * 70)
    print("Full audit log for this quest (every check, allowed or denied):")
    print("=" * 70)
    print(json.dumps(get_audit_log(quest_id), indent=2, default=str))


if __name__ == "__main__":
    main()
