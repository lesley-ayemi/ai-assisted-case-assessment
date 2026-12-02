from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # backend/.env, found from this file so it loads whatever folder a script runs from.
    model_config = SettingsConfigDict(env_file=Path(__file__).resolve().parents[1] / ".env", extra="ignore")

    # Product naming lives in one place so a rename is a one-line change.
    product_name: str = "CaseIQ"
    assistant_name: str = "Lauretha"

    database_url: str = "postgresql+psycopg://caseiq:caseiq@localhost:5432/caseiq"
    upload_dir: str = "uploads"

    # "stub" swaps the model for a deterministic keyword extractor (e2e tests, keyless demos).
    llm_provider: Literal["anthropic", "stub"] = "anthropic"
    llm_model: str = "claude-opus-5-5"
    llm_effort: str = "high"
    # Read from backend/.env or the environment. The Anthropic SDK only looks at the
    # environment itself, so it is passed to the client explicitly.
    anthropic_api_key: str | None = None

    cors_origins: list[str] = ["http://localhost:3000"]

    # Load fictional demo cases into an empty database on startup (hosted demo).
    demo_seed: bool = False


settings = Settings()
