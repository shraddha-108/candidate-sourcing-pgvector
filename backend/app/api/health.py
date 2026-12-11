"""GET /api/health: is the server running?"""

from fastapi import APIRouter

router = APIRouter(tags=["health"])


@router.get("/health")
def health() -> dict[str, str]:
    """Liveness only: does not touch the database (each query is a billed operation)."""
    return {"status": "ok"}
