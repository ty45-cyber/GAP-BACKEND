from datetime import datetime, timezone
from sqlalchemy import String, DateTime, Enum, Text, Float, ForeignKey
from sqlalchemy.orm import Mapped, mapped_column
import enum
from app.database import Base


class IntentStatus(str, enum.Enum):
    PENDING = "pending"
    SUBMITTED = "submitted"
    CONFIRMED = "confirmed"
    REJECTED = "rejected"
    VIOLATION = "violation"


class RiskLevel(str, enum.Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class IntentLog(Base):
    __tablename__ = "intent_logs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    agent_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("agents.id", ondelete="CASCADE"), nullable=False, index=True
    )
    intent_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True, index=True)
    action_type: Mapped[str] = mapped_column(String(100), nullable=False)
    reasoning_summary: Mapped[str] = mapped_column(Text, nullable=False)
    payload_schema: Mapped[str] = mapped_column(Text, nullable=False)  # JSON
    value_usd: Mapped[float | None] = mapped_column(Float, nullable=True)
    target_protocol: Mapped[str | None] = mapped_column(String(200), nullable=True)
    risk_level: Mapped[RiskLevel] = mapped_column(
        Enum(RiskLevel), default=RiskLevel.LOW, nullable=False, index=True
    )
    status: Mapped[IntentStatus] = mapped_column(
        Enum(IntentStatus), default=IntentStatus.PENDING, nullable=False, index=True
    )
    hcs_sequence_number: Mapped[int | None] = mapped_column(nullable=True)
    hcs_consensus_timestamp: Mapped[str | None] = mapped_column(String(50), nullable=True)
    violation_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc)
    )