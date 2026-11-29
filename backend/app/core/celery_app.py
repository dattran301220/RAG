from celery import Celery
from app.core.config import settings

# Khởi tạo đối tượng Celery ứng dụng
celery_app = Celery(
    "academic_rag_worker",
    broker=settings.CELERY_BROKER_URL,
    backend=settings.CELERY_RESULT_BACKEND,
    include=["app.workers.ingestion"],
)

# Cấu hình tối ưu và bảo mật cho Celery
celery_app.conf.update(
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    timezone="Asia/Ho_Chi_Minh",
    enable_utc=True,
    task_track_started=True,
    task_acks_late=True,
    worker_prefetch_multiplier=1,
)
