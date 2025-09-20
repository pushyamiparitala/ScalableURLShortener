from fastapi import APIRouter, Depends, HTTPException, status

from app.api import schemas
from app.api.dependencies import enforce_rate_limit, get_url_service
from app.core.config import get_settings
from app.services.url_service import ShortCodeCollisionError, URLService

router = APIRouter()
settings = get_settings()


@router.post(
    "/urls",
    response_model=schemas.ShortUrlResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(enforce_rate_limit)],
)
async def create_short_url(
    payload: schemas.CreateShortUrlRequest,
    service: URLService = Depends(get_url_service),
) -> schemas.ShortUrlResponse:
    try:
        entity = await service.create_short_url(payload)
    except ShortCodeCollisionError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    return schemas.ShortUrlResponse(
        short_code=entity.short_code,
        original_url=entity.original_url,
        short_url=f"{settings.base_url}/{entity.short_code}",
        created_at=entity.created_at,
        expires_at=entity.expires_at,
        hit_count=entity.hit_count,
    )


@router.get(
    "/urls/{short_code}",
    response_model=schemas.ShortUrlResponse,
)
async def get_url_metadata(
    short_code: str,
    service: URLService = Depends(get_url_service),
) -> schemas.ShortUrlResponse:
    entity = await service.get_metadata(short_code)
    if not entity:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Short code not found")

    return schemas.ShortUrlResponse(
        short_code=entity.short_code,
        original_url=entity.original_url,
        short_url=f"{settings.base_url}/{entity.short_code}",
        created_at=entity.created_at,
        expires_at=entity.expires_at,
        hit_count=entity.hit_count,
    )


@router.get(
    "/urls/{short_code}/resolve",
    response_model=schemas.ResolveResponse,
    dependencies=[Depends(enforce_rate_limit)],
)
async def resolve_short_code(
    short_code: str,
    service: URLService = Depends(get_url_service),
) -> schemas.ResolveResponse:
    original_url = await service.resolve_original_url(short_code)
    if not original_url:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Short code not found")
    return schemas.ResolveResponse(
        original_url=original_url,
        short_code=short_code,
    )
