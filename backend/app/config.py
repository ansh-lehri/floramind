"""Application configuration using Pydantic Settings."""

from functools import lru_cache
from typing import Optional

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class RateLimitSettings(BaseSettings):
    """All rate limit settings - configurable via env vars or .env file."""

    model_config = SettingsConfigDict(env_prefix="", extra="ignore")

    # Anonymous user limits
    ANON_CHAT_LIMIT: int = Field(
        default=2,
        description="Total chats allowed for anonymous users (lifetime, not daily)",
    )
    ANON_TOKEN_TTL_DAYS: int = Field(
        default=7,
        description="Days before anonymous session cookie expires",
    )
    ANON_MAX_TOKENS_PER_IP: int = Field(
        default=5,
        description="Max anonymous tokens per IP (abuse prevention)",
    )

    # Free tier (Google SSO) limits
    FREE_DAILY_LIMIT: int = Field(
        default=5,
        description="Chats per day for free registered users",
    )

    # Premium tier limits
    PREMIUM_DAILY_LIMIT: Optional[int] = Field(
        default=None,
        description="Chats per day for premium users (None = unlimited)",
    )

    # API rate limiting (per minute)
    API_RATE_LIMIT_REQUESTS: int = Field(
        default=100,
        description="Max API requests per minute per user",
    )
    API_RATE_LIMIT_WINDOW: int = Field(
        default=60,
        description="Rate limit window in seconds",
    )

    # Upload limits
    MAX_UPLOAD_SIZE_MB: int = Field(
        default=10,
        description="Maximum file upload size in MB",
    )
    UPLOAD_EXPIRY_HOURS: int = Field(
        default=1,
        description="Hours before unattached uploads expire",
    )


class Settings(BaseSettings):
    """Main application settings."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # App
    APP_NAME: str = "PlantGenie"
    APP_ENV: str = "development"
    DEBUG: bool = False
    FRONTEND_URL: str = "http://localhost:5173"
    SESSION_SECRET: str = ""

    # Database
    DATABASE_URL: str = "mysql+aiomysql://root:Lehri%40525@localhost:3306/plantgenie"

    # Redis
    REDIS_URL: str = "redis://localhost:6379/0"

    # JWT
    JWT_SECRET: str = "change-this-secret-in-production"
    JWT_ALGORITHM: str = "HS256"
    JWT_EXPIRE_MINUTES: int = 30
    JWT_REFRESH_EXPIRE_DAYS: int = 7

    # Google OAuth
    GOOGLE_CLIENT_ID: str = ""
    GOOGLE_CLIENT_SECRET: str = ""
    GOOGLE_REDIRECT_URI: str = ""

    # Storage
    # Supported: "local", "aws", "gcp", "mysql" (legacy "s3" accepted as alias for aws)
    STORAGE_TYPE: str = "local"
    AWS_ACCESS_KEY_ID: str = ""
    AWS_SECRET_ACCESS_KEY: str = ""
    AWS_BUCKET_NAME: str = ""
    AWS_REGION: str = "us-east-1"
    CDN_URL: str = ""
    GCP_BUCKET_NAME: str = ""
    GCP_PROJECT_ID: str = ""
    GCP_REGION: str = ""
    GCP_CREDENTIALS_JSON: str = ""
    GCP_CREDENTIALS_FILE: str = ""
    LOCAL_STORAGE_PATH: str = "./uploads"

    # Image Path Resolver
    IMAGE_CACHE_DIR: str = "./uploads/cache"
    # Local directory where remote images (S3, MySQL) are downloaded to.
    # For STORAGE_TYPE=local this is unused — images are already on disk.
    IMAGE_CACHE_TTL_HOURS: int = 24
    # Hours to keep remotely-fetched images in the local cache before eviction.

    # AI
    OPENAI_API_KEY: str = ""
    LLM_MODEL: str = "gpt-4-turbo"
    AI_MOCK_MODE: bool = True  # Set to True to use mock responses instead of real AI
    CONTEXT_WINDOW_MESSAGES: int = 10  # Number of prior messages to include in AI context
    INTELLIGENCE_CONFIG_PATH: str = ""

    # Agent Event Bridge
    AGENT_EVENT_CHANNEL_PATTERN: str = "events:{session_id}"
    # Pattern for the Redis PubSub channel the LangGraph supervisor publishes to.
    # {session_id} is replaced with the conversation_id at runtime.
    AGENT_EVENT_BRIDGE_VISIBILITY: str = "user"
    # Only events with this visibility value are forwarded to WebSocket clients.
    # agent_event_handler.EventVisibility values: "user", "debug", "internal".

    # Image Analysis
    IMAGE_ANALYSIS_ENABLED: bool = False  # Enable Replicate-based image analysis
    REPLICATE_API_TOKEN: str = ""
    REPLICATE_DEPTH_MODEL: str = "depth-anything/depth-anything:4e73dcc79c0e67d55c9d71203a51df7b66e21d7a553834a72d1f02deba8af70a"
    IMAGE_ANALYSIS_CACHE_TTL: int = 604800  # 7 days in seconds

    # CORS
    CORS_ORIGINS: list[str] = ["http://localhost:5173", "http://localhost:3000"]
    AUTH_COOKIE_SECURE: bool = False
    AUTH_COOKIE_SAMESITE: str = "lax"
    ACCESS_COOKIE_NAME: str = "access_token"
    REFRESH_COOKIE_NAME: str = "refresh_token"

    # Rate limits
    ANON_CHAT_LIMIT: int = 2
    ANON_TOKEN_TTL_DAYS: int = 7
    ANON_MAX_TOKENS_PER_IP: int = 5
    FREE_DAILY_LIMIT: int = 5
    PREMIUM_DAILY_LIMIT: Optional[int] = None
    API_RATE_LIMIT_REQUESTS: int = 100
    API_RATE_LIMIT_WINDOW: int = 60
    MAX_UPLOAD_SIZE_MB: int = 10
    UPLOAD_EXPIRY_HOURS: int = 1

    @property
    def rate_limits(self) -> RateLimitSettings:
        """Get rate limit settings as a nested object."""
        return RateLimitSettings(
            ANON_CHAT_LIMIT=self.ANON_CHAT_LIMIT,
            ANON_TOKEN_TTL_DAYS=self.ANON_TOKEN_TTL_DAYS,
            ANON_MAX_TOKENS_PER_IP=self.ANON_MAX_TOKENS_PER_IP,
            FREE_DAILY_LIMIT=self.FREE_DAILY_LIMIT,
            PREMIUM_DAILY_LIMIT=self.PREMIUM_DAILY_LIMIT,
            API_RATE_LIMIT_REQUESTS=self.API_RATE_LIMIT_REQUESTS,
            API_RATE_LIMIT_WINDOW=self.API_RATE_LIMIT_WINDOW,
            MAX_UPLOAD_SIZE_MB=self.MAX_UPLOAD_SIZE_MB,
            UPLOAD_EXPIRY_HOURS=self.UPLOAD_EXPIRY_HOURS,
        )

    @property
    def is_development(self) -> bool:
        return self.APP_ENV == "development"

    @property
    def is_production(self) -> bool:
        return self.APP_ENV == "production"

    @property
    def oauth_session_secret(self) -> str:
        return self.SESSION_SECRET or self.JWT_SECRET


@lru_cache
def get_settings() -> Settings:
    """Get cached settings instance."""
    return Settings()


# Global settings instance
settings = get_settings()
