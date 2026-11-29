"""How reviews are checked for spoilers (US-14). The review itself is under /library/{id}/review."""
from fastapi import APIRouter, Depends

from app.api.deps import get_current_user
from app.models.entities import User
from app.schemas.review import SpoilerCheckResponse
from app.services import review_service

router = APIRouter(prefix="/reviews", tags=["Reviews"])


@router.get("/spoiler-check", response_model=SpoilerCheckResponse)
def get_spoiler_check(current_user: User = Depends(get_current_user)):
    """True when a saved review is sent to OpenAI for the spoiler check: `OPENAI_API_KEY` is set
    and `SPOILER_PROVIDER` is `openai`. The review form shows a notice only then (#416)."""
    return SpoilerCheckResponse(uses_openai=review_service.uses_openai())
