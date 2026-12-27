from datetime import datetime, timezone
from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session
from app.db import get_db
from app.models import UserAISetting, PlatformAISetting
from app.security import get_current_user
from app.ai_engine import PROVIDERS, encrypt_secret, decrypt_secret, resolve_config
import httpx

router=APIRouter()
templates=Jinja2Templates(directory="app/templates")

def admin_only(user):
    if user.role!="admin": raise HTTPException(403,"Admin access required")

@router.get("/ai-settings",response_class=HTMLResponse)
def customer_ai_page(request:Request,user=Depends(get_current_user),db:Session=Depends(get_db)):
    setting=db.query(UserAISetting).filter_by(user_id=user.id).first()
    return templates.TemplateResponse("ai_settings.html",{"request":request,"user":user,"setting":setting,"providers":PROVIDERS,"admin":False,"has_key":bool(setting and setting.api_key_ciphertext)})

@router.post("/ai-settings")
def customer_ai_save(mode:str=Form("platform"),provider:str=Form("gemini"),model:str=Form("gemini-3.5-flash-lite"),api_key:str=Form(""),enabled:str=Form("yes"),user=Depends(get_current_user),db:Session=Depends(get_db)):
    if mode not in ("platform","own_key"): raise HTTPException(400,"Invalid AI mode")
    if provider not in PROVIDERS: raise HTTPException(400,"Unsupported provider")
    if mode=="own_key" and not (api_key.strip() or (db.query(UserAISetting).filter_by(user_id=user.id).first() or UserAISetting(user_id=user.id)).api_key_ciphertext):
        raise HTTPException(400,"Enter your own provider API key")
    row=db.query(UserAISetting).filter_by(user_id=user.id).first()
    if not row: row=UserAISetting(user_id=user.id); db.add(row)
    row.mode=mode; row.provider=provider; row.model=model.strip()[:120] or PROVIDERS[provider]["default_model"]
    if api_key.strip(): row.api_key_ciphertext=encrypt_secret(api_key.strip())
    row.enabled=(enabled=="yes"); row.updated_at=datetime.now(timezone.utc)
    db.commit()
    return RedirectResponse("/ai-settings?saved=1",303)

@router.get("/admin/ai-settings",response_class=HTMLResponse)
def admin_ai_page(request:Request,user=Depends(get_current_user),db:Session=Depends(get_db)):
    admin_only(user); row=db.query(PlatformAISetting).order_by(PlatformAISetting.id.asc()).first()
    return templates.TemplateResponse("ai_settings.html",{"request":request,"user":user,"setting":row,"providers":PROVIDERS,"admin":True,"has_key":bool(row and row.api_key_ciphertext)})

@router.post("/admin/ai-settings")
def admin_ai_save(provider:str=Form("gemini"),model:str=Form("gemini-3.5-flash-lite"),api_key:str=Form(""),enabled:str=Form("yes"),user=Depends(get_current_user),db:Session=Depends(get_db)):
    admin_only(user)
    if provider not in PROVIDERS: raise HTTPException(400,"Unsupported provider")
    row=db.query(PlatformAISetting).order_by(PlatformAISetting.id.asc()).first()
    if not row: row=PlatformAISetting(); db.add(row)
    row.provider=provider; row.model=model.strip()[:120] or PROVIDERS[provider]["default_model"]
    if api_key.strip(): row.api_key_ciphertext=encrypt_secret(api_key.strip())
    row.enabled=(enabled=="yes"); row.updated_at=datetime.now(timezone.utc)
    db.commit()
    return RedirectResponse("/admin/ai-settings?saved=1",303)


@router.get("/admin/ai-test")
async def admin_ai_test(user=Depends(get_current_user),db:Session=Depends(get_db)):
    """Send one short request and show why AI replies fail. Never returns the key."""
    admin_only(user)
    try: provider,model,key,enabled,source=resolve_config(db,user.id)
    except Exception as e: return {"ok":False,"problem":str(e)[:300]}
    info={"provider":provider,"model":model,"source":source,"enabled":enabled,"key_saved":bool(key)}
    if not key or not enabled or provider not in PROVIDERS:
        return {**info,"ok":False,"problem":"Key is missing, AI is disabled, or provider is wrong"}
    try:
        async with httpx.AsyncClient(timeout=35) as client:
            if provider=="gemini":
                r=await client.post(f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                    headers={"x-goog-api-key":key},json={"contents":[{"role":"user","parts":[{"text":"Say hello"}]}]})
            else:
                base="https://api.openai.com/v1" if provider=="openai" else "https://api.groq.com/openai/v1"
                r=await client.post(base+"/chat/completions",headers={"Authorization":f"Bearer {key}"},
                    json={"model":model,"messages":[{"role":"user","content":"Say hello"}]})
    except Exception as e:
        return {**info,"ok":False,"problem":type(e).__name__}
    return {**info,"ok":r.status_code==200,"status":r.status_code,
            "problem":"" if r.status_code==200 else r.text.replace(key,"***")[:600]}
