"""DecisionPolicy: a fixed table from BUY, HOLD or SELL to permissions, size and risk level.

``TradeAttributionEngine`` uses it, and only for the risk level.
"""

from __future__ import annotations

from dataclasses import dataclass

from Core.exceptions import AgentError


class DecisionPolicyError(AgentError):
    """Raised for a decision without an ``action``, or with an action outside the table."""
    pass


@dataclass(frozen=True)
class DecisionPolicyResult:
    """The table row of one action, plus the confidence of the decision."""
    action: str
    confidence: float
    position_size: float
    allow_entry: bool
    allow_exit: bool
    risk_level: str
    notes: str


class DecisionPolicy:
    """Stateless, so one instance can be shared."""

    # Read-only: never changed after import.
    _POLICIES = {  # noqa: RUF012
        "BUY": {
            "allow_entry": True,
            "allow_exit": False,
            "position_size": 1.0,
            "risk_level": "NORMAL",
        },
        "HOLD": {
            "allow_entry": False,
            "allow_exit": False,
            "position_size": 0.5,
            "risk_level": "LOW",
        },
        "SELL": {
            "allow_entry": False,
            "allow_exit": True,
            "position_size": 0.0,
            "risk_level": "HIGH",
        },
    }

    def apply(self, decision) -> DecisionPolicyResult:
        try:
            action = decision.action
        except AttributeError as exc:
            raise DecisionPolicyError(
                "DecisionPolicy.apply() expects a decision object with an "
                "'action' attribute"
            ) from exc

        policy = self._POLICIES.get(action)
        if policy is None:
            raise DecisionPolicyError(
                f"DecisionPolicy.apply() received an unrecognized action: "
                f"{action!r}"
            )

        confidence = getattr(decision, "confidence", 0.0)

        return DecisionPolicyResult(
            action=action,
            confidence=confidence,
            position_size=policy["position_size"],
            allow_entry=policy["allow_entry"],
            allow_exit=policy["allow_exit"],
            risk_level=policy["risk_level"],
            notes=f"policy applied for action={action}",
        )