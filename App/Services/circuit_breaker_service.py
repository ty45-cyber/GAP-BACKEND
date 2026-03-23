from datetime import datetime, timezone
from typing import Any

from app.config import get_settings
from app.core.errors import CircuitBreakerTrippedError
from app.core.logging import get_logger
from app.services.hts_service import HTSService

logger = get_logger(__name__)
settings = get_settings()

# Risk thresholds enforced at the protocol level
POLICY_THRESHOLDS = {
    "standard": {"max_value_usd": 10_000, "allowed_actions": ["swap", "transfer", "read"]},
    "institutional": {"max_value_usd": 500_000, "allowed_actions": ["swap", "transfer", "read", "stake", "borrow"]},
    "regulatory": {"max_value_usd": float("inf"), "allowed_actions": ["*"]},
}


class CircuitBreakerService:
    """
    Enforces pre-transaction compliance checks before an agent is permitted
    to interact with any external protocol. Acts as the on-chain gateway.
    """

    def __init__(self):
        self._hts = HTSService()

    async def evaluate_transaction_permission(
        self,
        agent_id: str,
        agent_account_id: str,
        action_type: str,
        value_usd: float,
        certification_level: str,
        target_protocol: str,
    ) -> dict[str, Any]:
        """
        Runs all circuit breaker checks sequentially.
        Raises CircuitBreakerTrippedError if any check fails.
        Returns permission grant with audit metadata on success.
        """

        # Gate 1: Badge validity
        badge_check = await self._hts.verify_badge_validity(agent_account_id)
        if not badge_check["valid"]:
            raise CircuitBreakerTrippedError(
                agent_id, f"Invalid compliance badge — {badge_check['reason']}"
            )

        # Gate 2: Value threshold
        policy = POLICY_THRESHOLDS.get(certification_level, POLICY_THRESHOLDS["standard"])
        if value_usd > policy["max_value_usd"]:
            raise CircuitBreakerTrippedError(
                agent_id,
                f"Transaction value ${value_usd:,.2f} exceeds "
                f"certification limit ${policy['max_value_usd']:,.2f} "
                f"for level '{certification_level}'.",
            )

        # Gate 3: Permitted action type
        allowed = policy["allowed_actions"]
        if allowed != ["*"] and action_type not in allowed:
            raise CircuitBreakerTrippedError(
                agent_id,
                f"Action '{action_type}' is not permitted under "
                f"'{certification_level}' certification.",
            )

        logger.info(
            "circuit_breaker_passed",
            agent_id=agent_id,
            action_type=action_type,
            value_usd=value_usd,
            target_protocol=target_protocol,
        )

        return {
            "permitted": True,
            "agent_id": agent_id,
            "action_type": action_type,
            "value_usd": value_usd,
            "target_protocol": target_protocol,
            "checked_at": datetime.now(timezone.utc).isoformat(),
            "badge_serial": badge_check.get("serial_number"),
            "certification_level": certification_level,
        }