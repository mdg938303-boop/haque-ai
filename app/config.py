from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
    database_url: str = "sqlite:///./haque_ai.db"
    secret_key: str = "CHANGE_THIS_SECRET_BEFORE_DEPLOY"
    session_cookie: str = "haque_ai_session"
    session_days: int = 7
    environment: str = "development"
    session_https_only: bool = True
    login_rate_limit: int = 8
    login_rate_window_seconds: int = 300
    backup_dir: str = "backups"
    backup_retention_days: int = 14
    meta_app_id: str = ""
    meta_app_secret: str = ""
    meta_verify_token: str = ""
    meta_graph_version: str = "v27.0"
    meta_redirect_uri: str = ""
    payment_bkash_numbers: str = ""
    payment_nagad_numbers: str = ""
    payment_rocket_numbers: str = ""
    # Platform AI defaults; keys should be entered in the encrypted Admin AI settings panel.
    platform_ai_provider: str = "gemini"
    platform_ai_model: str = "gemini-3.5-flash-lite"
    platform_ai_api_key: str = ""
    openai_api_key: str = ""  # legacy fallback only
    openai_model: str = "gpt-4o-mini"
    token_encryption_key: str = ""
    ai_system_prompt: str = "You are a helpful customer support assistant. Reply briefly and politely in the customer's language. Never invent prices, stock, delivery promises, or policies."

settings = Settings()
