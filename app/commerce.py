"""HAQUE AI COMMERCE OS — demand validation and approval-first publishing."""
from datetime import datetime, timezone
import os
import httpx
from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import String, Integer, DateTime, ForeignKey, Text, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column, Session
from app.db import Base, get_db
from app.models import PageCredential, BusinessNotification
from app.security import get_current_user
from app.automation import decrypt_token, graph_post

router = APIRouter()
templates = Jinja2Templates(directory="app/templates")
TARGET_INTEREST = 100

def now():
    return datetime.now(timezone.utc)

class ProductLead(Base):
    __tablename__ = "commerce_product_leads"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    title: Mapped[str] = mapped_column(String(180))
    source_type: Mapped[str] = mapped_column(String(30), default="marketplace")
    source_url: Mapped[str] = mapped_column(String(1000), default="")
    supplier_name: Mapped[str] = mapped_column(String(180), default="")
    estimated_cost_bdt: Mapped[int] = mapped_column(Integer, default=0)
    notes: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(30), default="research")
    created_at: Mapped[object] = mapped_column(DateTime(timezone=True), default=now)


class CommerceResearch(Base):
    __tablename__ = "commerce_research_reports"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    lead_id: Mapped[int] = mapped_column(ForeignKey("commerce_product_leads.id"), index=True)
    score: Mapped[int] = mapped_column(Integer, default=0)
    recommendation: Mapped[str] = mapped_column(String(40), default="review")
    report_text: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[object] = mapped_column(DateTime(timezone=True), default=now)

class CommerceDraft(Base):
    __tablename__ = "commerce_content_drafts"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    lead_id: Mapped[int] = mapped_column(ForeignKey("commerce_product_leads.id"), index=True)
    caption: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(30), default="pending_approval", index=True)
    approved_at: Mapped[object] = mapped_column(DateTime(timezone=True), nullable=True)
    published_at: Mapped[object] = mapped_column(DateTime(timezone=True), nullable=True)
    page_id: Mapped[str] = mapped_column(String(100), default="")
    meta_post_id: Mapped[str] = mapped_column(String(180), default="")

class ProductInterest(Base):
    __tablename__ = "commerce_product_interests"
    __table_args__ = (UniqueConstraint("user_id", "lead_id", "customer_key", name="uq_commerce_customer_interest"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    lead_id: Mapped[int] = mapped_column(ForeignKey("commerce_product_leads.id"), index=True)
    customer_key: Mapped[str] = mapped_column(String(160))
    interest_type: Mapped[str] = mapped_column(String(30), default="interest")
    channel: Mapped[str] = mapped_column(String(30), default="manual")
    created_at: Mapped[object] = mapped_column(DateTime(timezone=True), default=now)


def is_interest_intent(text: str) -> bool:
    value = (text or "").lower()
    words = ("interested", "interest", "want", "need", "price", "available", "কিনতে চাই", "আগ্রহী", "দাম", "নিব", "নিতে চাই", "প্রি-অর্ডার", "preorder", "pre-order")
    return any(word in value for word in words)

def record_product_interest(db: Session, user_id: int, lead_id: int, customer_key: str, channel: str="facebook"):
    key = (customer_key or "").strip()[:160]
    if not key:
        return False
    existing = db.query(ProductInterest).filter_by(user_id=user_id, lead_id=lead_id, customer_key=key).first()
    if existing:
        return False
    before = db.query(func.count(ProductInterest.id)).filter_by(user_id=user_id, lead_id=lead_id, interest_type="interest").scalar() or 0
    db.add(ProductInterest(user_id=user_id, lead_id=lead_id, customer_key=key, interest_type="interest", channel=channel[:30]))
    db.flush()
    if before < TARGET_INTEREST <= before + 1:
        lead = db.query(ProductLead).filter_by(id=lead_id, user_id=user_id).first()
        db.add(BusinessNotification(user_id=user_id, title="Product interest target reached", body=f"{lead.title if lead else 'Product'} reached {TARGET_INTEREST} unique interested customers. Validate supplier terms and pre-orders before buying stock.", kind="commerce"))
    return True

async def research_product(lead: ProductLead):
    prompt = ("Act as a cautious Bangladesh ecommerce product analyst. Use ONLY supplied facts. Do not claim you browsed or verified links, prices, supplier legitimacy, demand or availability. "
      "Write a Bangla report: likely buyers, competition checks, supplier checks, cost risks, next validation steps. End with SCORE: N (0-100) and DECISION: TEST or HOLD. A score is not proof of demand. "
      f"Candidate: {lead.title}. Source type: {lead.source_type}. Source URL (not fetched): {lead.source_url or 'not supplied'}. Supplier: {lead.supplier_name or 'not supplied'}. Estimated cost BDT: {lead.estimated_cost_bdt}. Notes: {lead.notes[:3000]}")
    async with httpx.AsyncClient(timeout=35) as client:
        ck = os.getenv("CLAUDE_API_KEY", "").strip()
        gk = os.getenv("GEMINI_API_KEY", "").strip()
        if ck:
            try:
                r = await client.post("https://api.anthropic.com/v1/messages", headers={"x-api-key": ck, "anthropic-version": "2023-06-01"}, json={"model": os.getenv("CLAUDE_MODEL", "claude-sonnet-4-20250514"), "max_tokens": 700, "messages": [{"role": "user", "content": prompt}]})
                if r.status_code == 200:
                    report = "\n".join(x.get("text", "") for x in r.json().get("content", []) if x.get("type") == "text").strip()
                    if report:
                        import re
                        m = re.search(r"SCORE\s*:\s*(\d{1,3})", report, re.I)
                        d = re.search(r"DECISION\s*:\s*(TEST|HOLD)", report, re.I)
                        return max(0, min(100, int(m.group(1)))) if m else 50, "test" if d and d.group(1).lower() == "test" else "hold", report
            except (httpx.HTTPError, ValueError, KeyError):
                pass
        if gk:
            try:
                r = await client.post("https://generativelanguage.googleapis.com/v1beta/models/" + os.getenv("GEMINI_MODEL", "gemini-2.5-flash") + ":generateContent", headers={"x-goog-api-key": gk}, json={"contents": [{"parts": [{"text": prompt}]}]})
                if r.status_code == 200:
                    report = "\n".join(x.get("text", "") for x in r.json().get("candidates", [{}])[0].get("content", {}).get("parts", []) if x.get("text")).strip()
                    if report:
                        import re
                        m = re.search(r"SCORE\s*:\s*(\d{1,3})", report, re.I)
                        d = re.search(r"DECISION\s*:\s*(TEST|HOLD)", report, re.I)
                        return max(0, min(100, int(m.group(1)))) if m else 50, "test" if d and d.group(1).lower() == "test" else "hold", report
            except (httpx.HTTPError, ValueError, KeyError, IndexError):
                pass
    return 0, "hold", "AI research unavailable. Configure Claude/Gemini API keys and retry. No external source has been verified."

async def make_caption(title: str, notes: str) -> str:
    prompt = ("Write a truthful, concise Bangla Facebook product-interest post for HAQUE MART. "
              "Do not invent price, stock, delivery, brand, specifications or availability. "
              "Say this is a demand-check post and ask interested people to comment INTEREST. "
              "Do not claim the product is available. Product: " + title + ". Notes: " + notes[:2500])
    claude_key = os.getenv("CLAUDE_API_KEY", "").strip()
    gemini_key = os.getenv("GEMINI_API_KEY", "").strip()
    async with httpx.AsyncClient(timeout=35) as client:
        if claude_key:
            try:
                r = await client.post("https://api.anthropic.com/v1/messages",
                    headers={"x-api-key": claude_key, "anthropic-version": "2023-06-01", "content-type": "application/json"},
                    json={"model": os.getenv("CLAUDE_MODEL", "claude-sonnet-4-20250514"), "max_tokens": 500,
                          "messages": [{"role": "user", "content": prompt}]})
                if r.status_code == 200:
                    parts = r.json().get("content", [])
                    result = "\n".join(x.get("text", "") for x in parts if x.get("type") == "text").strip()
                    if result: return result
            except httpx.HTTPError:
                pass
        if gemini_key:
            try:
                r = await client.post(
                    "https://generativelanguage.googleapis.com/v1beta/models/" + os.getenv("GEMINI_MODEL", "gemini-2.5-flash") + ":generateContent",
                    headers={"x-goog-api-key": gemini_key},
                    json={"contents": [{"role": "user", "parts": [{"text": prompt}]}]})
                if r.status_code == 200:
                    parts = r.json().get("candidates", [{}])[0].get("content", {}).get("parts", [])
                    result = "\n".join(x.get("text", "") for x in parts if x.get("text")).strip()
                    if result: return result
            except (httpx.HTTPError, ValueError, IndexError, KeyError):
                pass
    return (f"🛍️ HAQUE MART-এ নতুন একটি পণ্যের চাহিদা যাচাই করছি: {title}\n\n"
            "পণ্যটি পছন্দ হলে কমেন্টে INTEREST লিখুন। পর্যাপ্ত আগ্রহ পাওয়া গেলে "
            "প্রি-অর্ডারের বিস্তারিত জানানো হবে। এটি এখনো স্টকে নেই; এই পোস্টটি অর্ডার বা পেমেন্টের নিশ্চয়তা নয়।")

def owned_lead(db: Session, lead_id: int, user_id: int):
    row = db.query(ProductLead).filter_by(id=lead_id, user_id=user_id).first()
    if not row: raise HTTPException(404, "Product candidate not found")
    return row

@router.get("/commerce")
def commerce_home(request: Request, user=Depends(get_current_user), db: Session=Depends(get_db)):
    leads = db.query(ProductLead).filter_by(user_id=user.id).order_by(ProductLead.id.desc()).all()
    rows = []
    for lead in leads:
        interest = db.query(func.count(ProductInterest.id)).filter_by(user_id=user.id, lead_id=lead.id, interest_type="interest").scalar() or 0
        preorder = db.query(func.count(ProductInterest.id)).filter_by(user_id=user.id, lead_id=lead.id, interest_type="preorder").scalar() or 0
        drafts = db.query(CommerceDraft).filter_by(user_id=user.id, lead_id=lead.id).order_by(CommerceDraft.id.desc()).all()
        latest_research = db.query(CommerceResearch).filter_by(user_id=user.id, lead_id=lead.id).order_by(CommerceResearch.id.desc()).first()
        rows.append({"lead": lead, "interest": interest, "preorder": preorder, "target_reached": interest >= TARGET_INTEREST, "drafts": drafts, "research": latest_research})
    pages = db.query(PageCredential).filter_by(user_id=user.id, status="active").all()
    return templates.TemplateResponse("commerce.html", {"request": request, "user": user, "rows": rows, "pages": pages, "target": TARGET_INTEREST})

@router.post("/commerce/leads")
def add_lead(title: str=Form(), source_type: str=Form("marketplace"), source_url: str=Form(""),
             supplier_name: str=Form(""), estimated_cost_bdt: int=Form(0), notes: str=Form(""),
             user=Depends(get_current_user), db: Session=Depends(get_db)):
    if source_type not in ("marketplace", "supplier"): raise HTTPException(400, "Invalid research source")
    if not title.strip() or estimated_cost_bdt < 0: raise HTTPException(400, "Enter a product name and valid estimated cost")
    db.add(ProductLead(user_id=user.id, title=title.strip()[:180], source_type=source_type,
        source_url=source_url.strip()[:1000], supplier_name=supplier_name.strip()[:180],
        estimated_cost_bdt=estimated_cost_bdt, notes=notes.strip()[:5000]))
    db.commit()
    return RedirectResponse("/commerce?added=1", 303)


@router.post("/commerce/leads/{lead_id}/research")
async def run_research(lead_id: int, user=Depends(get_current_user), db: Session=Depends(get_db)):
    lead = owned_lead(db, lead_id, user.id)
    score, decision, report = await research_product(lead)
    db.add(CommerceResearch(user_id=user.id, lead_id=lead.id, score=score, recommendation=decision, report_text=report))
    db.commit()
    return RedirectResponse("/commerce?research=done", 303)

@router.post("/commerce/leads/{lead_id}/draft")
async def create_draft(lead_id: int, user=Depends(get_current_user), db: Session=Depends(get_db)):
    lead = owned_lead(db, lead_id, user.id)
    caption = await make_caption(lead.title, lead.notes)
    db.add(CommerceDraft(user_id=user.id, lead_id=lead.id, caption=caption, status="pending_approval"))
    db.commit()
    return RedirectResponse("/commerce?draft=created", 303)

@router.post("/commerce/drafts/{draft_id}/approve")
def approve_draft(draft_id: int, user=Depends(get_current_user), db: Session=Depends(get_db)):
    draft = db.query(CommerceDraft).filter_by(id=draft_id, user_id=user.id).first()
    if not draft: raise HTTPException(404, "Draft not found")
    if draft.status != "pending_approval": raise HTTPException(400, "Only pending drafts can be approved")
    draft.status = "approved"
    draft.approved_at = now()
    db.commit()
    return RedirectResponse("/commerce?approved=1", 303)

@router.post("/commerce/drafts/{draft_id}/publish")
async def publish_draft(draft_id: int, page_id: str=Form(), user=Depends(get_current_user), db: Session=Depends(get_db)):
    draft = db.query(CommerceDraft).filter_by(id=draft_id, user_id=user.id).first()
    if not draft: raise HTTPException(404, "Draft not found")
    if draft.status != "approved": raise HTTPException(400, "Approve the draft before publishing")
    cred = db.query(PageCredential).filter_by(user_id=user.id, page_id=page_id, status="active").first()
    if not cred: raise HTTPException(404, "Connected Page not found")
    code, payload = await graph_post(f"{cred.page_id}/feed", decrypt_token(cred.token_ciphertext), {"message": draft.caption})
    if code != 200 or not payload.get("id"):
        raise HTTPException(502, "Meta did not confirm the post. Check Page permissions and try again.")
    draft.status = "published"
    draft.published_at = now()
    draft.page_id = cred.page_id
    draft.meta_post_id = str(payload["id"])[:180]
    db.commit()
    return RedirectResponse("/commerce?published=1", 303)

@router.post("/commerce/leads/{lead_id}/interest")
def add_interest(lead_id: int, customer_key: str=Form(), interest_type: str=Form("interest"),
                 channel: str=Form("manual"), user=Depends(get_current_user), db: Session=Depends(get_db)):
    owned_lead(db, lead_id, user.id)
    if interest_type not in ("interest", "preorder"): raise HTTPException(400, "Invalid interest type")
    key = customer_key.strip()[:160]
    if not key: raise HTTPException(400, "A unique customer identifier is required")
    if not db.query(ProductInterest).filter_by(user_id=user.id, lead_id=lead_id, customer_key=key).first():
        db.add(ProductInterest(user_id=user.id, lead_id=lead_id, customer_key=key,
                               interest_type=interest_type, channel=channel[:30]))
        db.commit()
    return RedirectResponse("/commerce", 303)
