from datetime import datetime, timezone
from sqlalchemy import String, DateTime, Enum, Text
from sqlalchemy.orm import Mapped, mapped_column
import enum
from app.database import Base


class AgentStatus(str, enum.Enum):
    ACTIVE = "active"
    SUSPENDED = "suspended"
    REVOKED = "revoked"
    PENDING = "pending"


class CertificationLevel(str, enum.Enum):
    STANDARD = "standard"
    INSTITUTIONAL = "institutional"
    REGULATORY = "regulatory"


class Agent(Base):
    __tablename__ = "agents"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    owner_did: Mapped[str] = mapped_column(String(500), nullable=False, index=True)
    hedera_account_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    hcs_topic_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    hts_badge_token_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    hts_badge_serial: Mapped[int | None] = mapped_column(nullable=True)
    status: Mapped[AgentStatus] = mapped_column(
        Enum(AgentStatus), default=AgentStatus.PENDING, nullable=False, index=True
    )
    certification_level: Mapped[CertificationLevel] = mapped_column(
        Enum(CertificationLevel), default=CertificationLevel.STANDARD, nullable=False
    )
    policy_ruleset: Mapped[str | None] = mapped_column(Text, nullable=True)
    violation_count: Mapped[int] = mapped_column(default=0, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc)
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)