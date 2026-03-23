import json
import hashlib
from datetime import datetime, timezone
from typing import Any

import httpx
from tenacity import retry, stop_after_attempt, wait_exponential

from app.config import get_settings
from app.core.errors import HederaServiceError
from app.core.logging import get_logger

logger = get_logger(__name__)
settings = get_settings()


class HCSIntentPayload:
    """Value object for a well-formed HCS intent submission."""

    def __init__(
        self,
        agent_id: str,
        action_type: str,
        reasoning_summary: str,
        payload: dict[str, Any],
        risk_level: str,
        value_usd: float | None = None,
    ):
        self.agent_id = agent_id
        self.action_type = action_type
        self.reasoning_summary = reasoning_summary
        self.payload = payload
        self.risk_level = risk_level
        self.value_usd = value_usd
        self.timestamp = datetime.now(timezone.utc).isoformat()

    def to_dict(self) -> dict[str, Any]:
        return {
            "agent_id": self.agent_id,
            "action_type": self.action_type,
            "reasoning_summary": self.reasoning_summary,
            "payload": self.payload,
            "risk_level": self.risk_level,
            "value_usd": self.value_usd,
            "timestamp": self.timestamp,
        }

    def compute_hash(self) -> str:
        canonical = json.dumps(self.to_dict(), sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(canonical.encode()).hexdigest()


class HCSService:
    """
    Submits agent intent records to Hedera Consensus Service.
    Uses the Hedera REST Mirror Node API for testnet/mainnet submission.
    """

    MIRROR_NODE_BASE = {
        "testnet": "https://testnet.mirrornode.hedera.com/api/v1",
        "mainnet": "https://mainnet-public.mirrornode.hedera.com/api/v1",
    }

    def __init__(self):
        self._base_url = self.MIRROR_NODE_BASE[settings.hedera_network]
        self._topic_id = settings.hcs_intent_topic_id

    @retry(stop=stop_after_attempt(3), wait=wait_exponential(min=1, max=8))
    async def submit_intent(self, intent: HCSIntentPayload) -> dict[str, Any]:
        """
        Submit a serialised intent payload to the designated HCS topic.
        Returns the consensus timestamp and sequence number upon confirmation.
        """
        if not self._topic_id:
            raise HederaServiceError("HCS intent topic ID is not configured.")

        message_bytes = json.dumps(intent.to_dict()).encode("utf-8")
        intent_hash = intent.compute_hash()

        logger.info(
            "hcs_intent_submission",
            agent_id=intent.agent_id,
            intent_hash=intent_hash,
            action_type=intent.action_type,
        )

        # Submit via Hedera SDK REST endpoint
        async with httpx.AsyncClient(timeout=15.0) as client:
            response = await client.post(
                f"{self._base_url}/topics/{self._topic_id}/messages",
                json={"message": message_bytes.hex()},
                headers={
                    "x-api-key": settings.hedera_operator_key,
                    "Content-Type": "application/json",
                },
            )

        if response.status_code not in (200, 201, 202):
            raise HederaServiceError(
                f"HCS submission failed [{response.status_code}]: {response.text}"
            )

        result = response.json()

        logger.info(
            "hcs_intent_confirmed",
            agent_id=intent.agent_id,
            intent_hash=intent_hash,
            sequence_number=result.get("sequence_number"),
            consensus_timestamp=result.get("consensus_timestamp"),
        )

        return {
            "intent_hash": intent_hash,
            "sequence_number": result.get("sequence_number"),
            "consensus_timestamp": result.get("consensus_timestamp"),
            "topic_id": self._topic_id,
        }

    @retry(stop=stop_after_attempt(3), wait=wait_exponential(min=1, max=8))
    async def retrieve_agent_history(
        self, agent_id: str, limit: int = 100
    ) -> list[dict[str, Any]]:
        """
        Retrieve all HCS messages for an agent from the mirror node.
        Filters by agent_id embedded in message payloads.
        """
        async with httpx.AsyncClient(timeout=20.0) as client:
            response = await client.get(
                f"{self._base_url}/topics/{self._topic_id}/messages",
                params={"limit": limit, "order": "desc"},
            )

        if response.status_code != 200:
            raise HederaServiceError(
                f"HCS history retrieval failed [{response.status_code}]"
            )

        messages = response.json().get("messages", [])

        # Decode and filter for this agent
        agent_messages = []
        for msg in messages:
            try:
                raw = bytes.fromhex(msg["message"]).decode("utf-8")
                parsed = json.loads(raw)
                if parsed.get("agent_id") == agent_id:
                    agent_messages.append({
                        **parsed,
                        "sequence_number": msg.get("sequence_number"),
                        "consensus_timestamp": msg.get("consensus_timestamp"),
                    })
            except (ValueError, KeyError, json.JSONDecodeError):
                continue

        return agent_messages