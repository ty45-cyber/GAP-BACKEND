import json
from datetime import datetime, timezone
from typing import Any

import httpx
from tenacity import retry, stop_after_attempt, wait_exponential

from app.config import get_settings
from app.core.errors import HederaServiceError, ComplianceBadgeError
from app.core.logging import get_logger

logger = get_logger(__name__)
settings = get_settings()


class BadgeMetadata:
    """Structured NFT metadata for a Compliance Badge."""

    def __init__(
        self,
        agent_id: str,
        agent_name: str,
        certification_level: str,
        owner_did: str,
        status: str = "valid",
        issued_at: str | None = None,
    ):
        self.agent_id = agent_id
        self.agent_name = agent_name
        self.certification_level = certification_level
        self.owner_did = owner_did
        self.status = status
        self.issued_at = issued_at or datetime.now(timezone.utc).isoformat()

    def to_dict(self) -> dict[str, Any]:
        return {
            "protocol": "GAP/1.0",
            "agent_id": self.agent_id,
            "agent_name": self.agent_name,
            "certification_level": self.certification_level,
            "owner_did": self.owner_did,
            "status": self.status,
            "issued_at": self.issued_at,
            "schema": "https://gap.io/schemas/compliance-badge/v1",
        }

    def to_hex(self) -> str:
        return json.dumps(self.to_dict()).encode("utf-8").hex()


class HTSService:
    """
    Issues and manages Compliance Badge NFTs on Hedera Token Service.
    Soulbound (non-transferable) NFTs representing agent certification.
    """

    HASHIO_BASE = {
        "testnet": "https://testnet.mirrornode.hedera.com/api/v1",
        "mainnet": "https://mainnet-public.mirrornode.hedera.com/api/v1",
    }

    def __init__(self):
        self._base_url = self.HASHIO_BASE[settings.hedera_network]
        self._token_id = settings.hts_compliance_token_id
        self._treasury_id = settings.hts_treasury_account_id
        self._treasury_key = settings.hts_treasury_private_key

    @retry(stop=stop_after_attempt(3), wait=wait_exponential(min=1, max=8))
    async def mint_compliance_badge(
        self,
        metadata: BadgeMetadata,
        recipient_account: str,
    ) -> dict[str, Any]:
        """
        Mint a Soulbound Compliance Badge NFT and associate it to the agent's account.
        Returns token_id and serial_number.
        """
        if not self._token_id:
            raise ComplianceBadgeError("HTS compliance token ID is not configured.")

        metadata_hex = metadata.to_hex()

        logger.info(
            "hts_badge_minting",
            agent_id=metadata.agent_id,
            certification_level=metadata.certification_level,
            recipient=recipient_account,
        )

        async with httpx.AsyncClient(timeout=20.0) as client:
            response = await client.post(
                f"https://{'testnet' if settings.hedera_network == 'testnet' else 'mainnet'}.hedera.com/api/v1/tokens/{self._token_id}/nfts/mint",
                json={
                    "metadata": [metadata_hex],
                    "treasury_account_id": self._treasury_id,
                },
                headers={
                    "x-treasury-private-key": self._treasury_key,
                    "Content-Type": "application/json",
                },
            )

        if response.status_code not in (200, 201):
            raise HederaServiceError(
                f"Badge mint failed [{response.status_code}]: {response.text}"
            )

        result = response.json()
        serial_number = result.get("serial_numbers", [None])[0]

        logger.info(
            "hts_badge_minted",
            agent_id=metadata.agent_id,
            token_id=self._token_id,
            serial_number=serial_number,
        )

        return {
            "token_id": self._token_id,
            "serial_number": serial_number,
            "metadata_hex": metadata_hex,
        }

    @retry(stop=stop_after_attempt(3), wait=wait_exponential(min=1, max=8))
    async def update_badge_status(
        self,
        serial_number: int,
        new_status: str,
        reason: str | None = None,
    ) -> dict[str, Any]:
        """
        Update the NFT metadata to reflect a new compliance status (e.g., 'suspended').
        Leverages Hedera's 2026 Metadata Update capability.
        """
        async with httpx.AsyncClient(timeout=20.0) as client:
            response = await client.patch(
                f"https://{'testnet' if settings.hedera_network == 'testnet' else 'mainnet'}.hedera.com/api/v1/tokens/{self._token_id}/nfts/{serial_number}/metadata",
                json={
                    "status": new_status,
                    "updated_at": datetime.now(timezone.utc).isoformat(),
                    "suspension_reason": reason,
                    "treasury_account_id": self._treasury_id,
                },
                headers={
                    "x-treasury-private-key": self._treasury_key,
                    "Content-Type": "application/json",
                },
            )

        if response.status_code not in (200, 204):
            raise HederaServiceError(
                f"Badge metadata update failed [{response.status_code}]: {response.text}"
            )

        logger.info(
            "hts_badge_status_updated",
            token_id=self._token_id,
            serial_number=serial_number,
            new_status=new_status,
        )

        return {
            "token_id": self._token_id,
            "serial_number": serial_number,
            "new_status": new_status,
        }

    async def verify_badge_validity(self, agent_id: str) -> dict[str, Any]:
        """
        Query the mirror node to verify whether an agent holds a valid Compliance Badge.
        Used by the Circuit Breaker before permitting any transaction.
        """
        async with httpx.AsyncClient(timeout=15.0) as client:
            response = await client.get(
                f"{self._base_url}/tokens/{self._token_id}/nfts",
                params={"account.id": agent_id, "limit": 1},
            )

        if response.status_code != 200:
            raise HederaServiceError(
                f"Badge verification query failed [{response.status_code}]"
            )

        nfts = response.json().get("nfts", [])
        if not nfts:
            return {"valid": False, "reason": "No compliance badge found for agent."}

        nft = nfts[0]
        try:
            metadata_raw = bytes.fromhex(nft.get("metadata", "")).decode("utf-8")
            metadata = json.loads(metadata_raw)
        except (ValueError, json.JSONDecodeError):
            return {"valid": False, "reason": "Badge metadata is malformed."}

        badge_status = metadata.get("status", "unknown")
        is_valid = badge_status == "valid"

        return {
            "valid": is_valid,
            "status": badge_status,
            "serial_number": nft.get("serial_number"),
            "certification_level": metadata.get("certification_level"),
            "reason": None if is_valid else f"Badge status is '{badge_status}'.",
        }