import logging

from fastapi import Depends, FastAPI, HTTPException, status
from fastapi.responses import RedirectResponse, Response
from prometheus_client import CollectorRegistry, CONTENT_TYPE_LATEST, Counter, generate_latest
from starlette.middleware.cors import CORSMiddleware
from starlette.requests import Request

from app.api import routes as url_routes
from app.api.dependencies import enforce_rate_limit, get_url_service
from app.core.config import get_settings
from app.services.url_service import URLService

logger = logging.getLogger(__name__)
settings = get_settings()

registry = CollectorRegistry()
request_counter = Counter(
    "http_requests_total",
    "Total HTTP requests",
    labelnames=("method", "path", "status"),
    registry=registry,
)

app = FastAPI(title=settings.app_name)
app.include_router(url_routes.router, prefix=settings.api_prefix)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def add_metrics(request: Request, call_next):
    response = await call_next(request)
    request_counter.labels(
        method=request.method,
        path=request.url.path,
        status=response.status_code,
    ).inc()
    return response


@app.get("/health", tags=["health"])  # pragma: no cover - trivial
async def health_check() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/metrics", tags=["monitoring"])  # pragma: no cover - trivial
async def metrics() -> Response:
    content = generate_latest(registry)
    return Response(content=content, media_type=CONTENT_TYPE_LATEST)


@app.get(
    "/{short_code}",
    include_in_schema=False,
    dependencies=[Depends(enforce_rate_limit)],
)
async def redirect_short_code(
    short_code: str,
    service: URLService = Depends(get_url_service),
) -> RedirectResponse:
    original_url = await service.resolve_original_url(short_code)
    if not original_url:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Short code not found")
    return RedirectResponse(url=original_url, status_code=status.HTTP_307_TEMPORARY_REDIRECT)
