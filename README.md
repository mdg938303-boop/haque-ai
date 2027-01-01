# HAQUE AI BUSINESS OS — SaaS Foundation (Phase 1)

A multi-tenant SaaS starter for Facebook business automation.

## Included
- Public landing page and pricing page
- Customer registration/login with signed HTTP-only session cookie
- Free plan provisioning
- Customer dashboard
- Initial subscription and Page connection data models
- Super-admin overview route (requires an account with `role=admin`)
- Render Blueprint and PostgreSQL configuration
- Meta webhook verification endpoint scaffold

## Phase 2 — Manual payments and subscriptions
- Paid-plan checkout with bKash, Nagad and Rocket receiver choices
- Customer Transaction ID submission and payment history
- Admin payment review queue with approve/reject and notes
- Approval activates the selected plan for 30 days
- Receiver numbers are configurable through `PAYMENT_BKASH_NUMBERS`, `PAYMENT_NAGAD_NUMBERS`, and `PAYMENT_ROCKET_NUMBERS`

Set up the first admin account securely by changing that account's `role` to `admin` in the database. Never expose this as a public registration option. Verify each transaction in the actual wallet before approving; this is manual verification, not a payment gateway.

## Important status
This is a **Phase 1 foundation**, not a production-ready Facebook automation service.
Meta OAuth is intentionally not enabled until the Meta app, callback URL, permissions and review status are configured. The webhook POST currently acknowledges payloads only; it does not send messages or reply to comments. Automated wallet verification/payment gateway, encrypted token vault, background jobs, rate limits, audit logs, email verification, password reset and CSRF protection are still required before public paid launch. This phase is a working manual-payment workflow, not a production-complete billing platform.

## Local run
1. Python 3.11+
2. `pip install -r requirements.txt`
3. Copy `.env.example` to `.env` and set a long random `SECRET_KEY`.
4. `uvicorn main:app --reload`

Open `http://127.0.0.1:8000`.

## Render
Deploy this repository as a Blueprint using `render.yaml`. Set Meta credentials only in Render Environment, never in chat or source code. Confirm current Render plan pricing before deploying paid resources.

## Admin bootstrap
For now, create the first user normally, then promote that user to `role=admin` in the database using a secure database console. Do not expose admin promotion publicly.


## Phase 3 — Super Admin and user management
- Admin overview with registered users, active subscriptions, connected Pages, pending payments and approved payment total
- Search users by name or email
- Suspend and reactivate customer accounts (admins cannot suspend their own account)
- Change a user's plan, status and remaining subscription duration
- Admin routes are protected by the existing admin-role check

### First admin account
Register your own account, then promote it securely in the database: `UPDATE users SET role='admin' WHERE email='YOUR_EMAIL';` Replace the email with your own account email. Never share database credentials or run this for an unknown account.

### Notes
Subscription management is a manual admin tool. It does not yet enforce all plan limits throughout the product, calculate prorated refunds, or provide an audit log. Do not use the displayed approved payment total as audited accounting until reconciliation and audit logging are added.


## Phase 4 — Facebook OAuth module (merged)
- `/connect/facebook` starts Meta OAuth with state validation.
- `/connect/facebook/callback` exchanges the code and fetches authorized Page metadata.
- `/facebook/pending-pages` returns Page metadata from the current session.
- `/webhooks/facebook` verifies Meta webhook challenge and validates `X-Hub-Signature-256`.

### Render environment variables required for Facebook connection
- `META_APP_ID`
- `META_APP_SECRET`
- `META_REDIRECT_URI=https://YOUR-SERVICE.onrender.com/connect/facebook/callback`
- `META_WEBHOOK_VERIFY_TOKEN` (long random secret)
- `META_GRAPH_VERSION` (set to a currently supported version in Meta dashboard)
- `SECRET_KEY` (long random secret; must remain stable across deploys)

Configure the exact redirect URI and webhook URL `https://YOUR-SERVICE.onrender.com/webhooks/facebook`
in Meta for Developers. Meta app review / Advanced Access / business verification may be required.

**Important:** This phase only completes the OAuth and verified webhook foundation. Page access
tokens are deliberately not stored. A production encrypted token vault, tenant-to-page ownership,
page selection UI, webhook event processing, Messenger/comment AI replies, and usage metering
remain future work. Never put Meta secrets in frontend code or send them in chat.


## Phase 5 — AI Engine + Messenger / Comment Automation (foundation)
Added:
- OpenAI-compatible chat completion integration using `OPENAI_API_KEY`
- Encrypted Page token storage using Fernet (`TOKEN_ENCRYPTION_KEY`)
- Tenant ownership checks during Page OAuth connection
- Signed Facebook webhook validation
- Incoming Messenger text auto-reply handler
- Feed/comment event reply handler
- AI usage metering against plan monthly limits
- Conversation event logs and `/automation` status endpoint

### Render secrets required
- `OPENAI_API_KEY`
- `OPENAI_MODEL=gpt-4o-mini` (or a model enabled for your account)
- `TOKEN_ENCRYPTION_KEY` (valid Fernet key; generate securely, keep stable)
- `META_APP_ID`
- `META_APP_SECRET`
- `META_REDIRECT_URI=https://YOUR-SERVICE.onrender.com/connect/facebook/callback`
- `META_VERIFY_TOKEN` (must match Meta webhook verify token)
- `META_GRAPH_VERSION` (use a currently supported Graph API version)

### Database note
This build introduces `page_credentials`, `conversation_logs`, and `ai_usage` tables.
For a fresh database they are created automatically. Existing deployments need a schema migration
before deploying; `create_all()` does not add columns/tables to existing schemas reliably in all setups.
Back up PostgreSQL before any migration.

### Meta configuration and limitations
Subscribe the Page to the required webhook fields for `messages` and `feed` / comments as supported
by the selected Graph API version. Request only permissions approved for your Meta app.
App Review / Advanced Access / business verification may be required before customer Pages work.
Messenger replies must comply with Meta's messaging window and policies. Comment replies are attempted
only for events delivered to the configured webhook and only when the app has the required permission.

This is an integration foundation, not a fully production-certified service. Test with a Page you own
and a test customer before enabling it for paying tenants. Add rate limiting, retry queue, human handoff,
moderation, idempotency, detailed tenant-level audit logs, and stronger migrations before launch.

## Phase 6 — Product catalogue, stock and orders

This build adds tenant-scoped product CRUD (`/products`), inventory quantities, order creation and order status management (`/orders`). Order creation always starts as `pending`; the owner must confirm it before stock is deducted. Cancelling a previously confirmed order restores its reserved quantity. The Messenger AI prompt now receives only the connected tenant's active catalogue, so product answers can use the configured prices and stock rather than generic guesses.

### Database note
New tables: `products`, `customers`, `customer_orders`, and `order_items`. `Base.metadata.create_all()` creates missing tables on a fresh/current deployment, but it is not a general schema migration tool. Back up PostgreSQL and use a proper migration before changing existing columns or production schema. Test the new tables against your existing Render database before enabling customer traffic.

### Phase 6 scope note
The order workspace supports owner-created orders and manual customer confirmation. Automatic extraction of product/quantity/customer details from Messenger into a pending order, followed by a customer-side confirmation conversation, is not yet implemented in this phase. Messenger AI is catalogue-aware, but this should not be described as fully autonomous order taking yet. Product images/uploads are also not included in this phase.

## Phase 7 — Dual AI Provider Architecture
- Google Gemini is the initial platform default (`gemini-2.5-flash`).
- Super Admin configures the shared platform provider at `/admin/ai-settings`.
- Each customer can choose Platform AI or their own API key at `/ai-settings`.
- Customer API keys and platform API keys are encrypted with `TOKEN_ENCRYPTION_KEY`.
- Providers implemented: Gemini API, OpenAI API, and Groq API. More providers can be added through `app/ai_engine.py`.
- ChatGPT Plus/Free subscriptions are not API keys; API usage/billing is separate.
- Set a valid stable Fernet key in Render as `TOKEN_ENCRYPTION_KEY`. Never rotate it without re-encrypting existing stored Page and AI credentials.
- Existing deployments need the new `platform_ai_settings` and `user_ai_settings` tables. `create_all` creates missing tables on startup; use a formal migration for managed production databases.
- Configure Meta and OpenAI/Gemini/Groq credentials only in secure server settings. Never commit or share keys in chat.

## Phase 8 additions (CRM, Inbox, Analytics & Notifications)

- `/crm`: tenant-scoped customer directory, search, profile editing, order count and order value.
- `/inbox`: Messenger/comment automation logs for the signed-in tenant. Human replies are available for Messenger text conversations; Meta permissions and its messaging window still apply. Comment entries are currently activity-only.
- `/analytics`: order value (excluding cancelled orders), order counts by status, customer count, AI usage total, conversation log count and low-stock products.
- `/notifications`: tenant-scoped activity center. New orders, order status changes, Messenger messages and Page comments create notifications.
- New database table: `business_notifications`. Existing installations using `Base.metadata.create_all()` create this new table automatically; this phase does not alter existing table columns.

### Phase 8 limitations

This phase adds the application-side CRM/inbox/analytics views, but does not complete Meta App Review, guarantee webhook delivery, add realtime push notifications, or enable manual comment replies. Messenger replies can fail when the Page lacks required permissions or the conversation is outside Meta's allowed messaging window. Validate these features with a real Meta test Page before production use.

## Phase 9 — Advanced AI Automation

Phase 9 adds a deterministic Messenger order-capture flow in front of the AI fallback:

- A customer can start an order, choose a product (or be offered the only active in-stock product), enter quantity, name, phone and delivery address.
- The bot shows an order summary and creates the order only after the customer explicitly replies with a confirmation such as `হ্যাঁ`, `নিশ্চিত`, or `confirm`.
- The created order remains `pending` for the business to review in the Orders panel. Stock is not deducted until the business changes the order status to `confirmed`.
- Customers can cancel an in-progress order by sending `বাতিল` or `cancel`.
- Customers can request a human agent; the system creates a notification and stops automatic AI replies for that sender until a human handles the conversation.
- Bengali and English digits are accepted for quantity and phone number input.
- Product facts are taken from the tenant's active catalogue; the AI fallback receives the same catalogue context and is instructed not to invent prices or stock.

A new `automation_sessions` table stores each Page/customer conversation state. `Base.metadata.create_all()` creates this new table on startup for fresh deployments; it does not migrate or alter existing columns. For an existing production database, back it up and run the appropriate migration before deploying schema changes.

**Important limitations:** This is a Phase 9 order-capture foundation, not a guarantee of live Meta delivery. Facebook Page messaging permissions, webhook subscriptions, App Review/Advanced Access, the applicable messaging window and Meta policies still apply. Live Meta delivery, real customer traffic, payment collection and production security have not been verified by this build. Never request or paste Facebook passwords or access tokens into chat.


## Phase 10 — Meta/Facebook integration foundation

This phase improves the Meta connection workflow. It exchanges the OAuth code, attempts the long-lived user-token exchange, retrieves Pages, encrypts Page access tokens, and attempts to subscribe each connected Page to the configured Page webhook fields. A successful OAuth callback does **not** mean Meta has approved the app or that live messaging is enabled.

### Render environment variables

Set these in the Render service environment (never paste secrets into chat):

- `META_APP_ID` — Meta app ID
- `META_APP_SECRET` — Meta app secret
- `META_REDIRECT_URI=https://YOUR-SERVICE.onrender.com/connect/facebook/callback` — must exactly match the URI configured in Meta Login settings
- `META_VERIFY_TOKEN` — your own long random verification string; must match the Webhooks configuration
- `META_GRAPH_VERSION=v27.0` — use a Graph API version currently supported by your Meta app
- `TOKEN_ENCRYPTION_KEY` — valid Fernet key; keep stable or existing encrypted Page tokens cannot be decrypted
- `SECRET_KEY` — long random session secret; keep stable

### Meta dashboard configuration required

1. Create/configure a Meta app with the Facebook Login product and the Webhooks product.
2. In Facebook Login settings, add the exact Render callback URL above as a valid OAuth redirect URI and enable the required client OAuth settings.
3. In Webhooks, choose the **Page** object and set callback URL to `https://YOUR-SERVICE.onrender.com/webhooks/facebook`; enter the same `META_VERIFY_TOKEN`.
4. Subscribe the app-level Page webhook to `feed` and `messages` (and the message-related fields used by the product). The code also attempts a Page-level subscription after OAuth. Meta only delivers events when both app-level and Page-level subscriptions are configured.
5. Add the minimum permissions needed for the actual product flow. This build requests `pages_show_list`, `pages_read_engagement`, `pages_manage_metadata`, `pages_messaging`, `pages_read_user_content`, and `pages_manage_engagement`. Some permissions/features require App Review and Advanced Access before customers outside app roles can use them.
6. Complete Meta's privacy policy, data deletion instructions/callback, app icon, business verification where required, and review screencasts before public launch.

### New diagnostic endpoints

- `GET /facebook/integration-status` — authenticated, tenant-scoped connection and webhook status; does not expose tokens.
- `POST /facebook/pages/{page_id}/subscribe` — authenticated; retries Page-level webhook subscription for a Page owned by the signed-in workspace.

### Important limits

- Meta App Review/Advanced Access cannot be completed by code alone; the app owner must configure and submit it in Meta for Developers.
- The app-level Page webhook subscription must be configured in Meta's dashboard; Page-level subscription alone is insufficient.
- OAuth, Graph API calls, permissions, webhook delivery, and Messenger sending still require live testing with a real Meta app and Page.
- Keep the Page token encryption key stable. Rotating it without re-encrypting stored tokens will invalidate saved credentials.
- Follow Meta's messaging policies and permitted response windows. Do not send unsolicited messages.

## Phase 11 — Billing & subscription reliability

- Manual bKash, Nagad and Rocket payment submission remains the supported payment path until valid merchant/API credentials are configured.
- Transaction IDs are normalized and duplicate submissions are rejected without regard to case or surrounding whitespace.
- Admin payment review supports pending/approved/rejected filters. Approval activates a 30-day subscription; if a current paid subscription is still active, the new term starts after its current end date.
- Expired subscriptions are marked expired when the customer dashboard is opened.
- Customers can view their full payment history and open/print a receipt as PDF. A receipt clearly distinguishes a pending submission from an approved payment.
- Invoice IDs use the payment record ID (`HAQ-000001` style); no separate invoice database migration is required.

### Payment provider limitation
This release does not claim automatic wallet verification or automatic bKash/Nagad/Rocket settlement. Production auto-pay requires an approved merchant account, provider-issued API credentials, callback/webhook configuration, and provider-side verification. Never put wallet PINs, OTPs, or API secrets into chat or source control. Confirm that the receiving account type is permitted for commercial subscription collections before publishing it.


---

# Phase 12 — Production hardening

## Security additions
- Strong `SECRET_KEY` is required when `ENVIRONMENT=production`.
- Session cookies are HttpOnly, SameSite=Lax, configurable Secure, and expire using `SESSION_DAYS`.
- Login and registration have a per-process IP rate limit (default 8 attempts / 5 minutes).
- Security headers include frame/content-type/referrer/permissions protections and production HSTS.
- `/ready` checks database connectivity; `/health` reports application liveness.
- Secrets, local databases, logs and backup files are excluded by `.gitignore`.

## Render deployment
1. Push the project to a private GitHub repository.
2. Create the Render Blueprint from `render.yaml`.
3. Keep `ENVIRONMENT=production`, `SESSION_HTTPS_ONLY=true`, and the generated `SECRET_KEY`.
4. Set Meta app credentials and callback URL in Render Environment.
5. Confirm `/ready` returns `{"status":"ready","database":"connected"}`.
6. Redeploy after changing environment variables.

## Backups
Run `python -m scripts.backup_db` from a trusted environment with database access configured. SQLite uses the online backup API. PostgreSQL uses `pg_dump` and needs PostgreSQL client tools. Configure independent encrypted off-site backups; do not store the only backup on Render. See `scripts/restore_db.md`.

## Limitations
- Login limiter is in-memory and per process. Use Redis before running multiple instances.
- Backups are operator-run, not a scheduled managed backup service.
- `create_all()` remains for compatibility; it does not alter existing columns. Use reviewed migrations for future schema changes.
- Real Meta OAuth/webhook tests, payment provider credentials/approval, security review and staging deployment are still required before launch.


---

# Phase 13 — Release preparation and integration checklist

This phase provides a consistent environment template, deployment preflight checker,
and operator checklist for Render, Meta, AI providers, and manual payments.

Run `python -m scripts.preflight` after configuring environment variables.
It checks configuration presence without printing secret values.
Follow `scripts/RELEASE_CHECKLIST.md` before accepting real customers.

**Not performed by this ZIP:** no Render deployment, Meta authorization, App Review,
live webhook delivery, paid AI API call, wallet transfer, or live payment verification.
These require your accounts, credentials, approvals, and explicit deployment actions.


---

# Phase 14 — HAQUE AI COMMERCE OS foundation

Configured product decisions:
- Product research sources: marketplace and supplier (candidate details are currently entered by the operator; automated source discovery/connectors are not yet implemented).
- Facebook content: AI-assisted drafts require explicit owner approval before publishing.
- Demand model: track unique customer interest per product; 100 unique interested customers is a threshold to start a pre-order interest campaign, not proof of paid orders.
- AI for commerce copy: Claude is attempted first; Gemini is used as fallback. Configure `CLAUDE_API_KEY` and `GEMINI_API_KEY` in Render Environment.

New Commerce Studio routes:
- `/commerce` — candidate and demand workspace.
- `POST /commerce/leads` — add a marketplace/supplier candidate.
- `POST /commerce/leads/{id}/draft` — generate an AI-assisted draft.
- `POST /commerce/drafts/{id}/approve` — explicit approval step.
- `POST /commerce/drafts/{id}/publish` — publish an approved text post to a selected connected Page.
- `POST /commerce/leads/{id}/interest` — record a unique interest or pre-order-interest record.

Current phase limitations:
- Marketplace/supplier crawling, automatic product image licensing checks, automated comment-to-interest attribution, automatic pre-order messaging and payment/order capture are not implemented in this phase.
- Interest records are currently entered through the Commerce Studio operator form. A future webhook integration must use stable Meta customer IDs and deduplicate events before automatically counting interest.
- Publishing requires a connected Page, working Meta permissions, a valid token and successful live Graph API access. Test with a Page you own before production use.
- Product interest is not a purchase commitment. Do not buy stock solely from likes/comments; validate supplier cost, shipping, return terms and actual pre-orders first.


## Phase 15 — AI research and Facebook demand tracking

- Added a Commerce Research report table and an owner-triggered AI assessment action for each candidate.
- Research uses Claude first and Gemini as fallback. It assesses only the supplied product details and clearly states that source URLs, marketplace listings, supplier identities, prices and stock have not been independently fetched or verified.
- Facebook Page comment events are mapped to a published Commerce Studio post using the exact Meta post ID. Comments that express product intent are recorded against that product.
- Messenger messages that mention a candidate product and contain an interest signal are recorded against that product.
- Interest records are deduplicated per workspace, product and Page-scoped customer ID.
- A Business Notification is created when a product reaches 100 unique interested customers.
- The existing AI comment/Messenger reply flow remains subject to Meta permissions, platform messaging rules and the configured AI usage limits.

### Important deployment and operational notes

- New database tables are created by the existing SQLAlchemy metadata initialization when the service starts. No existing tables are altered by this phase.
- Add `CLAUDE_API_KEY` and `GEMINI_API_KEY` to the Render service environment for the research and content fallback.
- Meta Page webhook delivery requires a valid Meta App secret, configured webhook verify token, connected Page credentials, and successful Page webhook subscription. Verify `/facebook/integration-status` after connecting the Page.
- The product research action is AI-assisted analysis of operator-supplied candidate information. It is not a marketplace crawler or supplier verification service. Direct marketplace crawling needs approved provider APIs/feeds and their credentials/terms.
- The 100-customer threshold is a demand signal only. It does not create paid orders, reserve stock or authorize purchasing inventory.
