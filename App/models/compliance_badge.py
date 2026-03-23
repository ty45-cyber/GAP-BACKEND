from datetime import datetime, timezone
from sqlalchemy import String, DateTime, Enum, Text, ForeignKey
from sqlalchemy.orm import Mapped, mapped_column
import enum
from app.database import Base


class BadgeStatus(str, enum.Enum):
    VALID = "valid"
    SUSPENDED = "suspended"
    REVOKED = "revoked"
    EXPIRED = "expired"


class ComplianceBadge(Base):
    __tablename__ = "compliance_badges"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    agent_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("agents.id", ondelete="CASCADE"), nullable=False, index=True
    )
    token_id: Mapped[str] = mapped_column(String(100), nullable=False)
    serial_number: Mapped[int] = mapped_column(nullable=False)
    status: Mapped[BadgeStatus] = mapped_column(
        Enum(BadgeStatus), default=BadgeStatus.VALID, nullable=False, index=True
    )
    certification_level: Mapped[str] = mapped_column(String(50), nullable=False)
    issuer_did: Mapped[str] = mapped_column(String(500), nullable=False)
    metadata_cid: Mapped[str | None] = mapped_column(String(500), nullable=True)
    suspended_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    issued_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc)
    )
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )