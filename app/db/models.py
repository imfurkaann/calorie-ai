"""
CaloriAI — Database Models
============================
SQLAlchemy ORM models for all database tables.
All models use UUID primary keys and TIMESTAMPTZ for timezone-aware timestamps.
"""

import enum
import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


# ──────────────────────────────────────────────────────────────
# Enums
# ──────────────────────────────────────────────────────────────

class AnalysisStatus(str, enum.Enum):
    PENDING = "pending"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"


class UserPlan(str, enum.Enum):
    FREE = "free"
    PRO = "pro"
    ENTERPRISE = "enterprise"


# ──────────────────────────────────────────────────────────────
# User Model
# ──────────────────────────────────────────────────────────────

class User(Base):
    """
    API key-based user accounts.
    Raw API keys are NEVER stored — only their bcrypt hashes.
    """
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    # The API key hash — used for verification (raw key shown only once at creation)
    api_key_hash: Mapped[str] = mapped_column(String(128), unique=True, nullable=False)
    # Store the prefix (e.g. "cai_abc12...") for user identification without exposing the full key
    api_key_prefix: Mapped[str] = mapped_column(String(20), nullable=False)
    plan: Mapped[UserPlan] = mapped_column(
        Enum(UserPlan), default=UserPlan.FREE, nullable=False
    )
    daily_limit: Mapped[int] = mapped_column(Integer, default=50, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    last_seen: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # Relationships
    analyses: Mapped[list["FoodAnalysis"]] = relationship(
        "FoodAnalysis", back_populates="user", cascade="all, delete-orphan"
    )

    def __repr__(self) -> str:
        return f"<User id={self.id} prefix={self.api_key_prefix} plan={self.plan}>"


# ──────────────────────────────────────────────────────────────
# Food Analysis Model
# ──────────────────────────────────────────────────────────────

class FoodAnalysis(Base):
    """
    The main analysis record created for each image submission.
    Tracks the full lifecycle from upload through AI analysis to final result.
    """
    __tablename__ = "food_analyses"
    __table_args__ = (
        Index("ix_food_analyses_user_id", "user_id"),
        Index("ix_food_analyses_task_id", "task_id", unique=True),
        Index("ix_food_analyses_image_hash", "image_hash"),  # Duplicate detection
        Index("ix_food_analyses_created_at", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    # Celery task ID for async status polling
    task_id: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    status: Mapped[AnalysisStatus] = mapped_column(
        Enum(AnalysisStatus), default=AnalysisStatus.PENDING, nullable=False
    )

    # Image metadata (no raw image stored — privacy-first)
    image_hash: Mapped[str | None] = mapped_column(String(128), nullable=True)
    image_size_bytes: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    image_format: Mapped[str | None] = mapped_column(String(20), nullable=True)

    # User-provided context
    meal_context: Mapped[str | None] = mapped_column(String(50), nullable=True)
    language: Mapped[str] = mapped_column(String(5), default="tr", nullable=False)

    # AI processing details
    model_used: Mapped[str | None] = mapped_column(String(60), nullable=True)
    processing_time_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    ai_prompt_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    ai_completion_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)

    # Results
    total_calories: Mapped[float | None] = mapped_column(Float, nullable=True)
    confidence_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    confidence_min_calories: Mapped[float | None] = mapped_column(Float, nullable=True)
    confidence_max_calories: Mapped[float | None] = mapped_column(Float, nullable=True)

    # Full JSON results (stored as JSON for engine compatibility)
    raw_ai_response: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    final_result: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Timestamps
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # Relationships
    user: Mapped["User | None"] = relationship("User", back_populates="analyses")
    food_items: Mapped[list["DetectedFoodItem"]] = relationship(
        "DetectedFoodItem", back_populates="analysis", cascade="all, delete-orphan"
    )

    def __repr__(self) -> str:
        return f"<FoodAnalysis id={self.id} status={self.status} calories={self.total_calories}>"


# ──────────────────────────────────────────────────────────────
# Detected Food Item Model
# ──────────────────────────────────────────────────────────────

class DetectedFoodItem(Base):
    """
    Individual food items detected within a single analysis.
    Linked to USDA FDC database where possible for nutritional accuracy.
    """
    __tablename__ = "detected_food_items"
    __table_args__ = (
        Index("ix_food_items_analysis_id", "analysis_id"),
        Index("ix_food_items_usda_fdc_id", "usda_fdc_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    analysis_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("food_analyses.id", ondelete="CASCADE"), nullable=False
    )

    # Food identification
    food_name: Mapped[str] = mapped_column(String(250), nullable=False)  # Localized (Turkish)
    food_name_en: Mapped[str | None] = mapped_column(String(250), nullable=True)
    usda_fdc_id: Mapped[int | None] = mapped_column(Integer, nullable=True)  # USDA database link
    usda_verified: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    # Portion estimation
    estimated_weight_g: Mapped[float | None] = mapped_column(Float, nullable=True)
    portion_description: Mapped[str | None] = mapped_column(String(150), nullable=True)
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)

    # Nutritional values (per detected portion)
    calories_kcal: Mapped[float | None] = mapped_column(Float, nullable=True)
    protein_g: Mapped[float | None] = mapped_column(Float, nullable=True)
    carbs_g: Mapped[float | None] = mapped_column(Float, nullable=True)
    fat_g: Mapped[float | None] = mapped_column(Float, nullable=True)
    fiber_g: Mapped[float | None] = mapped_column(Float, nullable=True)
    sugar_g: Mapped[float | None] = mapped_column(Float, nullable=True)
    sodium_mg: Mapped[float | None] = mapped_column(Float, nullable=True)
    saturated_fat_g: Mapped[float | None] = mapped_column(Float, nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    # Relationships
    analysis: Mapped["FoodAnalysis"] = relationship("FoodAnalysis", back_populates="food_items")

    def __repr__(self) -> str:
        return f"<FoodItem name={self.food_name} calories={self.calories_kcal}>"


# ──────────────────────────────────────────────────────────────
# Nutrition Cache Model
# ──────────────────────────────────────────────────────────────

class NutrientCache(Base):
    """
    Cache layer for USDA FDC API responses.
    Prevents redundant API calls for the same food items and
    helps stay within the 1000 req/hour rate limit.
    """
    __tablename__ = "nutrient_cache"

    food_name_normalized: Mapped[str] = mapped_column(
        String(250), primary_key=True
    )
    usda_fdc_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    nutrient_data: Mapped[dict] = mapped_column(JSON, nullable=False)
    data_source: Mapped[str] = mapped_column(String(30), default="usda", nullable=False)
    cached_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    def __repr__(self) -> str:
        return f"<NutrientCache food={self.food_name_normalized} source={self.data_source}>"
