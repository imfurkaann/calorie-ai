"""
CaloriAI — Cleanup Task
=========================
Periodic maintenance tasks for database hygiene.
"""

from datetime import datetime, timedelta, timezone

from celery.utils.log import get_task_logger

from app.tasks.celery_app import celery_app

logger = get_task_logger(__name__)


@celery_app.task(name="app.tasks.cleanup_task.cleanup_old_pending_tasks")
def cleanup_old_pending_tasks() -> dict:
    """
    Mark analyses that have been stuck in 'pending' or 'processing'
    state for too long as 'failed'. This prevents ghost tasks from
    clogging the history.
    """
    import asyncio
    from datetime import datetime, timedelta, timezone
    from sqlalchemy import update, and_
    from app.db.base import AsyncSessionFactory
    from app.db.models import FoodAnalysis, AnalysisStatus

    async def _cleanup():
        cutoff_time = datetime.now(tz=timezone.utc) - timedelta(hours=1)
        async with AsyncSessionFactory() as session:
            result = await session.execute(
                update(FoodAnalysis)
                .where(
                    and_(
                        FoodAnalysis.status.in_([
                            AnalysisStatus.PENDING,
                            AnalysisStatus.PROCESSING,
                        ]),
                        FoodAnalysis.created_at < cutoff_time,
                    )
                )
                .values(
                    status=AnalysisStatus.FAILED,
                    error_message="Task timed out during processing.",
                    completed_at=datetime.now(tz=timezone.utc),
                )
            )
            await session.commit()
            return result.rowcount

    try:
        loop = asyncio.new_event_loop()
        count = loop.run_until_complete(_cleanup())
        loop.close()
        logger.info(f"Cleanup completed: {count} stale tasks marked as failed.")
        return {"cleaned_up": count}
    except Exception as exc:
        logger.error(f"Cleanup task failed: {exc}")
        return {"error": str(exc)}
