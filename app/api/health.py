"""Health and readiness endpoints."""

from fastapi import APIRouter, Request, Response

router = APIRouter()


@router.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/ready")
def ready(request: Request, response: Response) -> dict:
    database_ok = request.app.state.product_store.ping()
    worker = getattr(request.app.state, "background_worker", None)
    worker_running = worker.is_running() if worker is not None else False
    worker_ok = worker is None or worker_running
    is_ready = database_ok and worker_ok
    if not is_ready:
        response.status_code = 503
    return {
        "status": "ready" if is_ready else "not_ready",
        "database": "ok" if database_ok else "error",
        "background_jobs": {
            "enabled": worker is not None,
            "worker_running": worker_running,
            "counts": worker.stats() if worker is not None else {},
        },
    }
