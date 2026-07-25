"""Public, read-only model card endpoint."""
from fastapi import APIRouter

from api.ml.model_registry import model_registry

router = APIRouter(prefix="/model-info", tags=["model-info"])


@router.get("")
def get_model_info() -> dict:
    return model_registry()
