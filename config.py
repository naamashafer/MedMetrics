import os
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
# Load .env file automatically if present
load_dotenv(BASE_DIR / ".env")

_DEFAULT_SECRET_KEY = "dev-secret-change-me"


class Config:
    SECRET_KEY = os.environ.get("SECRET_KEY", _DEFAULT_SECRET_KEY)
    JSON_SORT_KEYS = False

    # Set SQLALCHEMY_DATABASE_URI in .env. The Somee connection string stays out of git.
    SQLALCHEMY_DATABASE_URI = os.environ.get("SQLALCHEMY_DATABASE_URI", "")
    QUERY_DATABASE_URI = os.environ.get("QUERY_DATABASE_URI", SQLALCHEMY_DATABASE_URI)
    SQLALCHEMY_TRACK_MODIFICATIONS = False

    VECTOR_DB_URI = os.environ.get("VECTOR_DB_URI", str(BASE_DIR / "vector_store"))
    VECTOR_COLLECTION = os.environ.get("VECTOR_COLLECTION", "biomarkers")
    EMBEDDING_MODEL = os.environ.get("EMBEDDING_MODEL", "text-embedding-3-small")

    LLM_API_KEY = os.environ.get("LLM_API_KEY", "")
    LLM_MODEL = os.environ.get("LLM_MODEL", "gpt-4o-mini")
    AGENT_MAX_STEPS = int(os.environ.get("AGENT_MAX_STEPS", "8"))
    AGENT_TIMEOUT_SECONDS = int(os.environ.get("AGENT_TIMEOUT_SECONDS", "60"))

    LOG_LEVEL = os.environ.get("LOG_LEVEL", "INFO")


class DevelopmentConfig(Config):
    DEBUG = True
    LOG_LEVEL = os.environ.get("LOG_LEVEL", "DEBUG")


class TestingConfig(Config):
    TESTING = True
    SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
    QUERY_DATABASE_URI = "sqlite:///:memory:"
    VECTOR_DB_URI = ":memory:"
    LLM_API_KEY = os.environ.get("LLM_API_KEY", "test-llm-key")


class ProductionConfig(Config):
    DEBUG = False
    SECRET_KEY = os.environ.get("SECRET_KEY")


config_by_name = {
    "development": DevelopmentConfig,
    "testing": TestingConfig,
    "production": ProductionConfig,
}


def get_config(env_name=None):
    name = (env_name or os.environ.get("FLASK_ENV", "development")).lower()
    config_class = config_by_name.get(name)
    if config_class is None:
        raise ValueError(f"Unknown FLASK_ENV '{name}'. Expected one of: {', '.join(config_by_name)}")
    if config_class is ProductionConfig:
        secret_key = config_class.SECRET_KEY
        if not secret_key or secret_key == _DEFAULT_SECRET_KEY:
            raise RuntimeError("SECRET_KEY must be set to a non-default value in production")
    if config_class is not TestingConfig and not config_class.SQLALCHEMY_DATABASE_URI:
        raise RuntimeError("SQLALCHEMY_DATABASE_URI must be set in the environment or .env")
    return config_class
