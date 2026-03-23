import uuid
from datetime import datetime, timezone
from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from pydantic import BaseModel

from app.database import get_db
from app.models.compliance_badge import ComplianceBadge, BadgeStatus
from app.models.agent import Agent, AgentStatus
from app.services.hts_service import HTSService, BadgeMetadata
from app.core.errors import AgentNotFoundError, ComplianceBadgeError
from app.core.logging import get_logger

logger = get_logger(__name__)
router = APIRouter(prefix="/badges", tags=["Compliance Badges"])

hts_service = HTSService()


class BadgeIssuanceRequest(BaseModel):
    agent_id: str
    issuer_did: str


class BadgeResponse(BaseModel):
    id: str
    agent_id: str
    token_id: str
    serial_number: int
    status: BadgeStatus
    certification_level: str
    issuer_did: str
    issued_at: datetime
    expires_at: datetime | None

    class Config:
        from_attributes = True


class BadgeSuspensionRequest(BaseModel):
    reason: str


@router.post("/issue", response_model=BadgeResponse, status_code=201)
async def issue_compliance_badge(
    body: BadgeIssuanceRequest,
    db: AsyncSession = Depends(get_db),
) -> BadgeResponse:
    """
    Mint a Soulbound Compliance Badge NFT for a registered agent.
    Agent must be in PENDING or ACTIVE state.
    """
    result = await db.execute(select(Agent).where(Agent.id == body.agent_id))
    agent = result.scalar_one_or_none()
    if not agent:
        raise AgentNotFoundError(body.agent_id)

    if agent.status == AgentStatus.REVOKED:
        raise ComplianceBadgeError("Revoked agents cannot receive compliance badges.")

    if not agent.hedera_account_id:
        raise ComplianceBadgeError(
            "Agent must have a Hedera account ID to receive an NFT badge."
        )

    metadata = BadgeMetadata(
        agent_id=agent.id,
        agent_name=agent.name,
        certification_level=agent.certification_level.value,
        owner_did=agent.owner_did,
        status="valid",
    )

    mint_result = await hts_service.mint_compliance_badge(
        metadata=metadata,
        recipient_account=agent.hedera_account_id,
    )

    badge = ComplianceBadge(
        id=str(uuid.uuid4()),
        agent_id=agent.id,
        token_id=mint_result["token_id"],
        serial_number=mint_result["serial_number"],
        status=BadgeStatus.VALID,
        certification_level=agent.certification_level.value,
        issuer_did=body.issuer_did,
        metadata_cid=mint_result.get("metadata_hex", "")[:500],
    )
    db.add(badge)

    agent.hts_badge_token_id = mint_result["token_id"]
    agent.hts_badge_serial = mint_result["serial_number"]
    agent.status = AgentStatus.ACTIVE
    await db.flush()
    await db.refresh(badge)

    logger.info(
        "compliance_badge_issued",
        agent_id=agent.id,
        token_id=badge.token_id,
        serial_number=badge.serial_number,
    )
    return BadgeResponse.model_validate(badge)


@router.patch("/{badge_id}/suspend")
async def suspend_badge(
    badge_id: str,
    body: BadgeSuspensionRequest,
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Suspend a compliance badge and update its on-chain metadata."""
    result = await db.execute(
        select(ComplianceBadge).where(ComplianceBadge.id == badge_id)
    )
    badge = result.scalar_one_or_none()
    if not badge:
        raise ComplianceBadgeError(f"Badge '{badge_id}' not found.")

    await hts_service.update_badge_status(
        serial_number=badge.serial_number,
        new_status="suspended",
        reason=body.reason,
    )

    badge.status = BadgeStatus.SUSPENDED
    badge.suspended_reason = body.reason
    badge.last_updated_at = datetime.now(timezone.utc)

    # Cascade suspend to the agent
    agent_result = await db.execute(
        select(Agent).where(Agent.id == badge.agent_id)
    )
    agent = agent_result.scalar_one_or_none()
    if agent:
        agent.status = AgentStatus.SUSPENDED
        agent.violation_count += 1

    await db.flush()
    logger.warning("badge_suspended", badge_id=badge_id, agent_id=badge.agent_id)
    return {"badge_id": badge_id, "status": "suspended", "reason": body.reason}