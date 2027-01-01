# HAQUE AI BUSINESS OS release checklist

## Application and hosting
- [ ] Render service builds successfully from the intended GitHub branch.
- [ ] `/health` and `/ready` return healthy responses.
- [ ] Run `python -m scripts.preflight`; resolve all errors and review warnings.
- [ ] Confirm a persistent PostgreSQL database is attached; do not rely on ephemeral local storage.
- [ ] Generate and securely store `SECRET_KEY` and `TOKEN_ENCRYPTION_KEY`; never rotate the encryption key without re-encrypting stored credentials.
- [ ] Create the first Super Admin account and set `ADMIN_EMAIL` to that account's email.

## Meta / Facebook
- [ ] Configure the Meta App ID, App Secret, Verify Token and exact OAuth Redirect URI in Render Environment.
- [ ] Configure Facebook Login and Page webhooks in Meta for Developers.
- [ ] Set the callback URL to `https://YOUR-SERVICE.onrender.com/connect/facebook/callback`.
- [ ] Set the webhook URL to `https://YOUR-SERVICE.onrender.com/webhooks/facebook`.
- [ ] Subscribe the app to required Page webhook fields and confirm Page-level subscription.
- [ ] Complete any required App Review, Advanced Access and business verification.
- [ ] Test with a Page owned by an app-role tester before connecting customer Pages.
- [ ] Verify Page connection, Messenger replies, comment replies and human handoff with real test accounts.
- [ ] Confirm only the intended workspace can see each Page, inbox, customer and order.

## AI and commerce
- [ ] Configure the platform AI provider and key in Super Admin AI Settings, or configure each customer's own key.
- [ ] Test Bangla and English responses, price/stock grounding, fallback and usage limits.
- [ ] Test order capture through explicit customer confirmation; verify orders remain pending until business review.
- [ ] Test human handoff and confirm automation stops for that sender.
- [ ] Review AI-generated commerce copy before publishing; publishing must remain owner-approved.

## Security and operations
- [ ] Test registration, login, logout, inactive accounts and admin-only routes.
- [ ] Review tenant isolation and access-control behavior.
- [ ] Test payment review and duplicate transaction rejection; verify wallet receipts manually.
- [ ] Run a backup and verify that it can be restored in staging.
- [ ] Publish privacy policy, data deletion instructions and support contact before inviting external customers.
- [ ] Confirm Meta and AI provider policies, retention and messaging windows are followed.

**Do not open public registration for real customers until the Meta integration and security checks above have passed.**
