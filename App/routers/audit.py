from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func

from app.database import get_db
from app.models.intent_log import IntentLog, IntentStatus, RiskLevel
from app.models.agent import Agent
from app.models.compliance_badge import ComplianceBadge
from app.services.hcs_service import HCSService
from app.services.circuit_breaker_service import CircuitBreakerService
from app.core.errors import AgentNotFoundError
from app.core.logging import get_logger
from pydantic import BaseModel

logger = get_logger(__name__)
router = APIRouter(prefix="/audit", tags=["Audit Dashboard"])

hcs_service = HCSService()
circuit_breaker = CircuitBreakerService()


class CircuitBreakerCheckRequest(BaseModel):
    agent_id: str
    agent_account_id: str
    action_type: str
    value_usd: float
    certification_level: str
    target_protocol: str


@router.get("/agent/{agent_id}/summary")
async def get_agent_audit_summary(
    agent_id: str,
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Return a full compliance summary for an agent for the audit dashboard."""
    agent_result = await db.execute(select(Agent).where(Agent.id == agent_id))
    agent = agent_result.scalar_one_or_none()
    if not agent:
        raise AgentNotFoundError(agent_id)

    # Intent stats
    total_intents = await db.execute(
        select(func.count()).where(IntentLog.agent_id == agent_id)
    )
    violations = await db.execute(
        select(func.count()).where(
            IntentLog.agent_id == agent_id,
            IntentLog.risk_level == RiskLevel.CRITICAL,
        )
    )
    recent_intents_result = await db.execute(
        select(IntentLog)
        .where(IntentLog.agent_id == agent_id)
        .order_by(IntentLog.created_at.desc())
        .limit(10)
    )
    recent_intents = recent_intents_result.scalars().all()

    # Badge info
    badge_result = await db.execute(
        select(ComplianceBadge).where(ComplianceBadge.agent_id == agent_id)
    )
    badge = badge_result.scalar_one_or_none()

    return {
        "agent": {
            "id": agent.id,
            "name": agent.name,
            "owner_did": agent.owner_did,
            "status": agent.status,
            "certification_level": agent.certification_level,
            "hedera_account_id": agent.hedera_account_id,
            "created_at": agent.created_at.isoformat(),
        },
        "compliance": {
            "total_intents": total_intents.scalar(),
            "critical_risk_count": violations.scalar(),
            "violation_count": agent.violation_count,
            "badge_status": badge.status if badge else "none",
            "badge_token_id": badge.token_id if badge else None,
            "badge_serial": badge.serial_number if badge else None,
        },
        "recent_intents": [
            {
                "id": log.id,
                "action_type": log.action_type,
                "risk_level": log.risk_level,
                "status": log.status,
                "value_usd": log.value_usd,
                "hcs_sequence_number": log.hcs_sequence_number,
                "created_at": log.created_at.isoformat(),
            }
            for log in recent_intents
        ],
    }


@router.get("/agent/{agent_id}/hcs-replay")
async def replay_agent_hcs_history(
    agent_id: str,
    limit: int = Query(default=50, le=200),
) -> dict:
    """
    Retrieve tamper-proof HCS message history for an agent.
    Used by human auditors to replay decisions during dispute resolution.
    """
    messages = await hcs_service.retrieve_agent_history(agent_id, limit=limit)
    return {
        "agent_id": agent_id,
        "message_count": len(messages),
        "messages": messages,
    }


@router.post("/circuit-breaker/check")
async def check_circuit_breaker(body: CircuitBreakerCheckRequest) -> dict:
    """
    Run a pre-transaction compliance check through the circuit breaker.
    Returns permission grant or raises 403 with violation reason.
    """
    result = await circuit_breaker.evaluate_transaction_permission(
        agent_id=body.agent_id,
        agent_account_id=body.agent_account_id,
        action_type=body.action_type,
        value_usd=body.value_usd,
        certification_level=body.certification_level,
        target_protocol=body.target_protocol,
    )
    return result


@router.get("/stats/platform")
async def get_platform_stats(db: AsyncSession = Depends(get_db)) -> dict:
    """Real-time platform-wide compliance statistics for the dashboard."""
    total_agents = await db.execute(select(func.count(Agent.id)))
    active_agents = await db.execute(
        select(func.count(Agent.id)).where(Agent.status == "active")
    )
    suspended_agents = await db.execute(
        select(func.count(Agent.id)).where(Agent.status == "suspended")
    )
    total_intents = await db.execute(select(func.count(IntentLog.id)))
    confirmed_intents = await db.execute(
        select(func.count(IntentLog.id)).where(IntentLog.status == IntentStatus.CONFIRMED)
    )
    total_badges = await db.execute(select(func.count(ComplianceBadge.id)))

    return {
        "agents": {
            "total": total_agents.scalar(),
            "active": active_agents.scalar(),
            "suspended": suspended_agents.scalar(),
        },
        "intents": {
            "total": total_intents.scalar(),
            "confirmed": confirmed_intents.scalar(),
        },
        "badges": {
            "total": total_badges.scalar(),
        },
    }