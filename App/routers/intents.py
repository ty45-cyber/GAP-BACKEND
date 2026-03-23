import uuid
import json
from datetime import datetime, timezone
from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from pydantic import BaseModel, Field

from app.database import get_db
from app.models.intent_log import IntentLog, IntentStatus, RiskLevel
from app.models.agent import Agent, AgentStatus
from app.services.hcs_service import HCSService, HCSIntentPayload
from app.core.errors import AgentNotFoundError, CircuitBreakerTrippedError
from app.core.logging import get_logger

logger = get_logger(__name__)
router = APIRouter(prefix="/intents", tags=["Intent Logging"])

hcs_service = HCSService()


class IntentSubmissionRequest(BaseModel):
    agent_id: str
    action_type: str = Field(..., max_length=100)
    reasoning_summary: str = Field(..., min_length=10, max_length=2000)
    payload: dict = Field(...)
    value_usd: float | None = Field(None, ge=0)
    target_protocol: str | None = Field(None, max_length=200)
    risk_level: RiskLevel = RiskLevel.LOW


class IntentResponse(BaseModel):
    id: str
    agent_id: str
    intent_hash: str
    action_type: str
    risk_level: RiskLevel
    status: IntentStatus
    hcs_sequence_number: int | None
    hcs_consensus_timestamp: str | None
    created_at: datetime

    class Config:
        from_attributes = True


@router.post("/submit", response_model=IntentResponse, status_code=201)
async def submit_intent(
    body: IntentSubmissionRequest,
    db: AsyncSession = Depends(get_db),
) -> IntentResponse:
    """
    Log an agent's pre-execution intent to HCS.
    Agents in SUSPENDED or REVOKED state cannot submit intents.
    """
    result = await db.execute(select(Agent).where(Agent.id == body.agent_id))
    agent = result.scalar_one_or_none()
    if not agent:
        raise AgentNotFoundError(body.agent_id)

    if agent.status in (AgentStatus.SUSPENDED, AgentStatus.REVOKED):
        raise CircuitBreakerTrippedError(
            body.agent_id,
            f"Agent is {agent.status.value} and cannot submit intents.",
        )

    intent_payload = HCSIntentPayload(
        agent_id=body.agent_id,
        action_type=body.action_type,
        reasoning_summary=body.reasoning_summary,
        payload=body.payload,
        risk_level=body.risk_level,
        value_usd=body.value_usd,
    )
    intent_hash = intent_payload.compute_hash()

    # Persist as PENDING first
    log = IntentLog(
        id=str(uuid.uuid4()),
        agent_id=body.agent_id,
        intent_hash=intent_hash,
        action_type=body.action_type,
        reasoning_summary=body.reasoning_summary,
        payload_schema=json.dumps(body.payload),
        value_usd=body.value_usd,
        target_protocol=body.target_protocol,
        risk_level=body.risk_level,
        status=IntentStatus.PENDING,
    )
    db.add(log)
    await db.flush()

    # Submit to HCS
    try:
        hcs_result = await hcs_service.submit_intent(intent_payload)
        log.status = IntentStatus.CONFIRMED
        log.hcs_sequence_number = hcs_result.get("sequence_number")
        log.hcs_consensus_timestamp = hcs_result.get("consensus_timestamp")

        # Bump violation count for critical-risk intents (policy engine hook)
        if body.risk_level == RiskLevel.CRITICAL:
            agent.violation_count += 1

    except Exception as exc:
        log.status = IntentStatus.REJECTED
        log.violation_reason = str(exc)
        logger.error("hcs_submission_failed", agent_id=body.agent_id, error=str(exc))

    await db.flush()
    await db.refresh(log)

    logger.info(
        "intent_logged",
        agent_id=body.agent_id,
        intent_hash=intent_hash,
        status=log.status,
    )
    return IntentResponse.model_validate(log)


@router.get("/agent/{agent_id}", response_model=list[IntentResponse])
async def get_agent_intents(
    agent_id: str,
    limit: int = 50,
    db: AsyncSession = Depends(get_db),
) -> list[IntentResponse]:
    result = await db.execute(
        select(IntentLog)
        .where(IntentLog.agent_id == agent_id)
        .order_by(IntentLog.created_at.desc())
        .limit(limit)
    )
    logs = result.scalars().all()
    return [IntentResponse.model_validate(l) for l in logs]