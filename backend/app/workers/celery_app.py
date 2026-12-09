import logging
from threading import Event, Thread

from celery import Celery
from celery.signals import worker_ready, worker_shutdown
from redis import Redis
from redis.exceptions import RedisError

from app.core.config import settings

logger = logging.getLogger(__name__)
celery = Celery("dataforge", broker=settings().redis_url)
celery.conf.update(
    accept_content=["json"], task_serializer="json", result_serializer="json",
    task_ignore_result=True, task_acks_late=True, worker_prefetch_multiplier=1,
    task_soft_time_limit=1740, task_time_limit=1800, broker_connection_retry_on_startup=True,
    broker_transport_options={"visibility_timeout": 3600, "socket_connect_timeout": 3, "socket_timeout": 3},
    timezone="UTC",
    beat_schedule={"dispatch-and-reconcile": {"task": "dataforge.tick", "schedule": 20.0}},
)
stop = Event()


@celery.task(name="dataforge.execute")
def execute_task(job_id):
    from app.services.jobs import execute
    execute(job_id)


@celery.task(name="dataforge.tick", soft_time_limit=45, time_limit=60)
def tick():
    from app.services.jobs import reconcile
    from app.services.pipelines import schedule_due
    reconcile()
    schedule_due()


@worker_ready.connect
def start_heartbeat(**_kwargs):
    def heartbeat():
        with Redis.from_url(settings().redis_url, socket_connect_timeout=3, socket_timeout=3) as redis:
            while not stop.is_set():
                try:
                    redis.set("dataforge:worker:heartbeat", "1", ex=45)
                except RedisError:
                    logger.warning("Unable to publish worker heartbeat")
                stop.wait(15)

    stop.clear()
    Thread(target=heartbeat, name="dataforge-heartbeat", daemon=True).start()


@worker_shutdown.connect
def stop_heartbeat(**_kwargs):
    stop.set()
