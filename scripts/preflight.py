"""Deployment preflight checks for HAQUE AI BUSINESS OS."""
import sys
from cryptography.fernet import Fernet
from sqlalchemy import text
from app.config import settings
from app.db import engine

def main():
    errors, warnings = [], []
    if settings.environment.lower() == "production":
        if len(settings.secret_key) < 32 or settings.secret_key == "CHANGE_THIS_SECRET_BEFORE_DEPLOY":
            errors.append("SECRET_KEY must be a unique random value of at least 32 characters.")
        if not settings.session_https_only:
            errors.append("SESSION_HTTPS_ONLY must be true in production.")
    if settings.token_encryption_key:
        try:
            Fernet(settings.token_encryption_key.encode())
        except Exception:
            errors.append("TOKEN_ENCRYPTION_KEY is not a valid Fernet key.")
    else:
        warnings.append("TOKEN_ENCRYPTION_KEY is missing; Page tokens and saved AI keys cannot be encrypted.")
    meta_values = [settings.meta_app_id, settings.meta_app_secret, settings.meta_verify_token, settings.meta_redirect_uri]
    if any(meta_values) and not all(meta_values):
        errors.append("Meta configuration is incomplete; set App ID, App Secret, Verify Token and Redirect URI together.")
    if not all(meta_values):
        warnings.append("Meta integration is not fully configured; Facebook OAuth/webhooks will not be live.")
    elif not settings.token_encryption_key:
        errors.append("Meta is configured but TOKEN_ENCRYPTION_KEY is missing; Page tokens cannot be stored safely.")
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
    except Exception as exc:
        errors.append(f"Database connection failed ({type(exc).__name__}).")
    try:
        # Query through SQLAlchemy text to avoid exposing stored credentials.
        with engine.connect() as conn:
            row = conn.execute(text("SELECT 1 FROM platform_ai_settings WHERE enabled = TRUE AND api_key_ciphertext <> '' LIMIT 1")).first()
        ai_ready = bool(row) or bool(settings.platform_ai_api_key or settings.openai_api_key or __import__("os").getenv("GEMINI_API_KEY") or __import__("os").getenv("CLAUDE_API_KEY"))
    except Exception:
        ai_ready = bool(settings.platform_ai_api_key or settings.openai_api_key or __import__("os").getenv("GEMINI_API_KEY") or __import__("os").getenv("CLAUDE_API_KEY"))
    if not ai_ready:
        warnings.append("No platform AI key was detected. Add a provider key in Super Admin AI Settings or Render Environment.")
    for item in warnings:
        print("WARNING:", item)
    for item in errors:
        print("ERROR:", item)
    if errors:
        print(f"Preflight failed: {len(errors)} error(s), {len(warnings)} warning(s).")
        return 1
    print(f"Preflight passed with {len(warnings)} warning(s).")
    return 0

if __name__ == "__main__":
    sys.exit(main())
