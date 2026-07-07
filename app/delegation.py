from __future__ import annotations

import hashlib
import hmac
import json
import time
from dataclasses import dataclass, field
from typing import Optional

from .models import new_id

_SERVER_SECRET = b"questmcp-demo-secret-do-not-use-in-prod"


class DelegationScope:
    QUEST_POST = "quest:post"
    QUEST_ASSIGN = "quest:assign"
    PAYMENT_RELEASE = "payment:release"
    QUEST_CANCEL = "quest:cancel"

    ALL = (QUEST_POST, QUEST_ASSIGN, PAYMENT_RELEASE, QUEST_CANCEL)


@dataclass
class Delegation:
    delegation_id: str
    principal_id: str
    agent_id: str
    scopes: tuple[str, ...]
    spend_cap_cents: int
    spent_cents: int = 0
    issued_at: float = field(default_factory=time.time)
    expires_at: float = field(default_factory=lambda: time.time() + 3600)
    revoked: bool = False
    signature: str = ""

    def _payload(self) -> str:
        return json.dumps(
            {
                "delegation_id": self.delegation_id,
                "principal_id": self.principal_id,
                "agent_id": self.agent_id,
                "scopes": list(self.scopes),
                "spend_cap_cents": self.spend_cap_cents,
                "issued_at": self.issued_at,
                "expires_at": self.expires_at,
            },
            sort_keys=True,
        )

    def sign(self) -> "Delegation":
        self.signature = hmac.new(
            _SERVER_SECRET, self._payload().encode(), hashlib.sha256
        ).hexdigest()
        return self

    def verify_signature(self) -> bool:
        expected = hmac.new(
            _SERVER_SECRET, self._payload().encode(), hashlib.sha256
        ).hexdigest()
        return hmac.compare_digest(expected, self.signature)

    def as_token(self) -> str:
        """Opaque bearer token an agent would present on every call."""
        raw = json.dumps({"payload": self._payload(), "sig": self.signature})
        return raw

    def to_public_dict(self) -> dict:
        return {
            "delegation_id": self.delegation_id,
            "principal_id": self.principal_id,
            "agent_id": self.agent_id,
            "scopes": list(self.scopes),
            "spend_cap_cents": self.spend_cap_cents,
            "spent_cents": self.spent_cents,
            "expires_at": self.expires_at,
            "revoked": self.revoked,
        }


class DelegationError(Exception):
    """Raised whenever a delegation check fails; message is safe to surface."""


class DelegationStore:
    """In-memory store + the actual authorization checks agents must pass."""

    def __init__(self) -> None:
        self._delegations: dict[str, Delegation] = {}

    def issue(
        self,
        principal_id: str,
        agent_id: str,
        scopes: list[str],
        spend_cap_cents: int,
        ttl_seconds: int = 3600,
    ) -> Delegation:
        for s in scopes:
            if s not in DelegationScope.ALL:
                raise DelegationError(f"Unknown scope requested: {s}")
        d = Delegation(
            delegation_id=new_id("del"),
            principal_id=principal_id,
            agent_id=agent_id,
            scopes=tuple(scopes),
            spend_cap_cents=spend_cap_cents,
            expires_at=time.time() + ttl_seconds,
        ).sign()
        self._delegations[d.delegation_id] = d
        return d

    def revoke(self, delegation_id: str) -> None:
        d = self._delegations.get(delegation_id)
        if d:
            d.revoked = True

    def get(self, delegation_id: str) -> Optional[Delegation]:
        return self._delegations.get(delegation_id)

    def check(
        self,
        delegation_id: str,
        required_scope: str,
        amount_cents: int = 0,
    ) -> Delegation:
        """
        Raises DelegationError with a specific, actionable reason on any
        failure. Returns the Delegation if every check passes. This is the
        single choke point every mutating tool call must go through.
        """
        d = self._delegations.get(delegation_id)
        if d is None:
            raise DelegationError("Unknown delegation_id.")
        if not d.verify_signature():
            raise DelegationError("Delegation signature invalid (tampered token).")
        if d.revoked:
            raise DelegationError("Delegation has been revoked by the principal.")
        if time.time() > d.expires_at:
            raise DelegationError("Delegation has expired.")
        if required_scope not in d.scopes:
            raise DelegationError(
                f"Delegation does not grant scope '{required_scope}'."
            )
        if amount_cents and (d.spent_cents + amount_cents) > d.spend_cap_cents:
            remaining = d.spend_cap_cents - d.spent_cents
            raise DelegationError(
                f"Spend cap exceeded: requested {amount_cents}c, "
                f"only {remaining}c remaining on this delegation."
            )
        return d

    def commit_spend(self, delegation_id: str, amount_cents: int) -> None:
        d = self._delegations[delegation_id]
        d.spent_cents += amount_cents
