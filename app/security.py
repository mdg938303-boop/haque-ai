from datetime import datetime, timedelta, timezone
from itsdangerous import URLSafeTimedSerializer, BadSignature, SignatureExpired
from passlib.context import CryptContext
from fastapi import Request, Depends, HTTPException
from fastapi.responses import Response
from sqlalchemy.orm import Session
from app.config import settings
from app.db import get_db
from app.models import User
pwd=CryptContext(schemes=["bcrypt"], deprecated="auto")
serializer=URLSafeTimedSerializer(settings.secret_key, salt="haque-ai-session")
def hash_password(password:str)->str: return pwd.hash(password)
def verify_password(password:str, hashed:str)->bool: return pwd.verify(password,hashed)
def create_session(response:Response,user_id:int):
    response.set_cookie(settings.session_cookie,serializer.dumps({"uid":user_id}),httponly=True,secure=settings.session_https_only,samesite="lax",max_age=settings.session_days*86400,path="/")
def get_current_user(request:Request,db:Session=Depends(get_db)):
    token=request.cookies.get(settings.session_cookie)
    if not token: raise HTTPException(401,"Please log in")
    try: uid=serializer.loads(token,max_age=settings.session_days*86400)["uid"]
    except (BadSignature,SignatureExpired): raise HTTPException(401,"Session expired")
    user=db.get(User,uid)
    if not user or not user.is_active: raise HTTPException(401,"Account unavailable")
    return user
