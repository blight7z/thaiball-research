"""
FastAPI application entry point for ThaiBall.

Run (from repo root):
    uvicorn api.main:app --reload --port 3001
"""
from __future__ import annotations

import logging
from secrets import compare_digest

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from api.core.config import get_settings
from api.ml.retrieval import RAG_VERSION
from api.routers import chat, compare, compatibility, experimental, explain, model_info, players, predict, recommendations, teams

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-7s %(name)s: %(message)s",
)
logger = logging.getLogger("api")


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="ThaiBall",
        description=(
            "Thai League recruitment decision support powered by Player-Team "
            "Tactical Requirement Fit V3.1, Learned Similarity V3, and evidence-grounded "
            "Scout Chat RAG. The final academic-demo scope excludes "
            "post-transfer outcome prediction."
        ),
        version="2.0.0",
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def require_deployment_token(request: Request, call_next):
        """Keep the free Render API private behind the authenticated web app."""
        public_paths = {"/health", "/ready"}
        if (
            settings.is_production
            and settings.require_deployment_token
            and request.url.path not in public_paths
        ):
            configured_token = settings.deployment_api_token
            if not configured_token:
                return JSONResponse(
                    status_code=503,
                    content={"detail": "Deployment access is not configured"},
                )
            supplied_token = request.headers.get("x-deployment-token", "")
            if not compare_digest(supplied_token, configured_token):
                return JSONResponse(
                    status_code=401,
                    content={"detail": "Unauthorized deployment access"},
                )
        return await call_next(request)

    app.include_router(teams.router)
    app.include_router(players.router)
    app.include_router(explain.router)
    app.include_router(chat.router)
    app.include_router(compatibility.router)
    app.include_router(model_info.router)
    if settings.enable_outcome_experiments:
        # Archived research surfaces are opt-in and disabled in the final demo.
        app.include_router(predict.router)
        app.include_router(recommendations.router)
        app.include_router(compare.router)
        app.include_router(experimental.router)

    @app.get("/", tags=["health"])
    def root():
        return {
            "app": "ThaiBall",
            "status": "ok",
            "gemini_enabled": settings.gemini_enabled,
            "compatibility_version": "attacker-fit-v3.1-tactical-only",
            "similarity_version": "attacker-similarity-v3",
            "similarity_model": "learned logistic pair classifier (Core23)",
            "scout_rag_version": RAG_VERSION,
            "value_screening_version": "recruitment-value-screening-v1",
            "final_scope": [
                "Tactical Requirement Fit V3.1",
                "Learned Similarity V3",
                "Scout Chat RAG",
            ],
            "outcome_experiments_enabled": settings.enable_outcome_experiments,
        }

    @app.get("/health", tags=["health"])
    def health():
        return {"status": "ok"}

    @app.get("/ready", tags=["health"])
    def readiness():
        """Application-level readiness used by production health checks."""
        from api import data
        from api.ml.learned_similarity import model_status as similarity_model_status

        similarity_status = similarity_model_status()
        checks = {
            "players_loaded": len(data.players()) > 0,
            "teams_loaded": len(data.teams()) > 0,
            "similarity_v3_loaded": bool(similarity_status["available"]),
            # Informational only: the deterministic RAG fallback remains usable
            # when Gemini is not configured.
            "gemini_configured": settings.gemini_enabled,
            "deployment_access_configured": (
                not settings.require_deployment_token
                or bool(settings.deployment_api_token)
            ),
        }
        required_checks = ["players_loaded", "teams_loaded", "similarity_v3_loaded"]
        if settings.require_deployment_token:
            required_checks.append("deployment_access_configured")
        if settings.enable_outcome_experiments:
            from api.core.model_loader import load_bundle
            from api.ml.epl_outcome import epl_model_status

            bundle = load_bundle()
            epl_status = epl_model_status()
            checks["legacy_outcome_models_loaded"] = not bundle.is_mock
            checks["epl_outcome_models_loaded"] = bool(epl_status["available"])
            if settings.require_real_models:
                required_checks.append("legacy_outcome_models_loaded")
            if settings.require_epl_models:
                required_checks.append("epl_outcome_models_loaded")
        ready = all(checks[name] for name in required_checks)
        payload = {
            "status": "ready" if ready else "not_ready",
            "environment": settings.app_env,
            "checks": checks,
            "required_checks": required_checks,
            "optional_services": {
                "gemini_model": settings.gemini_model if settings.gemini_enabled else None,
                "scout_chat_fallback_available": True,
            },
        }
        return JSONResponse(status_code=200 if ready else 503, content=payload)

    return app


app = create_app()


@app.on_event("startup")
def _startup_log() -> None:
    s = get_settings()
    logger.info(
        "Startup: env=%s | outcome_experiments=%s | gemini=%s | data_dir=%s",
        s.app_env,
        "enabled" if s.enable_outcome_experiments else "disabled",
        "enabled" if s.gemini_enabled else "disabled",
        s.data_path,
    )
