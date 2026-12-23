from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ROOT / ".env", extra="ignore")

    database_url: str = "postgresql://localhost:5432/datadetective"
    readonly_database_url: str = (
        "postgresql://datadetective_reader@localhost:5432/datadetective"
    )
    llm_provider: str = "ollama"
    llm_model: str = "gemma3"


settings = Settings()
