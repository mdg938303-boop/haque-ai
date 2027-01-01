import os, json, hmac, hashlib, base64
from datetime import datetime, timezone
from cryptography.fernet import Fernet, InvalidToken
import httpx
from fastapi import APIRouter, Request, HTTPException, Depends
from fastapi.responses import PlainTextResponse, JSONResponse
from sqlalchemy.orm import Session
from sqlalchemy import func
from app.db import get_db
from app.models import PageCredential, ConversationLog, AIUsage, Subscription, Plan, Product, BusinessNotification, Customer, CustomerOrder, OrderItem, AutomationSession
from app.config import settings
from app.security import get_current_user
from app.ai_engine import generate_reply, resolve_config

router = APIRouter()
GRAPH_VERSION = settings.meta_graph_version
GRAPH = f"https://graph.facebook.com/{GRAPH_VERSION}"

def cipher():
    key = settings.token_encryption_key
    if not key:
        raise HTTPException(503, "TOKEN_ENCRYPTION_KEY is not configured")
    try: return Fernet(key.encode())
    except Exception: raise HTTPException(503, "TOKEN_ENCRYPTION_KEY must be a valid Fernet key")

def encrypt_token(token:str)->str:
    return cipher().encrypt(token.encode()).decode()

def decrypt_token(token:str)->str:
    try: return cipher().decrypt(token.encode()).decode()
    except InvalidToken: raise HTTPException(503,"Stored Page credential cannot be decrypted")

def verify_signature(raw:bytes, signature:str):
    if not settings.meta_app_secret:
        raise HTTPException(503,"META_APP_SECRET is not configured")
    expected="sha256="+hmac.new(settings.meta_app_secret.encode(),raw,hashlib.sha256).hexdigest()
    if not signature or not hmac.compare_digest(signature,expected):
        raise HTTPException(403,"Invalid webhook signature")

async def ai_answer(db:Session,user_id:int,text:str,page_name:str="",product_context:str=""):
    prompt=settings.ai_system_prompt + (f" Business/Page name: {page_name}." if page_name else "") + ("\n\nVerified product catalogue (use only these exact prices and stock values; never invent products):\n" + product_context if product_context else "")
    return await generate_reply(db,user_id,prompt,text)

def within_plan_limit(db:Session, user_id:int)->bool:
    now=datetime.now(timezone.utc)
    subs=db.query(Subscription).filter_by(user_id=user_id,status="active").order_by(Subscription.id.desc())
    sub=next((x for x in subs if not x.ends_at or (x.ends_at if x.ends_at.tzinfo else x.ends_at.replace(tzinfo=timezone.utc))>now),None)
    if not sub: return False
    plan=db.get(Plan,sub.plan_id)
    if not plan: return False
    start=datetime.now(timezone.utc).replace(day=1,hour=0,minute=0,second=0,microsecond=0)
    used=db.query(func.coalesce(func.sum(AIUsage.units),0)).filter(AIUsage.user_id==user_id,AIUsage.created_at>=start).scalar() or 0
    return used < plan.monthly_ai_limit

async def graph_post(path:str, token:str, payload:dict):
    async with httpx.AsyncClient(timeout=20) as client:
        r=await client.post(f"{GRAPH}/{path}",params={"access_token":token},json=payload)
        return r.status_code, r.json() if r.content else {}


def _norm(value:str)->str:
    return " ".join((value or "").strip().lower().split())

def _ascii_digits(value:str)->str:
    return (value or "").translate(str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789"))

def _session(db:Session, cred:PageCredential, sender:str):
    row=db.query(AutomationSession).filter_by(user_id=cred.user_id,page_id=cred.page_id,customer_id=sender).first()
    if not row:
        row=AutomationSession(user_id=cred.user_id,page_id=cred.page_id,customer_id=sender,state="idle",data_json="{}")
        db.add(row); db.flush()
    return row

def _send_text(token:str, page_id:str, sender:str, text:str):
    return graph_post(f"{page_id}/messages",token,{"recipient":{"id":sender},"messaging_type":"RESPONSE","message":{"text":text}})

async def order_flow_reply(text:str, sender:str, cred:PageCredential, db:Session, token:str):
    """Deterministic order capture. An order is only created after explicit customer confirmation."""
    import json
    from datetime import datetime, timezone
    row=_session(db,cred,sender)
    try: data=json.loads(row.data_json or "{}")
    except Exception: data={}
    msg=_norm(text)
    if row.state=="human_handoff":
        if msg not in {"bot","বট"}: return ""
        row.state="idle"; db.commit()
        return "অটোমেটিক সহায়তা আবার চালু হয়েছে। কীভাবে সাহায্য করতে পারি?"
    if any(k in msg for k in ["মানুষের সাথে কথা","মানুষের সঙ্গে কথা","এজেন্ট","কাস্টমার কেয়ার","customer care","human agent"]):
        row.state="human_handoff"; row.data_json="{}"
        db.add(BusinessNotification(user_id=cred.user_id,title="Customer requested a human agent",body=f"Messenger customer {sender} requested a human response.",kind="handoff"))
        db.commit()
        return "অবশ্যই। আপনার অনুরোধটি আমাদের টিমের কাছে পাঠানো হয়েছে। একজন প্রতিনিধি Messenger-এ উত্তর দেবেন।"
    products=db.query(Product).filter_by(user_id=cred.user_id,is_active=True).all()
    def save_and_reply(reply:str, state:str|None=None):
        if state is not None: row.state=state
        row.data_json=json.dumps(data,ensure_ascii=False)
        row.updated_at=datetime.now(timezone.utc)
        code,_=None,None
        db.commit()
        return reply
    if msg in {"cancel","বাতিল","বাদ দিন","থাক"} and row.state!="idle":
        row.state="idle"; row.data_json="{}"; db.commit()
        return "ঠিক আছে, অর্ডার প্রক্রিয়া বন্ধ করা হয়েছে। অন্য কিছু জানতে চাইলে বলুন।"
    if row.state=="await_product" or (row.state=="idle" and any(k in msg for k in ["অর্ডার","কিনতে চাই","কিনব","order","buy"])):
        matches=[p for p in products if _norm(p.name) in msg and p.stock_qty>0]
        if not matches and len(products)==1 and products[0].stock_qty>0: matches=[products[0]]
        if not matches:
            if not products: return save_and_reply("দুঃখিত, বর্তমানে কোনো সক্রিয় পণ্য পাওয়া যাচ্ছে না। পরে আবার চেষ্টা করুন।","idle")
            listing="\n".join(f"• {p.name} — ৳{p.price_bdt} (স্টক: {p.stock_qty})" for p in products[:15])
            return save_and_reply("কোন পণ্যটি নিতে চান? পণ্যের নাম লিখুন।\n"+listing,"await_product")
        product=matches[0]; data={"product_id":product.id,"product_name":product.name,"unit_price":product.price_bdt}
        return save_and_reply(f"{product.name}-এর দাম ৳{product.price_bdt}। কয়টি নিতে চান?","await_quantity")
    if row.state=="await_quantity":
        import re
        nums=re.findall(r"\d+",_ascii_digits(msg))
        if not nums: return save_and_reply("দয়া করে পরিমাণটি সংখ্যায় লিখুন। যেমন: 2","await_quantity")
        qty=int(nums[0]); product=db.query(Product).filter_by(id=data.get("product_id"),user_id=cred.user_id,is_active=True).first()
        if not product or qty<1 or qty>100 or qty>product.stock_qty:
            return save_and_reply("এই পরিমাণে পণ্যটি পাওয়া যাচ্ছে না। অন্য পরিমাণ লিখুন অথবা 'বাতিল' লিখুন।","await_quantity")
        data["quantity"]=qty
        return save_and_reply("আপনার নামটি লিখুন।","await_name")
    if row.state=="await_name":
        if len(text.strip())<2: return save_and_reply("দয়া করে আপনার নামটি লিখুন।","await_name")
        data["name"]=text.strip()[:160]
        return save_and_reply("যোগাযোগের মোবাইল নম্বরটি লিখুন।","await_phone")
    if row.state=="await_phone":
        import re
        phone=re.sub(r"[^0-9+]","",_ascii_digits(text))
        if len(re.sub(r"\D","",phone))<10: return save_and_reply("সঠিক মোবাইল নম্বরটি লিখুন (কমপক্ষে ১০ সংখ্যা)।","await_phone")
        data["phone"]=phone[:40]
        return save_and_reply("ডেলিভারির সম্পূর্ণ ঠিকানা লিখুন।","await_address")
    if row.state=="await_address":
        if len(text.strip())<5: return save_and_reply("দয়া করে বিস্তারিত ঠিকানা লিখুন।","await_address")
        data["address"]=text.strip()[:2000]
        total=int(data["unit_price"])*int(data["quantity"])
        summary=(f"অর্ডারের বিবরণ:\nপণ্য: {data['product_name']}\nপরিমাণ: {data['quantity']}\nমোট: ৳{total}\nনাম: {data['name']}\nমোবাইল: {data['phone']}\nঠিকানা: {data['address']}\n\nঅর্ডারটি নিশ্চিত করতে 'হ্যাঁ' লিখুন। বাতিল করতে 'বাতিল' লিখুন।")
        return save_and_reply(summary,"await_confirmation")
    if row.state=="await_confirmation":
        if msg not in {"হ্যাঁ","হ্যা","জি","নিশ্চিত","confirm","yes","ok"}:
            return save_and_reply("অর্ডারটি এখনো তৈরি হয়নি। নিশ্চিত করতে 'হ্যাঁ' অথবা বাতিল করতে 'বাতিল' লিখুন।","await_confirmation")
        product=db.query(Product).filter_by(id=data.get("product_id"),user_id=cred.user_id,is_active=True).first()
        qty=int(data.get("quantity",0))
        if not product or qty<1 or qty>product.stock_qty:
            row.state="idle"; row.data_json="{}"; db.commit()
            return "দুঃখিত, স্টক পরিবর্তন হয়েছে। অনুগ্রহ করে নতুন করে অর্ডার দিন।"
        customer=db.query(Customer).filter_by(user_id=cred.user_id,channel_id=sender).first()
        if not customer:
            customer=Customer(user_id=cred.user_id,channel_id=sender,name=data["name"],phone=data["phone"],address=data["address"]); db.add(customer); db.flush()
        else:
            customer.name=data["name"]; customer.phone=data["phone"]; customer.address=data["address"]
        total=product.price_bdt*qty
        order=CustomerOrder(user_id=cred.user_id,customer_id=customer.id,status="pending",total_bdt=total,notes="Created via Messenger automation; awaiting business confirmation",confirmation_required=True)
        db.add(order); db.flush()
        db.add(OrderItem(order_id=order.id,product_id=product.id,product_name=product.name,quantity=qty,unit_price_bdt=product.price_bdt))
        db.add(BusinessNotification(user_id=cred.user_id,title="Messenger order awaiting review",body=f"Order #{order.id} · {customer.name} · ৳{total}",kind="order"))
        row.state="idle"; row.data_json="{}"; db.commit()
        return f"ধন্যবাদ {customer.name}! আপনার অর্ডার #{order.id} গ্রহণ করা হয়েছে। মোট ৳{total}। ব্যবসা কর্তৃপক্ষ যাচাই করে নিশ্চিত করবে।"
    return None

async def handle_messenger(event:dict, cred:PageCredential, db:Session):
    msg=event.get("message") or {}
    text=msg.get("text","").strip()
    sender=(event.get("sender") or {}).get("id")
    if not text or not sender or msg.get("is_echo"): return
    # Record explicit product interest from Messenger only when a candidate is named.
    from app.commerce import ProductLead, is_interest_intent, record_product_interest
    if is_interest_intent(text):
        leads=db.query(ProductLead).filter_by(user_id=cred.user_id).all()
        low=text.lower()
        for lead in leads:
            if lead.title.lower() in low:
                record_product_interest(db,cred.user_id,lead.id,f"{cred.page_id}:{sender}","messenger")
                break
    # Only respond to inbound text events; Meta's messaging policy/window applies.
    products=db.query(Product).filter_by(user_id=cred.user_id,is_active=True).all()
    catalogue="\n".join(f"{p.name} | price BDT {p.price_bdt} | stock {p.stock_qty} | {p.description[:300]}" for p in products)
    if not within_plan_limit(db,cred.user_id): return
    token=decrypt_token(cred.token_ciphertext)
    flow_reply=await order_flow_reply(text,sender,cred,db,token)
    reply=flow_reply if flow_reply is not None else await ai_answer(db,cred.user_id,text,cred.page_name,catalogue)
    if not reply:
        db.add(BusinessNotification(user_id=cred.user_id,title="New Messenger message",body=f"Customer {sender}: {text[:220]}",kind="message"))
        db.commit()
        return
    code,_=await graph_post(f"{cred.page_id}/messages",token,{
        "recipient":{"id":sender},"messaging_type":"RESPONSE",
        "message":{"text":reply}
    })
    db.add(ConversationLog(page_id=cred.page_id,customer_id=sender,channel="messenger",
        incoming_text=text[:6000],ai_reply=reply[:6000],status="sent" if code==200 else "send_failed"))
    db.add(BusinessNotification(user_id=cred.user_id,title="New Messenger message",body=f"Customer {sender}: {text[:220]}",kind="message"))
    if code==200: db.add(AIUsage(user_id=cred.user_id,page_id=cred.page_id,units=1))
    db.commit()

async def handle_comment(change:dict, cred:PageCredential, db:Session):
    value=change.get("value") or {}
    # Feed events also cover reactions, posts, edits and deletions.
    if value.get("item") not in (None,"comment") or value.get("verb") not in (None,"add"): return
    comment_id=value.get("comment_id") or value.get("id")
    text=(value.get("message") or "").strip()
    if not comment_id or not text: return
    # Skip comments authored by the Page itself when sender information is available.
    if str(value.get("from",{}).get("id",""))==str(cred.page_id): return
    # Map a comment to the product attached to its published post; count only explicit intent.
    from app.commerce import CommerceDraft, ProductLead, is_interest_intent, record_product_interest
    sender=str(value.get("from",{}).get("id","")).strip()
    parent=str(value.get("post_id") or value.get("parent_id") or value.get("post",{}).get("id") or "")
    parent=parent.split("_",1)[0] if parent else ""
    if sender and parent and is_interest_intent(text):
        draft=db.query(CommerceDraft).filter_by(user_id=cred.user_id,meta_post_id=parent,status="published").first()
        if not draft:
            draft=db.query(CommerceDraft).filter_by(user_id=cred.user_id,meta_post_id=str(value.get("post_id") or ""),status="published").first()
        if draft:
            record_product_interest(db,cred.user_id,draft.lead_id,f"{cred.page_id}:{sender}","facebook_comment")
    products=db.query(Product).filter_by(user_id=cred.user_id,is_active=True).all()
    catalogue="\n".join(f"{p.name} | price BDT {p.price_bdt} | stock {p.stock_qty} | {p.description[:300]}" for p in products)
    if not within_plan_limit(db,cred.user_id): return
    reply=await ai_answer(db,cred.user_id,text,cred.page_name,catalogue)
    if not reply: return
    token=decrypt_token(cred.token_ciphertext)
    code,_=await graph_post(f"{comment_id}/comments",token,{"message":reply})
    db.add(ConversationLog(page_id=cred.page_id,customer_id=str(value.get("from",{}).get("id","unknown")),
        channel="comment",incoming_text=text[:6000],ai_reply=reply[:6000],
        status="sent" if code==200 else "send_failed"))
    db.add(BusinessNotification(user_id=cred.user_id,title="New Page comment",body=text[:250],kind="comment"))
    if code==200: db.add(AIUsage(user_id=cred.user_id,page_id=cred.page_id,units=1))
    db.commit()

@router.get("/webhooks/facebook")
async def verify_webhook(request:Request):
    mode=request.query_params.get("hub.mode")
    token=request.query_params.get("hub.verify_token","")
    challenge=request.query_params.get("hub.challenge","")
    expected=settings.meta_verify_token
    if mode=="subscribe" and expected and hmac.compare_digest(token,expected):
        return PlainTextResponse(challenge)
    raise HTTPException(403,"Webhook verification failed")

@router.post("/webhooks/facebook")
async def facebook_webhook(request:Request, db:Session=Depends(get_db)):
    raw=await request.body()
    verify_signature(raw,request.headers.get("x-hub-signature-256",""))
    payload=json.loads(raw.decode("utf-8"))
    for entry in payload.get("entry",[]):
        page_id=str(entry.get("id",""))
        cred=db.query(PageCredential).filter_by(page_id=page_id,status="active").first()
        if not cred: continue
        for event in entry.get("messaging",[]):
            try: await handle_messenger(event,cred,db)
            except Exception: db.rollback()
        for change in entry.get("changes",[]):
            if change.get("field") in ("feed","comments"):
                try: await handle_comment(change,cred,db)
                except Exception: db.rollback()
    return JSONResponse({"received":True})

@router.get("/automation", response_class=None)
def automation_status(user=Depends(get_current_user),db:Session=Depends(get_db)):
    creds=db.query(PageCredential).filter_by(user_id=user.id).all()
    return {"connected_pages":[{"page_id":c.page_id,"page_name":c.page_name,"status":c.status} for c in creds],
            "ai_provider_mode":"platform_or_customer_key","supported_providers":["gemini","openai","groq"],"ai_ready":True}
