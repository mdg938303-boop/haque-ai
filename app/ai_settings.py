from datetime import datetime, timezone
from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session
from app.db import get_db
from app.models import UserAISetting, PlatformAISetting
from app.security import get_current_user
from app.ai_engine import PROVIDERS, encrypt_secret, decrypt_secret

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
