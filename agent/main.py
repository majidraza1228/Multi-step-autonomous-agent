"""FastAPI application factory for the agent service."""
from __future__ import annotations

from fastapi import FastAPI

from agent.routes.agent import router as agent_router
from agent.routes.evals import router as evals_router
from agent.store import reset_store
from agent.graph import reset_graph


def build_app() -> FastAPI:
    """Wire routes, store, tracer, and graph into a FastAPI app."""
    # Reset per-app singletons so each test gets a clean state
    reset_store()
    reset_graph()

    app = FastAPI(title="Agent Service", version="0.1.0")

    app.include_router(agent_router)
    app.include_router(evals_router)

    @app.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    return app


# Production entrypoint
app = build_app()
