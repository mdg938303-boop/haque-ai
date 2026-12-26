"""Provider-independent AI engine for Gemini, OpenAI and Groq."""
from cryptography.fernet import Fernet, InvalidToken
import httpx
from fastapi import HTTPException
from sqlalchemy.orm import Session
from app.config import settings
from app.models import PlatformAISetting, UserAISetting

PROVIDERS={
    "gemini": {"default_model":"gemini-3.5-flash-lite"},
    "openai": {"default_model":"gpt-4o-mini"},
    "groq": {"default_model":"llama-3.3-70b-versatile"},
}

def _fernet():
    if not settings.token_encryption_key:
        raise RuntimeError("TOKEN_ENCRYPTION_KEY is not configured")
    return Fernet(settings.token_encryption_key.encode())

def encrypt_secret(value:str)->str:
    return _fernet().encrypt(value.encode()).decode()

def decrypt_secret(value:str)->str:
    if not value: return ""
    try: return _fernet().decrypt(value.encode()).decode()
    except InvalidToken: raise RuntimeError("Saved AI API key cannot be decrypted; check TOKEN_ENCRYPTION_KEY")

def get_platform_config(db:Session):
    row=db.query(PlatformAISetting).order_by(PlatformAISetting.id.asc()).first()
    if row:
        return row.provider,row.model,decrypt_secret(row.api_key_ciphertext),row.enabled
    return settings.platform_ai_provider,settings.platform_ai_model,settings.platform_ai_api_key,True

def resolve_config(db:Session,user_id:int):
    user=db.query(UserAISetting).filter_by(user_id=user_id).first()
    if user and user.mode=="own_key":
        return user.provider,user.model,decrypt_secret(user.api_key_ciphertext),user.enabled,"customer"
    provider,model,key,enabled=get_platform_config(db)
    # Backward compatibility for installations that only configured the old OpenAI env vars.
    if not key and settings.openai_api_key:
        return "openai",settings.openai_model,settings.openai_api_key,enabled,"platform"
    return provider,model,key,enabled,"platform"

async def generate_reply(db:Session,user_id:int,system_prompt:str,user_text:str):
    provider,model,key,enabled,source=resolve_config(db,user_id)
    if not enabled or not key or provider not in PROVIDERS: return None
    system_prompt=(system_prompt or "You are a helpful customer support assistant.")[:12000]
    user_text=(user_text or "")[:6000]
    headers={"Content-Type":"application/json"}
    async with httpx.AsyncClient(timeout=35) as client:
        if provider=="gemini":
            url=f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
            response=await client.post(url,params={"key":key},json={"systemInstruction":{"parts":[{"text":system_prompt}]},"contents":[{"role":"user","parts":[{"text":user_text}]}],"generationConfig":{"temperature":0.3,"maxOutputTokens":350}})
            if response.status_code!=200: return None
            parts=response.json().get("candidates",[{}])[0].get("content",{}).get("parts",[])
            return "\n".join(p.get("text","") for p in parts if p.get("text")) or None
        base="https://api.openai.com/v1/chat/completions" if provider=="openai" else "https://api.groq.com/openai/v1/chat/completions"
        response=await client.post(base,headers={**headers,"Authorization":f"Bearer {key}"},json={"model":model,"messages":[{"role":"system","content":system_prompt},{"role":"user","content":user_text}],"temperature":0.3,"max_tokens":350})
        if response.status_code!=200: return None
        return response.json().get("choices",[{}])[0].get("message",{}).get("content") or None
