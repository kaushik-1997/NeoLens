from pydantic_settings import BaseSettings
from pydantic import Field
from pathlib import Path

class Settings(BaseSettings):
    neo4j_uri: str = Field("bolt://localhost:7687", alias="NEO4J_URI")
    neo4j_user: str = Field("neo4j", alias="NEO4J_USERNAME")
    neo4j_password: str = Field("test", alias="NEO4J_PASSWORD")
    upload_dir: str = Field("./data/uploads", alias="UPLOAD_DIR")
    embed_model: str = Field("all-MiniLM-L6-v2", alias="EMBED_MODEL")
    gemini_api_key: str | None = Field(default=None, alias="GEMINI_API_KEY")

    class Config:
        env_file = Path(__file__).parent.parent / ".env"
        extra = "ignore"

settings = Settings()