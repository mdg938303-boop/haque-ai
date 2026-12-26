from sqlalchemy import String, Integer, Boolean, DateTime, ForeignKey, Text
from datetime import datetime, timezone
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.db import Base
class User(Base):
    __tablename__="users"
    id: Mapped[int]=mapped_column(primary_key=True)
    name: Mapped[str]=mapped_column(String(120))
    email: Mapped[str]=mapped_column(String(255),unique=True,index=True)
    password_hash: Mapped[str]=mapped_column(String(255))
    role: Mapped[str]=mapped_column(String(20),default="customer")
    is_active: Mapped[bool]=mapped_column(Boolean,default=True)
class Plan(Base):
    __tablename__="plans"
    id: Mapped[int]=mapped_column(primary_key=True)
    name: Mapped[str]=mapped_column(String(80))
    code: Mapped[str]=mapped_column(String(40),unique=True)
    price_bdt: Mapped[int]=mapped_column(Integer,default=0)
    page_limit: Mapped[int]=mapped_column(Integer,default=1)
    monthly_ai_limit: Mapped[int]=mapped_column(Integer,default=100)
    features: Mapped[str]=mapped_column(Text,default="")
class Subscription(Base):
    __tablename__="subscriptions"
    id: Mapped[int]=mapped_column(primary_key=True)
    user_id: Mapped[int]=mapped_column(ForeignKey("users.id"),index=True)
    plan_id: Mapped[int]=mapped_column(ForeignKey("plans.id"))
    status: Mapped[str]=mapped_column(String(20),default="pending")
    started_at: Mapped[object]=mapped_column(DateTime(timezone=True),nullable=True)
    ends_at: Mapped[object]=mapped_column(DateTime(timezone=True),nullable=True)
class PageConnection(Base):
    __tablename__="page_connections"
    id: Mapped[int]=mapped_column(primary_key=True)
    user_id: Mapped[int]=mapped_column(ForeignKey("users.id"),index=True)
    page_id: Mapped[str]=mapped_column(String(100),index=True)
    page_name: Mapped[str]=mapped_column(String(200))
    status: Mapped[str]=mapped_column(String(30),default="pending")
    # Never store raw tokens until encryption/key management is implemented.


class Payment(Base):
    __tablename__="payments"
    id: Mapped[int]=mapped_column(primary_key=True)
    user_id: Mapped[int]=mapped_column(ForeignKey("users.id"),index=True)
    plan_id: Mapped[int]=mapped_column(ForeignKey("plans.id"))
    method: Mapped[str]=mapped_column(String(20))
    receiver_number: Mapped[str]=mapped_column(String(30))
    sender_number: Mapped[str]=mapped_column(String(30),default="")
    transaction_id: Mapped[str]=mapped_column(String(120),unique=True,index=True)
    amount_bdt: Mapped[int]=mapped_column(Integer)
    status: Mapped[str]=mapped_column(String(20),default="pending",index=True)
    admin_note: Mapped[str]=mapped_column(String(500),default="")
    created_at: Mapped[object]=mapped_column(DateTime(timezone=True),default=lambda: datetime.now(timezone.utc))
    reviewed_at: Mapped[object]=mapped_column(DateTime(timezone=True),nullable=True)



class PageCredential(Base):
    __tablename__="page_credentials"
    id: Mapped[int]=mapped_column(primary_key=True)
    user_id: Mapped[int]=mapped_column(ForeignKey("users.id"),index=True)
    page_id: Mapped[str]=mapped_column(String(100),unique=True,index=True)
    page_name: Mapped[str]=mapped_column(String(200))
    token_ciphertext: Mapped[str]=mapped_column(Text)
    status: Mapped[str]=mapped_column(String(20),default="active")
    created_at: Mapped[object]=mapped_column(DateTime(timezone=True),default=lambda: datetime.now(timezone.utc))

class ConversationLog(Base):
    __tablename__="conversation_logs"
    id: Mapped[int]=mapped_column(primary_key=True)
    page_id: Mapped[str]=mapped_column(String(100),index=True)
    customer_id: Mapped[str]=mapped_column(String(120),index=True)
    channel: Mapped[str]=mapped_column(String(20),default="messenger")
    incoming_text: Mapped[str]=mapped_column(Text,default="")
    ai_reply: Mapped[str]=mapped_column(Text,default="")
    status: Mapped[str]=mapped_column(String(30),default="processed")
    created_at: Mapped[object]=mapped_column(DateTime(timezone=True),default=lambda: datetime.now(timezone.utc))

class AIUsage(Base):
    __tablename__="ai_usage"
    id: Mapped[int]=mapped_column(primary_key=True)
    user_id: Mapped[int]=mapped_column(ForeignKey("users.id"),index=True)
    page_id: Mapped[str]=mapped_column(String(100),default="")
    units: Mapped[int]=mapped_column(Integer,default=1)
    created_at: Mapped[object]=mapped_column(DateTime(timezone=True),default=lambda: datetime.now(timezone.utc))


class Product(Base):
    __tablename__="products"
    id: Mapped[int]=mapped_column(primary_key=True)
    user_id: Mapped[int]=mapped_column(ForeignKey("users.id"),index=True)
    name: Mapped[str]=mapped_column(String(180))
    sku: Mapped[str]=mapped_column(String(80),default="")
    description: Mapped[str]=mapped_column(Text,default="")
    price_bdt: Mapped[int]=mapped_column(Integer,default=0)
    stock_qty: Mapped[int]=mapped_column(Integer,default=0)
    is_active: Mapped[bool]=mapped_column(Boolean,default=True)
    created_at: Mapped[object]=mapped_column(DateTime(timezone=True),default=lambda: datetime.now(timezone.utc))

class Customer(Base):
    __tablename__="customers"
    id: Mapped[int]=mapped_column(primary_key=True)
    user_id: Mapped[int]=mapped_column(ForeignKey("users.id"),index=True)
    channel_id: Mapped[str]=mapped_column(String(120),default="",index=True)
    name: Mapped[str]=mapped_column(String(160),default="")
    phone: Mapped[str]=mapped_column(String(40),default="")
    address: Mapped[str]=mapped_column(Text,default="")
    created_at: Mapped[object]=mapped_column(DateTime(timezone=True),default=lambda: datetime.now(timezone.utc))

class CustomerOrder(Base):
    __tablename__="customer_orders"
    id: Mapped[int]=mapped_column(primary_key=True)
    user_id: Mapped[int]=mapped_column(ForeignKey("users.id"),index=True)
    customer_id: Mapped[int]=mapped_column(ForeignKey("customers.id"),index=True)
    status: Mapped[str]=mapped_column(String(30),default="pending",index=True)
    total_bdt: Mapped[int]=mapped_column(Integer,default=0)
    notes: Mapped[str]=mapped_column(Text,default="")
    confirmation_required: Mapped[bool]=mapped_column(Boolean,default=True)
    created_at: Mapped[object]=mapped_column(DateTime(timezone=True),default=lambda: datetime.now(timezone.utc))

class OrderItem(Base):
    __tablename__="order_items"
    id: Mapped[int]=mapped_column(primary_key=True)
    order_id: Mapped[int]=mapped_column(ForeignKey("customer_orders.id"),index=True)
    product_id: Mapped[int]=mapped_column(ForeignKey("products.id"))
    product_name: Mapped[str]=mapped_column(String(180))
    quantity: Mapped[int]=mapped_column(Integer,default=1)
    unit_price_bdt: Mapped[int]=mapped_column(Integer,default=0)

class PlatformAISetting(Base):
    __tablename__="platform_ai_settings"
    id: Mapped[int]=mapped_column(primary_key=True)
    provider: Mapped[str]=mapped_column(String(40),default="gemini")
    model: Mapped[str]=mapped_column(String(120),default="gemini-3.5-flash-lite")
    api_key_ciphertext: Mapped[str]=mapped_column(Text,default="")
    enabled: Mapped[bool]=mapped_column(Boolean,default=True)
    updated_at: Mapped[object]=mapped_column(DateTime(timezone=True),default=lambda: datetime.now(timezone.utc))

class UserAISetting(Base):
    __tablename__="user_ai_settings"
    id: Mapped[int]=mapped_column(primary_key=True)
    user_id: Mapped[int]=mapped_column(ForeignKey("users.id"),unique=True,index=True)
    mode: Mapped[str]=mapped_column(String(30),default="platform") # platform | own_key
    provider: Mapped[str]=mapped_column(String(40),default="gemini")
    model: Mapped[str]=mapped_column(String(120),default="gemini-3.5-flash-lite")
    api_key_ciphertext: Mapped[str]=mapped_column(Text,default="")
    enabled: Mapped[bool]=mapped_column(Boolean,default=True)
    updated_at: Mapped[object]=mapped_column(DateTime(timezone=True),default=lambda: datetime.now(timezone.utc))


class BusinessNotification(Base):
    __tablename__="business_notifications"
    id: Mapped[int]=mapped_column(primary_key=True)
    user_id: Mapped[int]=mapped_column(ForeignKey("users.id"),index=True)
    title: Mapped[str]=mapped_column(String(180))
    body: Mapped[str]=mapped_column(Text,default="")
    kind: Mapped[str]=mapped_column(String(40),default="activity")
    is_read: Mapped[bool]=mapped_column(Boolean,default=False,index=True)
    created_at: Mapped[object]=mapped_column(DateTime(timezone=True),default=lambda: datetime.now(timezone.utc))


class AutomationSession(Base):
    __tablename__="automation_sessions"
    id: Mapped[int]=mapped_column(primary_key=True)
    user_id: Mapped[int]=mapped_column(ForeignKey("users.id"),index=True)
    page_id: Mapped[str]=mapped_column(String(100),index=True)
    customer_id: Mapped[str]=mapped_column(String(120),index=True)
    state: Mapped[str]=mapped_column(String(40),default="idle")
    data_json: Mapped[str]=mapped_column(Text,default="{}")
    updated_at: Mapped[object]=mapped_column(DateTime(timezone=True),default=lambda: datetime.now(timezone.utc))


class MetaPageWebhook(Base):
    __tablename__ = "meta_page_webhooks"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    page_id: Mapped[str] = mapped_column(String(100), unique=True, index=True)
    status: Mapped[str] = mapped_column(String(30), default="pending")
    subscribed_fields: Mapped[str] = mapped_column(Text, default="")
    last_error: Mapped[str] = mapped_column(Text, default="")
    updated_at: Mapped[object] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
