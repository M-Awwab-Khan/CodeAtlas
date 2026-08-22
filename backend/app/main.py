from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import auth, chat, docs, health, repositories, search, webhooks
from app.core.config import settings
from app.core.db import engine


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
    from app.services.indexer import reap_interrupted_syncs

    await reap_interrupted_syncs()
    yield
    await engine.dispose()


def create_app() -> FastAPI:
    app = FastAPI(
        title="CodeAtlas API",
        description=(
            "Ingests repositories and maintains a citation-verified documentation "
            "corpus and a hybrid retrieval index, incrementally kept consistent "
            "with the default branch."
        ),
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(health.router)
    app.include_router(auth.router)
    app.include_router(repositories.router)
    app.include_router(search.router)
    app.include_router(chat.router)
    app.include_router(docs.router)
    app.include_router(webhooks.router)

    return app


app = create_app()
