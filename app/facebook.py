"""Meta/Facebook OAuth and Page webhook installation helpers."""
import hmac
import os
import secrets
from datetime import datetime, timezone
from urllib.parse import urlencode

import httpx
from fastapi import APIRouter, Request, HTTPException, Depends
from fastapi.responses import RedirectResponse, JSONResponse
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import PageCredential, PageConnection, MetaPageWebhook, Subscription, Plan, User
from app.security import get_current_user
from app.config import settings
from app.automation import encrypt_token, decrypt_token

router = APIRouter()
GRAPH_VERSION = settings.meta_graph_version
GRAPH = f"https://graph.facebook.com/{GRAPH_VERSION}"
PAGE_FIELDS = ["feed", "messages", "messaging_postbacks", "messaging_optins", "message_deliveries", "message_reads", "messaging_handovers"]
OAUTH_SCOPES = [
    "pages_show_list", "pages_read_engagement", "pages_manage_metadata",
    "pages_messaging", "pages_read_user_content", "pages_manage_engagement"
]


def required(name: str) -> str:
    setting_name = {"META_APP_ID": "meta_app_id", "META_APP_SECRET": "meta_app_secret", "META_REDIRECT_URI": "meta_redirect_uri", "META_VERIFY_TOKEN": "meta_verify_token", "TOKEN_ENCRYPTION_KEY": "token_encryption_key"}.get(name)
    value = getattr(settings, setting_name, None) if setting_name else os.getenv(name)
    if not value:
        raise HTTPException(503, f"Server configuration missing: {name}")
    return value


async def graph_get(path: str, params: dict):
    async with httpx.AsyncClient(timeout=25) as client:
        response = await client.get(f"{GRAPH}/{path.lstrip('/')}", params=params)
    try:
        payload = response.json()
    except Exception:
        payload = {"error": {"message": "Meta returned a non-JSON response"}}
    return response.status_code, payload


async def graph_post(path: str, params: dict):
    async with httpx.AsyncClient(timeout=25) as client:
        response = await client.post(f"{GRAPH}/{path.lstrip('/')}", params=params)
    try:
        payload = response.json()
    except Exception:
        payload = {"error": {"message": "Meta returned a non-JSON response"}}
    return response.status_code, payload


async def subscribe_page(page_id: str, page_token: str):
    return await graph_post(f"{page_id}/subscribed_apps", {
        "access_token": page_token,
        "subscribed_fields": ",".join(PAGE_FIELDS),
    })


@router.get("/connect/facebook")
async def facebook_start(request: Request, user=Depends(get_current_user)):
    params = {
        "client_id": required("META_APP_ID"),
        "redirect_uri": required("META_REDIRECT_URI"),
        "state": secrets.token_urlsafe(32),
        "response_type": "code",
        "scope": ",".join(OAUTH_SCOPES),
    }
    request.session["fb_oauth_state"] = params["state"]
    request.session["fb_oauth_user_id"] = user.id
    return RedirectResponse("https://www.facebook.com/" + GRAPH_VERSION + "/dialog/oauth?" + urlencode(params))


@router.get("/connect/facebook/callback")
async def facebook_callback(request: Request, code: str = "", state: str = "", error: str = "", db: Session = Depends(get_db)):
    expected = request.session.pop("fb_oauth_state", None)
    oauth_user_id = request.session.pop("fb_oauth_user_id", None)
    if not oauth_user_id:
        raise HTTPException(401, "Please log in and connect your Page again.")
    account = db.get(User, oauth_user_id)
    if not account or not account.is_active:
        raise HTTPException(403, "This HAQUE AI account is unavailable.")
    if error:
        raise HTTPException(400, "Facebook authorization was cancelled or denied.")
    if not expected or not hmac.compare_digest(expected, state):
        raise HTTPException(400, "Invalid OAuth state. Please try connecting again.")
    if not code:
        raise HTTPException(400, "Missing authorization code.")

    app_id, app_secret = required("META_APP_ID"), required("META_APP_SECRET")
    redirect_uri = required("META_REDIRECT_URI")
    status, token_data = await graph_get("oauth/access_token", {
        "client_id": app_id, "client_secret": app_secret,
        "redirect_uri": redirect_uri, "code": code,
    })
    if status != 200 or not token_data.get("access_token"):
        raise HTTPException(502, "Facebook authorization-code exchange failed.")
    short_token = token_data["access_token"]

    # Exchange for a long-lived user token before retrieving Page tokens.
    long_status, long_data = await graph_get("oauth/access_token", {
        "grant_type": "fb_exchange_token", "client_id": app_id,
        "client_secret": app_secret, "fb_exchange_token": short_token,
    })
    user_token = long_data.get("access_token") if long_status == 200 else short_token
    pages_status, pages_data = await graph_get("me/accounts", {
        "access_token": user_token,
        "fields": "id,name,category,access_token,tasks",
        "limit": 100,
    })
    if pages_status != 200:
        raise HTTPException(502, "Could not retrieve Facebook Pages. Check Page access and Meta permissions.")

    # Enforce the Page limit from the user's currently active subscription.
    now = datetime.now(timezone.utc)
    subscriptions = db.query(Subscription).filter_by(
        user_id=oauth_user_id, status="active"
    ).order_by(Subscription.id.desc()).all()
    active_subscription = next(
        (item for item in subscriptions
         if not item.ends_at or
         (item.ends_at if item.ends_at.tzinfo else item.ends_at.replace(tzinfo=timezone.utc)) > now),
        None,
    )
    plan = db.get(Plan, active_subscription.plan_id) if active_subscription else None
    page_limit = max(1, int(plan.page_limit)) if plan else 1
    owned_page_ids = {
        item.page_id for item in db.query(PageCredential).filter_by(user_id=oauth_user_id)
    }

    connected = 0
    skipped_limit = 0
    subscribe_results = []
    for page in pages_data.get("data", []):
        page_id = str(page.get("id", ""))
        page_token = page.get("access_token")
        if not page_id or not page_token:
            continue
        cred = db.query(PageCredential).filter_by(page_id=page_id).first()
        if cred and cred.user_id != oauth_user_id:
            continue
        # Existing Pages may refresh their credentials; only new Pages consume a slot.
        if page_id not in owned_page_ids and len(owned_page_ids) >= page_limit:
            skipped_limit += 1
            continue
        if cred:
            cred.page_name = page.get("name", "Facebook Page")
            cred.token_ciphertext = encrypt_token(page_token)
            cred.status = "active"
        else:
            db.add(PageCredential(user_id=oauth_user_id, page_id=page_id,
                page_name=page.get("name", "Facebook Page"),
                token_ciphertext=encrypt_token(page_token), status="active"))
        conn = db.query(PageConnection).filter_by(user_id=oauth_user_id, page_id=page_id).first()
        if not conn:
            db.add(PageConnection(user_id=oauth_user_id, page_id=page_id,
                page_name=page.get("name", "Facebook Page"), status="connected"))
        else:
            conn.page_name = page.get("name", "Facebook Page")
            conn.status = "connected"
        db.flush()
        owned_page_ids.add(page_id)
        status, result = await subscribe_page(page_id, page_token)
        hook = db.query(MetaPageWebhook).filter_by(page_id=page_id).first()
        if not hook:
            hook = MetaPageWebhook(user_id=oauth_user_id, page_id=page_id)
            db.add(hook)
        hook.status = "subscribed" if status == 200 and result.get("success") else "needs_setup"
        hook.subscribed_fields = ",".join(PAGE_FIELDS) if hook.status == "subscribed" else ""
        hook.last_error = "" if hook.status == "subscribed" else str((result.get("error") or {}).get("message", "Page webhook subscription was not confirmed"))[:1000]
        hook.updated_at = datetime.now(timezone.utc)
        subscribe_results.append({"page_id": page_id, "status": hook.status})
        connected += 1
    db.commit()
    request.session["fb_oauth_completed"] = True
    request.session["fb_connected_count"] = connected
    request.session["fb_subscription_results"] = subscribe_results
    suffix = f"&skipped_limit={skipped_limit}" if skipped_limit else ""
    return RedirectResponse(f"/dashboard?facebook=connected{suffix}", status_code=303)


@router.get("/facebook/integration-status")
async def facebook_integration_status(user=Depends(get_current_user), db: Session = Depends(get_db)):
    pages = db.query(PageConnection).filter_by(user_id=user.id).all()
    hooks = {x.page_id: x for x in db.query(MetaPageWebhook).filter_by(user_id=user.id).all()}
    credentials = {x.page_id: x for x in db.query(PageCredential).filter_by(user_id=user.id).all()}
    return JSONResponse({
        "graph_api_version": GRAPH_VERSION,
        "webhook_endpoint": "/webhooks/facebook",
        "meta_app_configured": bool(settings.meta_app_id and settings.meta_app_secret),
        "webhook_verify_token_configured": bool(settings.meta_verify_token),
        "token_encryption_configured": bool(settings.token_encryption_key),
        "pages": [{
            "page_id": p.page_id, "page_name": p.page_name,
            "connection": p.status,
            "credential": "stored" if p.page_id in credentials else "missing",
            "webhook": hooks[p.page_id].status if p.page_id in hooks else "not_subscribed",
            "webhook_error": hooks[p.page_id].last_error if p.page_id in hooks else "",
        } for p in pages],
    })


@router.post("/facebook/pages/{page_id}/subscribe")
async def facebook_resubscribe(page_id: str, user=Depends(get_current_user), db: Session = Depends(get_db)):
    cred = db.query(PageCredential).filter_by(user_id=user.id, page_id=page_id, status="active").first()
    if not cred:
        raise HTTPException(404, "Connected Page not found in your workspace.")
    token = decrypt_token(cred.token_ciphertext)
    status, result = await subscribe_page(page_id, token)
    hook = db.query(MetaPageWebhook).filter_by(page_id=page_id).first()
    if not hook:
        hook = MetaPageWebhook(user_id=user.id, page_id=page_id)
        db.add(hook)
    hook.status = "subscribed" if status == 200 and result.get("success") else "needs_setup"
    hook.subscribed_fields = ",".join(PAGE_FIELDS) if hook.status == "subscribed" else ""
    hook.last_error = "" if hook.status == "subscribed" else str((result.get("error") or {}).get("message", "Meta did not confirm the subscription"))[:1000]
    hook.updated_at = datetime.now(timezone.utc)
    db.commit()
    if hook.status != "subscribed":
        raise HTTPException(502, hook.last_error)
    return {"status": "subscribed", "page_id": page_id, "fields": PAGE_FIELDS}
