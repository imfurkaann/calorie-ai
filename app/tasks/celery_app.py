"""
CaloriAI — Celery Application Factory
=======================================
Configures and creates the Celery application instance.
Uses Redis as both the message broker and result backend.
"""

from celery import Celery

from app.core.config import settings

celery_app = Celery(
    "calori_tracker_ai",
    broker=settings.CELERY_BROKER_URL,
    backend=settings.CELERY_RESULT_BACKEND,
    include=[
        "app.tasks.analysis_task",
        "app.tasks.cleanup_task",
    ],
)

# ──────────────────────────────────────────────────────────────
# Celery Configuration
# ──────────────────────────────────────────────────────────────
celery_app.conf.update(
    # Eager mode (runs tasks synchronously without Redis)
    task_always_eager=settings.CELERY_TASK_ALWAYS_EAGER,

    # Serialization — JSON for compatibility and safety
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],

    # Timezone
    timezone="UTC",
    enable_utc=True,

    # Task execution limits
    task_soft_time_limit=settings.CELERY_TASK_SOFT_TIME_LIMIT,
    task_time_limit=settings.CELERY_TASK_HARD_TIME_LIMIT,

    # Result storage
    result_expires=3600,  # Store results for 1 hour

    # Retry configuration
    task_max_retries=settings.CELERY_TASK_MAX_RETRIES,
    task_acks_late=True,  # Acknowledge AFTER task completes (not before)

    # Worker settings
    worker_prefetch_multiplier=1,  # Process one task at a time per worker
    worker_max_tasks_per_child=100,  # Restart worker after 100 tasks (memory management)

    # Queue configuration — separate queues for priority routing
    task_queues={
        "high_priority": {"routing_key": "high"},
        "default": {"routing_key": "default"},
        "cleanup": {"routing_key": "cleanup"},
    },
    task_default_queue="default",
    task_routes={
        "app.tasks.analysis_task.analyze_food_image": {"queue": "default"},
        "app.tasks.cleanup_task.*": {"queue": "cleanup"},
    },

    # Redis visibility timeout — must be longer than the longest task
    broker_transport_options={
        "visibility_timeout": settings.CELERY_TASK_HARD_TIME_LIMIT + 60,
    },

    # Beat schedule for periodic tasks
    beat_schedule={
        "cleanup-old-analyses": {
            "task": "app.tasks.cleanup_task.cleanup_old_pending_tasks",
            "schedule": 3600.0,  # Every hour
        },
    },
)
