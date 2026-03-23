import uuid
from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from pydantic import BaseModel, Field

from app.database import get_db
from app.models.agent import Agent, AgentStatus, CertificationLevel
from app.core.errors import AgentNotFoundError
from app.core.logging import get_logger

logger = get_logger(__name__)
router = APIRouter(prefix="/agents", tags=["Agents"])


class AgentRegistrationRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=200)
    owner_did: str = Field(..., min_length=10, max_length=500)
    hedera_account_id: str | None = Field(None)
    certification_level: CertificationLevel = CertificationLevel.STANDARD
    policy_ruleset: str | None = Field(None)


class AgentResponse(BaseModel):
    id: str
    name: str
    owner_did: str
    hedera_account_id: str | None
    hcs_topic_id: str | None
    hts_badge_token_id: str | None
    status: AgentStatus
    certification_level: CertificationLevel
    violation_count: int
    created_at: datetime

    class Config:
        from_attributes = True


@router.post("/register", response_model=AgentResponse, status_code=201)
async def register_agent(
    body: AgentRegistrationRequest,
    db: AsyncSession = Depends(get_db),
) -> AgentResponse:
    """Register a new AI agent in the GAP protocol."""
    agent = Agent(
        id=str(uuid.uuid4()),
        name=body.name,
        owner_did=body.owner_did,
        hedera_account_id=body.hedera_account_id,
        certification_level=body.certification_level,
        policy_ruleset=body.policy_ruleset,
        status=AgentStatus.PENDING,
    )
    db.add(agent)
    await db.flush()
    await db.refresh(agent)

    logger.info("agent_registered", agent_id=agent.id, owner_did=body.owner_did)
    return AgentResponse.model_validate(agent)


@router.get("/{agent_id}", response_model=AgentResponse)
async def get_agent(
    agent_id: str,
    db: AsyncSession = Depends(get_db),
) -> AgentResponse:
    result = await db.execute(select(Agent).where(Agent.id == agent_id))
    agent = result.scalar_one_or_none()
    if not agent:
        raise AgentNotFoundError(agent_id)
    return AgentResponse.model_validate(agent)


@router.get("/", response_model=list[AgentResponse])
async def list_agents(
    status: AgentStatus | None = None,
    limit: int = 50,
    offset: int = 0,
    db: AsyncSession = Depends(get_db),
) -> list[AgentResponse]:
    query = select(Agent).limit(limit).offset(offset).order_by(Agent.created_at.desc())
    if status:
        query = query.where(Agent.status == status)
    result = await db.execute(query)
    agents = result.scalars().all()
    return [AgentResponse.model_validate(a) for a in agents]


@router.patch("/{agent_id}/suspend")
async def suspend_agent(
    agent_id: str,
    reason: str,
    db: AsyncSession = Depends(get_db),
) -> dict:
    result = await db.execute(select(Agent).where(Agent.id == agent_id))
    agent = result.scalar_one_or_none()
    if not agent:
        raise AgentNotFoundError(agent_id)

    agent.status = AgentStatus.SUSPENDED
    agent.updated_at = datetime.now(timezone.utc)
    await db.flush()

    logger.warning("agent_suspended", agent_id=agent_id, reason=reason)
    return {"agent_id": agent_id, "status": "suspended", "reason": reason}