
from __future__ import annotations

from typing import Optional

from .models import AuditEntry, Hero, Quest, QuestStatus, new_id


class Store:
    def __init__(self) -> None:
        self.quests: dict[str, Quest] = {}
        self.heroes: dict[str, Hero] = {}
        self.audit_log: list[AuditEntry] = []
        self._seed_heroes()

    def _seed_heroes(self) -> None:
        demo_heroes = [
            Hero(
                hero_id="hero_001",
                name="Aisha Rahman",
                skills=["plumbing", "home repair", "electrical basics"],
                bio="10 years fixing leaks, taps, and pipes across the city.",
                location="Singapore",
                rating=4.9,
                completed_quests=142,
            ),
            Hero(
                hero_id="hero_002",
                name="Marco Silva",
                skills=["delivery", "courier", "driving"],
                bio="Fast, reliable same-day delivery and errands.",
                location="Singapore",
                rating=4.7,
                completed_quests=310,
            ),
            Hero(
                hero_id="hero_003",
                name="Priya Nair",
                skills=["furniture assembly", "handyman", "moving help"],
                bio="Assembles IKEA furniture and does light moving jobs.",
                location="Singapore",
                rating=4.8,
                completed_quests=89,
            ),
            Hero(
                hero_id="hero_004",
                name="Wei Chen",
                skills=["grocery shopping", "personal assistant", "errands"],
                bio="Runs errands, grocery pickups, and queueing tasks.",
                location="Singapore",
                rating=4.95,
                completed_quests=201,
            ),
            Hero(
                hero_id="hero_005",
                name="Daniel Tan",
                skills=["electrical", "appliance repair", "home repair"],
                bio="Licensed electrician, handles appliance installs and repairs.",
                location="Singapore",
                rating=4.85,
                completed_quests=67,
            ),
        ]
        for h in demo_heroes:
            self.heroes[h.hero_id] = h

    def create_quest(self, **kwargs) -> Quest:
        q = Quest(quest_id=new_id("quest"), **kwargs)
        self.quests[q.quest_id] = q
        return q

    def get_quest(self, quest_id: str) -> Optional[Quest]:
        return self.quests.get(quest_id)

    def log(
        self,
        actor: str,
        action: str,
        detail: str,
        allowed: bool,
        quest_id: Optional[str] = None,
        delegation_id: Optional[str] = None,
    ) -> AuditEntry:
        entry = AuditEntry(
            entry_id=new_id("audit"),
            quest_id=quest_id,
            delegation_id=delegation_id,
            actor=actor,
            action=action,
            detail=detail,
            allowed=allowed,
        )
        self.audit_log.append(entry)
        return entry
