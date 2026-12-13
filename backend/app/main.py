from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app import models  # noqa: F401  (registers tables)
from app.config import settings
from app.db import Base, SessionLocal, engine
from app.routers import cases, intake, judgments, legislation
from app.seed import seed_demo


@asynccontextmanager
async def lifespan(_: FastAPI):
    # Fine for a demo; switch to Alembic migrations once the schema settles.
    Base.metadata.create_all(engine)
    if settings.demo_seed:
        with SessionLocal() as db:
            seed_demo(db)
    yield


app = FastAPI(title=f"{settings.product_name} API", lifespan=lifespan)
app.add_middleware(intake.IntakeSizeLimit)  # inside CORS, so the browser can read a refusal
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(cases.router)
app.include_router(legislation.router)
app.include_router(intake.router)
app.include_router(judgments.router)


@app.get("/health")
def health():
    # extraction tells the UI whether assessments use the model or the keyword stub.
    return {
        "status": "ok",
        "product": settings.product_name,
        "extraction": settings.llm_provider,
        "demo": settings.demo_seed,
    }
