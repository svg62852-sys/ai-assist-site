# AI-Assist — buyer-focused product audit

**Purpose:** an honest readiness review of the current repository, not a legal, penetration-test, or production certification.

## Executive assessment

AI-Assist is a functioning early multi-company widget and lead-capture product with a central operator admin panel. It is not yet a self-service SaaS business that can safely onboard, bill, and support customers without manual operator work.

The current strongest use case is a managed pilot: configure a company, attach a checked prompt and domain, install the JavaScript widget, monitor successful AI usage, and receive leads in the central CRM.

## What exists in the code today

| Area | Current implementation | Buyer-facing status |
|---|---|---|
| Website widget | JavaScript embed; client ID; per-client greeting, title, subtitle, color and privacy link | Implemented |
| Multi-company configuration | Separate prompt, allowed origins, theme, monthly limit and account status per client | Implemented |
| Lead capture | Name/contact form, Postgres persistence, source origin | Implemented |
| Lead CRM | Search, status, manager note, deletion, CSV export | Implemented |
| Usage controls | Monthly successful AI-response count, quota reservation, duplicate AI request ID rejection, PostgreSQL-backed shared rate limits | Implemented; production load verification still required |
| Setup workflow | Persistent 8-step per-company onboarding checklist; activation requires HTTPS policy, HTTPS origin, positive monthly limit and all checklist items | Implemented as an operational guard, not legal verification |
| Client account status | Trial/active allowed; paused/closed blocked from public widget endpoints | Implemented in this change; production test still required |
| Lead retry handling | Client-scoped idempotency key and unique database index | Implemented in this change; production retry test still required |
| AI provider | OpenRouter adapter with timeout and retry; default model remains `openrouter/free` | Development configuration; not a commercial model selection |
| Notifications | Durable Telegram outbox; items start as blocked when the bot token or recipient is missing and can be requeued after configuration | Code implemented; delivery still requires authorized credentials and a real test |
| Public website | Premium responsive layout, sample chat demo, calculator, pricing, FAQ, demo request form | Implemented; visual QA still required |
| Admin workspace | Company editor, overview, leads, CRM fields and setup checklist | Implemented |
| Admin audit history | Persistent event log for company changes, lead updates/deletions, CSV exports, login and logout | Implemented; central operator only |
| Operator system status | Authenticated view of database connection/schema, provider configuration flags, Telegram configuration, rate-limit table and retention settings | Implemented; external provider delivery is not probed |
| Privacy template | Public template describes data paths and vendors | Draft only; contains operator placeholders |
| External embedding | A user-reported test passed on an Emergent preview domain | One preview integration tested; not platform-wide certification |

## Critical gaps before a paid pilot

Recent hardening also makes the notification API truthful about blocked delivery, prevents activation before the operational checklist is complete, and avoids printing raw exception details that may contain credentials or personal data. These changes do not resolve external provider credentials, legal operator identity, production availability, or the need for a live integration test.

### 1. Legal operator, privacy and data transfer
- The platform privacy page still contains placeholders for the operator's full legal name, address/country and privacy contact.
- Render and Neon are both located in Northern Virginia, USA. OpenRouter then forwards prompts to the selected model provider, whose location and retention conditions can vary.
- The operator must determine the applicable Belarusian legal basis and safeguards for each transfer, identify controller/processor roles per customer, and sign the required processing terms.
- The customer must provide its own appropriate notice/policy and identify the legal basis for collecting website visitor data.
- The current default 12-month retention setting is a technical default, not a blanket legal retention period for every data category.
- Do not process real customer/visitor data until an adult legal operator has approved the data map, notices, contracts and provider terms.

### 2. AI model and operating cost
- The default model is `openrouter/free` when `LLM_MODEL` is not configured.
- Free routing does not provide a production availability or response-time commitment.
- Select and test a paid model/provider under an adult-managed account, set cost ceilings, monitor provider errors, and define what the widget says when the provider is unavailable.
- Add per-tenant AI cost reporting before setting scalable subscription prices.

### 3. Accounts and tenant boundaries
- The current admin panel is a central operator workspace, not a customer self-service portal.
- There are no separate per-company customer logins, user roles, invitations, password reset, MFA, or tenant-specific permissions.
- The central admin is therefore a manual operator tool; do not give its credentials to customers.
- A production SaaS release needs a tenant account model and automated provisioning with strict server-side tenant scoping.

### 4. Payments and subscription lifecycle
- Company fee fields in the CRM are manual internal records only.
- No payment gateway, recurring billing, card handling, invoice issuance, tax calculation, dunning, cancellation, proration or automatic account suspension for non-payment is implemented.
- The public pricing describes example one-off setup and support pricing; the SaaS subscription price and AI usage billing must be agreed separately until billing is built.
- Never describe the internal monthly-fee field as automatic billing.

### 5. Operations and security
- Public chat/demo/lead limits and admin-login throttling now use atomic PostgreSQL counters shared across application workers and survive process restarts. They depend on database availability and are application-level abuse controls, not WAF or DDoS protection.
- Production still needs WAF/CDN controls, monitoring/alerting, backup/restore drills, secret rotation, least-privilege access, MFA and incident response.
- Admin login currently fingerprints the socket peer address. Verify how Render presents client addresses in production before relying on per-IP throttling; do not blindly trust an unverified forwarded-IP header.
- Add automated deployment rollback and database migration verification.
- The central admin now has a PostgreSQL audit log for company create/update, lead status update/deletion, CSV export, login and logout. The UI displays the latest 100 events. Metadata is allow-listed and excludes contacts, manager notes, prompts and passwords. This is operational traceability, not a tamper-evident audit service; define log retention and protect database access.
- The admin now includes an operator-only system status view that checks Neon connectivity and required tables, shows whether AI/Telegram credentials are configured without exposing values, and displays retention settings. It does not send a paid AI test prompt or a Telegram test message and must not be treated as external provider uptime monitoring.
- The central audit table has a configurable technical retention default of 180 days (`ADMIN_AUDIT_RETENTION_DAYS`, 30–730); the responsible operator must confirm the final period against applicable law and customer agreements. Server and AI-provider logs have separate retention controls that still need review.

### 6. Customer workflow and integrations
- Customer onboarding is currently performed manually in the operator admin panel.
- CSV export is available; automatic Google Sheets, HubSpot, Bitrix24, amoCRM, webhooks, booking/calendar or helpdesk integrations are not implemented.
- Telegram notification code exists but cannot be used until an authorized bot token and destination chat are configured.
- No availability/SLA promise should be made before load, provider and failover tests are defined.

### 7. Product quality
- The landing page and widget have been refreshed with responsive layouts, 3D CSS depth, gradients, transitions, mobile navigation and reduced-motion fallbacks.
- CSS 3D and responsive scaling do not constitute a rendered 4K video/image asset. Final quality still requires browser screenshots and manual QA at desktop 4K, 1440p, tablet and mobile sizes.
- Check contrast, focus order, keyboard-only flow, screen reader labels, loading/error/empty states, Safari/iOS and mobile viewport behavior.
- The interactive niche demo uses sample company names/prices and is labelled as illustrative; do not present these as real customers or verified tariffs.

## Recommended release gates

### Gate A — controlled internal demo
- CI passes (Python compile, unit tests, inline JavaScript and widget syntax).
- Run production smoke tests after deployment.
- Check account pause/resume, idempotent lead retries, duplicate Telegram suppression, quota boundaries and origin allowlists against a test tenant.
- Conduct visual/accessibility QA at common viewport sizes.
- Continue using only synthetic test data.

### Gate B — first paid pilot
- Adult legal operator and business/tax status confirmed.
- Belarus data-processing and cross-border transfer review completed.
- Public privacy notices and customer processing agreement signed/approved.
- Paid AI model and AI budget selected; provider terms documented.
- Real customer website and installation permission confirmed.
- Customer's price list/FAQ verified and prompt tested against a question set.
- Data deletion, retention, support contacts, incident handling and service scope agreed in writing.
- Manual billing and service suspension process documented.

### Gate C — self-service SaaS
- Tenant accounts, secure invitations, roles, MFA and account recovery.
- Self-serve company provisioning, domain verification, prompt setup and widget preview.
- Subscription billing, invoices/receipts, tax and payment reconciliation.
- Usage and cost ledger, per-tenant caps, payment failure handling and automatic lifecycle states.
- Distributed rate limiting, monitoring, SLO/SLA, backups, tested restoration, tenant-scoped multi-user audit logs and incident process.
- CRM/webhook integrations and multilingual support.
- Security review and load/performance test before broad release.

## Current product positioning

Until Gate C is complete, position AI-Assist as a **managed AI widget and lead-capture pilot**, not as a fully self-service SaaS platform. State exactly what is manual, what is included, who pays AI-provider costs, what data is sent to vendors, and what support is agreed.
