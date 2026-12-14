# AI-Assist design system

## Direction

A human, editorial product identity rather than a generic futuristic AI aesthetic. The product should look like a thoughtful business tool: calm, legible, distinctive, and useful.

## Reference principles

- Stripe: communicate a complex product with a clear promise, concise section hierarchy, and real interface demonstrations.
- Linear: keep product UI disciplined, compact, and predictable; let task content lead.
- Apple: use one main message at a time, strong typography, and product-led visual storytelling.
- Readymag 2026 award selection: personality, deliberate interaction, typography, and a mobile experience are valuable when they support the subject rather than distract from it.
- WCAG 2.2 AA: maintain at least 4.5:1 contrast for normal text, visible keyboard focus, and interactions that do not depend on hover alone.

References: https://stripe.com/ · https://linear.app/ · https://www.apple.com/ · https://readymag.com/readymag/websites-of-the-year/ · https://www.w3.org/TR/WCAG22/

## Brand tokens

- Paper: #F4F1E8
- Surface: #FFFDF8
- Ink: #20251F
- Secondary text: #505C52
- Forest: #315B43
- Terracotta: #C95639
- Soft surface: #EBE8DE
- Border: #DCDED4

Typography uses system sans-serif for controls and body text, with restrained Georgia serif display headings on the public site and policy page. No externally loaded fonts.

## Surface rules

### Public landing page
- Warm paper background, near-black text, terracotta action color, forest-green product UI.
- Strong editorial headline and a product-led interactive demo.
- Clear hierarchy: problem, process, features, illustrative calculator, pricing, FAQ, contact.
- Deliberate editorial motion: reading-progress rail, one-time section reveals, active-section navigation, and message transitions. No ambient orbs, glowing grid, 3D tilt, glass effects, or decorative AI motifs.
- Motion is non-essential, respects `prefers-reduced-motion`, and never hides content when motion APIs are unavailable.
- The hero demo prevents parallel requests, disables controls while a reply is pending, and has a bounded request timeout.
- Mobile navigation remains explicit and keyboard-operable.

### Embedded widget
- Light, neutral message canvas with a clear brand-colored header.
- Distinct, readable customer and assistant bubbles.
- Large, obvious form controls and privacy links.
- 44px minimum touch targets, safe-area spacing on mobile, animated open/close states, a typing status, and a 30-second request timeout.
- Existing tenant theme color remains supported.

### Admin workspace
- Forest sidebar, warm neutral canvas, white work surfaces.
- Tables and forms prioritize density and scanning, not decoration.
- Action buttons and status states use consistent semantic colors.
- The navigation announces its current view, the active view has a short entrance transition, and tables remain horizontally scrollable on narrow screens.
- Existing navigation, forms, IDs, and JavaScript behavior are preserved.

### Privacy page
- Narrow reading column, clear heading structure, comfortable line height, high contrast, and restrained callouts.
- Legal content and operator placeholders remain unchanged; visual polish must not imply legal approval.

## Quality gates

- Verify 1440px desktop, 1024px tablet, 390px and 360px mobile widths.
- Check keyboard-only navigation, visible focus, reduced motion, text contrast, labels, and overflow.
- Verify all existing IDs, links, calculator, demo, forms, admin navigation, widget APIs, and client theme configuration still work.
- Capture visual screenshots after Render deploy; do not merge until mobile and desktop review pass.