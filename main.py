from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone
from time import monotonic
import os
from fastapi import FastAPI, Request, Form, Depends, HTTPException
from fastapi.responses import RedirectResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from fastapi.exception_handlers import http_exception_handler
from starlette.middleware.sessions import SessionMiddleware
from sqlalchemy import func, or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from app.db import Base, engine, get_db, check_database, SessionLocal
from app.models import (User, Plan, Subscription, PageConnection, Payment, PageCredential, ConversationLog,
                        AIUsage, Product, Customer, CustomerOrder, OrderItem, BusinessNotification)
from app.security import hash_password, verify_password, create_session, get_current_user
from app.config import settings
from app.facebook import router as facebook_router
from app.automation import router as automation_router, decrypt_token, graph_post
from app.ai_settings import router as ai_router
from app.commerce import router as commerce_router, ProductLead, CommerceDraft, ProductInterest

prod = settings.environment.lower() == "production"
if prod and settings.secret_key == "CHANGE_THIS_SECRET_BEFORE_DEPLOY":
    raise RuntimeError("Set a strong SECRET_KEY before running in production")
Base.metadata.create_all(bind=engine)

def now(): return datetime.now(timezone.utc)
def aware(d): return d.replace(tzinfo=timezone.utc) if d and not d.tzinfo else d

def seed():
    with SessionLocal() as db:
        if not db.query(Plan).count():
            for name, price, pages_, ai in [("Free",0,1,100),("Starter",499,1,1000),("Business",999,3,5000)]:
                db.add(Plan(name=name, code=name.lower(), price_bdt=price, page_limit=pages_, monthly_ai_limit=ai,
                            features=f"{pages_} Page(s), {ai} AI actions per month"))
        admin = os.getenv("ADMIN_EMAIL", "").strip().lower()
        if admin:
            u = db.query(User).filter_by(email=admin).first()
            if u: u.role = "admin"
        db.commit()
seed()

app = FastAPI(title="HAQUE AI BUSINESS OS")
app.add_middleware(SessionMiddleware, secret_key=settings.secret_key, same_site="lax",
                   https_only=settings.session_https_only, max_age=settings.session_days*86400)
for r in (facebook_router, automation_router, ai_router, commerce_router): app.include_router(r)
app.mount("/static", StaticFiles(directory="app/static"), name="static")
templates = Jinja2Templates(directory="app/templates")
attempts = defaultdict(deque)

@app.middleware("http")
async def guard(request: Request, call_next):
    if request.method == "POST" and request.url.path in ("/login", "/register"):
        q = attempts[(request.client.host if request.client else "?", request.url.path)]
        while q and monotonic()-q[0] > settings.login_rate_window_seconds: q.popleft()
        if len(q) >= settings.login_rate_limit:
            return HTMLResponse("Too many attempts. Please wait and try again.", 429)
        q.append(monotonic())
    res = await call_next(request)
    res.headers["X-Content-Type-Options"] = "nosniff"
    res.headers["X-Frame-Options"] = "DENY"
    res.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    if prod: res.headers["Strict-Transport-Security"] = "max-age=31536000"
    return res

@app.exception_handler(HTTPException)
async def errors(request, exc):
    if exc.status_code == 401 and request.method == "GET": return go("/login")
    return await http_exception_handler(request, exc)

def go(url): return RedirectResponse(url, 303)
def page(request, name, **ctx): return templates.TemplateResponse(name, {"request": request, **ctx})
def admin_user(user=Depends(get_current_user)):
    if user.role != "admin": raise HTTPException(403, "Admin access required")
    return user
def own(db, model, id, user):
    row = db.query(model).filter_by(id=id, user_id=user.id).first()
    if not row: raise HTTPException(404, "Not found")
    return row
def current_sub(db, uid):
    for s in db.query(Subscription).filter_by(user_id=uid, status="active").order_by(Subscription.id.desc()):
        if not s.ends_at or aware(s.ends_at) > now(): return s
def add_free(db, uid):
    free = db.query(Plan).filter_by(code="free").first()
    db.add(Subscription(user_id=uid, plan_id=free.id, status="active", started_at=now()))

@app.get("/health")
def health(): return {"status": "ok"}
@app.get("/ready")
def ready():
    check_database(); return {"status": "ready", "database": "connected"}

@app.get("/")
def home(request: Request, db: Session = Depends(get_db)):
    try:
        get_current_user(request, db); return go("/dashboard")
    except HTTPException:
        return page(request, "home.html", plans=db.query(Plan).order_by(Plan.price_bdt).all())
@app.get("/pricing")
def pricing(request: Request, db: Session = Depends(get_db)):
    return page(request, "pricing.html", plans=db.query(Plan).order_by(Plan.price_bdt).all())
@app.get("/register")
def register_page(request: Request): return page(request, "register.html")
@app.post("/register")
def register(name: str = Form(), email: str = Form(), password: str = Form(), db: Session = Depends(get_db)):
    email = email.strip().lower()
    if len(password) < 10 or not name.strip(): raise HTTPException(400, "Name and a 10+ character password are required")
    if db.query(User).filter_by(email=email).first(): raise HTTPException(400, "Email already registered")
    u = User(name=name.strip()[:120], email=email[:255], password_hash=hash_password(password),
             role="admin" if email == os.getenv("ADMIN_EMAIL", "").strip().lower() else "customer")
    db.add(u); db.flush(); add_free(db, u.id); db.commit()
    res = go("/dashboard"); create_session(res, u.id); return res
@app.get("/login")
def login_page(request: Request): return page(request, "login.html")
@app.post("/login")
def login(email: str = Form(), password: str = Form(), db: Session = Depends(get_db)):
    u = db.query(User).filter_by(email=email.strip().lower()).first()
    if not u or not u.is_active or not verify_password(password, u.password_hash): return go("/login?error=1")
    res = go("/dashboard"); create_session(res, u.id); return res
@app.get("/logout")
def logout(request: Request):
    request.session.clear(); res = go("/"); res.delete_cookie(settings.session_cookie); return res

@app.get("/dashboard")
def dashboard(request: Request, user=Depends(get_current_user), db: Session = Depends(get_db)):
    sub = current_sub(db, user.id)
    return page(request, "dashboard.html", user=user, plan=db.get(Plan, sub.plan_id) if sub else None,
        pages=db.query(PageConnection).filter_by(user_id=user.id).all(),
        payments=db.query(Payment).filter_by(user_id=user.id).order_by(Payment.id.desc()).limit(5).all())

def methods():
    raw = {"bkash": ("bKash", settings.payment_bkash_numbers), "nagad": ("Nagad", settings.payment_nagad_numbers),
           "rocket": ("Rocket", settings.payment_rocket_numbers)}
    return {k: {"label": l, "numbers": [n.strip() for n in v.split(",") if n.strip()]} for k, (l, v) in raw.items()}
@app.get("/subscribe/{code}")
def subscribe(code: str, request: Request, user=Depends(get_current_user), db: Session = Depends(get_db)):
    plan = db.query(Plan).filter_by(code=code).first()
    if not plan or not plan.price_bdt: raise HTTPException(404, "Plan not found")
    return page(request, "subscribe.html", plan=plan, methods=methods())
@app.post("/payments/submit")
def pay(plan_id: int = Form(), method: str = Form(), receiver_number: str = Form(), transaction_id: str = Form(),
        sender_number: str = Form(""), user=Depends(get_current_user), db: Session = Depends(get_db)):
    plan = db.get(Plan, plan_id); trx = transaction_id.strip().upper()[:120]
    if not plan or not plan.price_bdt or not trx or receiver_number not in methods().get(method, {}).get("numbers", []):
        raise HTTPException(400, "Invalid payment details")
    if db.query(Payment).filter(func.upper(Payment.transaction_id) == trx).first():
        raise HTTPException(400, "This Transaction ID was already submitted")
    db.add(Payment(user_id=user.id, plan_id=plan.id, method=method, receiver_number=receiver_number,
                   sender_number=sender_number.strip()[:30], transaction_id=trx, amount_bdt=plan.price_bdt))
    try: db.commit()
    except IntegrityError: raise HTTPException(400, "This Transaction ID was already submitted")
    return go("/dashboard?payment=submitted")
def payment_rows(db, q):
    return [{"payment": p, "user": db.get(User, p.user_id), "plan": db.get(Plan, p.plan_id)} for p in q.order_by(Payment.id.desc())]
@app.get("/payments")
def history(request: Request, user=Depends(get_current_user), db: Session = Depends(get_db)):
    return page(request, "payment_history.html", rows=payment_rows(db, db.query(Payment).filter_by(user_id=user.id)))
@app.get("/payments/{pid}/invoice")
def invoice(pid: int, request: Request, user=Depends(get_current_user), db: Session = Depends(get_db)):
    p = db.get(Payment, pid)
    if not p or (p.user_id != user.id and user.role != "admin"): raise HTTPException(404, "Not found")
    return page(request, "invoice.html", payment=p, account=db.get(User, p.user_id), plan=db.get(Plan, p.plan_id))

@app.get("/admin")
def admin(request: Request, user=Depends(admin_user), db: Session = Depends(get_db)):
    subs = db.query(Subscription).filter_by(status="active").all()
    return page(request, "admin.html", users=db.query(User).count(),
        active_subs=sum(1 for s in subs if not s.ends_at or aware(s.ends_at) > now()),
        pages=db.query(PageConnection).filter_by(status="connected").count(),
        pending=db.query(Payment).filter_by(status="pending").count(),
        revenue=db.query(func.coalesce(func.sum(Payment.amount_bdt), 0)).filter(Payment.status == "approved").scalar())
@app.get("/admin/payments")
def admin_payments(request: Request, status: str = "", user=Depends(admin_user), db: Session = Depends(get_db)):
    q = db.query(Payment)
    if status: q = q.filter_by(status=status)
    return page(request, "admin_payments.html", rows=payment_rows(db, q))
@app.post("/admin/payments/{pid}/{action}")
def review(pid: int, action: str, note: str = Form(""), user=Depends(admin_user), db: Session = Depends(get_db)):
    if action not in ("approve", "reject"): raise HTTPException(404, "Not found")
    # Conditional update so a double click cannot approve twice.
    changed = db.query(Payment).filter_by(id=pid, status="pending").update(
        {"status": "approved" if action == "approve" else "rejected", "admin_note": note[:500], "reviewed_at": now()})
    if changed and action == "approve":
        p = db.get(Payment, pid); cur = current_sub(db, p.user_id); start = now()
        if cur and cur.plan_id == p.plan_id and cur.ends_at: start = aware(cur.ends_at)
        db.add(Subscription(user_id=p.user_id, plan_id=p.plan_id, status="active",
                            started_at=start, ends_at=start+timedelta(days=30)))
    db.commit(); return go("/admin/payments")
@app.get("/admin/users")
def admin_users(request: Request, q: str = "", user=Depends(admin_user), db: Session = Depends(get_db)):
    query = db.query(User)
    if q: query = query.filter(or_(User.name.ilike(f"%{q}%"), User.email.ilike(f"%{q}%")))
    rows = []
    for u in query.order_by(User.id.desc()).limit(200):
        s = current_sub(db, u.id)
        rows.append({"account": u, "subscription": s, "plan": db.get(Plan, s.plan_id) if s else None})
    return page(request, "admin_users.html", rows=rows, q=q, user=user, plans=db.query(Plan).all())
@app.post("/admin/users/{uid}/status")
def user_status(uid: int, status: str = Form(), user=Depends(admin_user), db: Session = Depends(get_db)):
    target = db.get(User, uid)
    if not target or uid == user.id: raise HTTPException(400, "Cannot change this account")
    target.is_active = status == "active"; db.commit(); return go("/admin/users")
@app.post("/admin/users/{uid}/subscription")
def user_sub(uid: int, plan_id: int = Form(), days: int = Form(30), status: str = Form("active"),
             user=Depends(admin_user), db: Session = Depends(get_db)):
    plan = db.get(Plan, plan_id)
    if not db.get(User, uid) or not plan or not 0 <= days <= 3650 or status not in ("active", "expired", "cancelled"):
        raise HTTPException(400, "Invalid subscription")
    db.query(Subscription).filter_by(user_id=uid, status="active").update({"status": "cancelled"})
    if status == "active":
        db.add(Subscription(user_id=uid, plan_id=plan.id, status=status, started_at=now(),
                            ends_at=now()+timedelta(days=days) if plan.price_bdt else None))
    else: add_free(db, uid)
    db.commit(); return go("/admin/users")

def check_product(name, price, stock):
    if not name.strip() or price < 0 or stock < 0: raise HTTPException(400, "Invalid product")
@app.get("/products")
def products(request: Request, user=Depends(get_current_user), db: Session = Depends(get_db)):
    return page(request, "products.html", items=db.query(Product).filter_by(user_id=user.id).order_by(Product.id.desc()).all())
@app.post("/products")
def add_product(name: str = Form(), price_bdt: int = Form(), stock_qty: int = Form(), sku: str = Form(""),
                description: str = Form(""), user=Depends(get_current_user), db: Session = Depends(get_db)):
    check_product(name, price_bdt, stock_qty)
    db.add(Product(user_id=user.id, name=name.strip()[:180], sku=sku[:80], description=description[:4000],
                   price_bdt=price_bdt, stock_qty=stock_qty)); db.commit(); return go("/products")
@app.post("/products/{pid}/update")
def edit_product(pid: int, name: str = Form(), price_bdt: int = Form(), stock_qty: int = Form(), sku: str = Form(""),
                 description: str = Form(""), is_active: str = Form("yes"), user=Depends(get_current_user), db: Session = Depends(get_db)):
    check_product(name, price_bdt, stock_qty); p = own(db, Product, pid, user)
    p.name, p.sku, p.description = name.strip()[:180], sku[:80], description[:4000]
    p.price_bdt, p.stock_qty, p.is_active = price_bdt, stock_qty, is_active == "yes"
    db.commit(); return go("/products")
@app.post("/products/{pid}/delete")
def hide_product(pid: int, user=Depends(get_current_user), db: Session = Depends(get_db)):
    own(db, Product, pid, user).is_active = False; db.commit(); return go("/products")

@app.get("/orders")
def orders(request: Request, user=Depends(get_current_user), db: Session = Depends(get_db)):
    rows = [{"order": o, "customer": db.get(Customer, o.customer_id), "lines": db.query(OrderItem).filter_by(order_id=o.id).all()}
            for o in db.query(CustomerOrder).filter_by(user_id=user.id).order_by(CustomerOrder.id.desc()).limit(100)]
    return page(request, "orders.html", rows=rows,
                products=db.query(Product).filter(Product.user_id == user.id, Product.is_active, Product.stock_qty > 0).all())
@app.post("/orders")
def add_order(customer_name: str = Form(), product_id: int = Form(), quantity: int = Form(), phone: str = Form(""),
              address: str = Form(""), notes: str = Form(""), user=Depends(get_current_user), db: Session = Depends(get_db)):
    p = own(db, Product, product_id, user)
    if not p.is_active or not 0 < quantity <= p.stock_qty: raise HTTPException(400, "Not enough stock")
    c = Customer(user_id=user.id, name=customer_name[:160], phone=phone[:40], address=address); db.add(c); db.flush()
    o = CustomerOrder(user_id=user.id, customer_id=c.id, total_bdt=p.price_bdt*quantity, notes=notes); db.add(o); db.flush()
    db.add(OrderItem(order_id=o.id, product_id=p.id, product_name=p.name, quantity=quantity, unit_price_bdt=p.price_bdt))
    db.commit(); return go("/orders?created=1")
@app.post("/orders/{oid}/status")
def order_status(oid: int, status: str = Form(), user=Depends(get_current_user), db: Session = Depends(get_db)):
    held = ("confirmed", "processing", "shipped", "delivered")
    if status not in held + ("pending", "cancelled"): raise HTTPException(400, "Invalid status")
    o = own(db, CustomerOrder, oid, user)
    change = (status in held) - (o.status in held)  # 1 take stock, -1 return it
    if change:
        for line in db.query(OrderItem).filter_by(order_id=o.id):
            q = db.query(Product).filter(Product.id == line.product_id, Product.user_id == user.id)
            if change > 0: q = q.filter(Product.stock_qty >= line.quantity)
            if not q.update({Product.stock_qty: Product.stock_qty - change*line.quantity}):
                db.rollback(); raise HTTPException(400, "Not enough stock")
    o.status = status; o.confirmation_required = status == "pending"; db.commit(); return go("/orders")

@app.get("/crm")
def crm(request: Request, q: str = "", user=Depends(get_current_user), db: Session = Depends(get_db)):
    query = db.query(Customer).filter_by(user_id=user.id)
    if q: query = query.filter(or_(*[c.ilike(f"%{q}%") for c in (Customer.name, Customer.phone, Customer.address)]))
    rows = []
    for c in query.order_by(Customer.id.desc()).limit(200):
        os_ = db.query(CustomerOrder).filter_by(user_id=user.id, customer_id=c.id).all()
        rows.append({"customer": c, "orders": len(os_), "spent": sum(o.total_bdt for o in os_ if o.status != "cancelled")})
    return page(request, "crm.html", rows=rows, q=q)
@app.post("/crm/{cid}/update")
def edit_customer(cid: int, name: str = Form(), phone: str = Form(""), address: str = Form(""),
                  user=Depends(get_current_user), db: Session = Depends(get_db)):
    c = own(db, Customer, cid, user); c.name, c.phone, c.address = name[:160], phone[:40], address
    db.commit(); return go("/crm")

def page_ids(db, user): return [c.page_id for c in db.query(PageCredential).filter_by(user_id=user.id)]
@app.get("/inbox")
def inbox(request: Request, user=Depends(get_current_user), db: Session = Depends(get_db)):
    logs = db.query(ConversationLog).filter(ConversationLog.page_id.in_(page_ids(db, user))).order_by(ConversationLog.id.desc()).limit(100).all()
    return page(request, "inbox.html", logs=logs)
@app.post("/inbox/{lid}/reply")
async def reply(lid: int, message: str = Form(), user=Depends(get_current_user), db: Session = Depends(get_db)):
    log = db.get(ConversationLog, lid)
    if not log or log.channel != "messenger" or log.page_id not in page_ids(db, user): raise HTTPException(404, "Not found")
    cred = db.query(PageCredential).filter_by(user_id=user.id, page_id=log.page_id, status="active").first()
    if not cred: raise HTTPException(400, "Page is not connected")
    text = message.strip()[:2000]
    code, _ = await graph_post(f"{cred.page_id}/messages", decrypt_token(cred.token_ciphertext),
        {"recipient": {"id": log.customer_id}, "messaging_type": "RESPONSE", "message": {"text": text}})
    db.add(ConversationLog(page_id=log.page_id, customer_id=log.customer_id, channel="messenger",
                           ai_reply=text, status="sent" if code == 200 else "send_failed"))
    db.commit(); return go("/inbox")

@app.get("/analytics")
def analytics(request: Request, user=Depends(get_current_user), db: Session = Depends(get_db)):
    all_ = db.query(CustomerOrder).filter_by(user_id=user.id).all()
    counts = defaultdict(int)
    for o in all_: counts[o.status] += 1
    return page(request, "analytics.html", revenue=sum(o.total_bdt for o in all_ if o.status != "cancelled"),
        orders=len(all_), status_counts=dict(counts), customers=db.query(Customer).filter_by(user_id=user.id).count(),
        ai_used=db.query(func.coalesce(func.sum(AIUsage.units), 0)).filter(AIUsage.user_id == user.id).scalar(),
        conversations=db.query(ConversationLog).filter(ConversationLog.page_id.in_(page_ids(db, user))).count(),
        products=db.query(Product).filter_by(user_id=user.id).order_by(Product.stock_qty).limit(10).all())
@app.get("/notifications")
def notifications(request: Request, user=Depends(get_current_user), db: Session = Depends(get_db)):
    return page(request, "notifications.html", items=db.query(BusinessNotification).filter_by(user_id=user.id)
                .order_by(BusinessNotification.id.desc()).limit(100).all())
@app.post("/notifications/{nid}/read")
def read(nid: int, user=Depends(get_current_user), db: Session = Depends(get_db)):
    own(db, BusinessNotification, nid, user).is_read = True; db.commit(); return go("/notifications")
