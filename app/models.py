
from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field
from enum import Enum
from typing import Optional


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:10]}"


class QuestStatus(str, Enum):
    OPEN = "open"                # posted, looking for a hero
    ASSIGNED = "assigned"        # hero assigned, funds escrowed
    SUBMITTED = "submitted"      # hero submitted deliverable, awaiting release
    COMPLETED = "completed"      # payment released
    CANCELLED = "cancelled"


@dataclass
class Hero:
    """A real person who can be hired to execute physical/real-world tasks."""
    hero_id: str
    name: str
    skills: list[str]
    bio: str
    location: str
    rating: float = 4.8
    completed_quests: int = 0


@dataclass
class Quest:
    quest_id: str
    principal_id: str            # the human user the agent is acting on behalf of
    agent_id: str                # which agent posted this
    title: str
    description: str
    location: str
    required_skills: list[str]
    budget_cents: int
    status: QuestStatus = QuestStatus.OPEN
    assigned_hero_id: Optional[str] = None
    deliverable_note: Optional[str] = None
    created_at: float = field(default_factory=time.time)
    updated_at: float = field(default_factory=time.time)


@dataclass
class AuditEntry:
    entry_id: str
    quest_id: Optional[str]
    delegation_id: Optional[str]
    actor: str                   # agent_id or "system"
    action: str
    detail: str
    allowed: bool
    timestamp: float = field(default_factory=time.time)
