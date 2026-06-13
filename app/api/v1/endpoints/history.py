"""
CaloriAI — History Endpoint
==============================
GET /api/v1/history — Retrieve analysis history for authenticated users.
"""

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.deps import get_db
from app.db.models import DetectedFoodItem, FoodAnalysis
from app.schemas.analysis import AnalysisHistoryItem, AnalysisHistoryResponse, PaginationMeta

router = APIRouter(prefix="/history", tags=["History"])


@router.get(
    "",
    response_model=AnalysisHistoryResponse,
    summary="Get food analysis history",
    description="Returns a paginated list of past food analyses.",
)
async def get_history(
    page: int = Query(default=1, ge=1, description="Page number"),
    page_size: int = Query(default=20, ge=1, le=100, description="Items per page"),
    db: AsyncSession = Depends(get_db),
) -> AnalysisHistoryResponse:
    """Get paginated analysis history."""
    offset = (page - 1) * page_size

    # Count total
    count_result = await db.execute(
        select(func.count(FoodAnalysis.id))
    )
    total = count_result.scalar_one()

    # Fetch page
    result = await db.execute(
        select(FoodAnalysis)
        .order_by(FoodAnalysis.created_at.desc())
        .limit(page_size)
        .offset(offset)
    )
    analyses = result.scalars().all()

    items = []
    for analysis in analyses:
        # Count food items
        count_res = await db.execute(
            select(func.count(DetectedFoodItem.id)).where(
                DetectedFoodItem.analysis_id == analysis.id
            )
        )
        item_count = count_res.scalar_one()

        items.append(
            AnalysisHistoryItem(
                analysis_id=str(analysis.id),
                task_id=analysis.task_id,
                status=analysis.status.value,
                total_calories=analysis.total_calories,
                meal_context=analysis.meal_context,
                confidence_score=analysis.confidence_score,
                food_item_count=item_count,
                created_at=analysis.created_at,
            )
        )

    import math
    return AnalysisHistoryResponse(
        data=items,
        meta=PaginationMeta(
            total=total,
            page=page,
            page_size=page_size,
            total_pages=max(1, math.ceil(total / page_size)),
        ),
    )
