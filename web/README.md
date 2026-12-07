# Website, checkout and license server

Status: **landing page built** (`site/index.html`); checkout and license server not started. Spec: `../spec/licensing.md` (LIC-3…12) and `../spec/sync.md` (later).

Planned contents:
- Landing page with downloads for macOS Direct, Windows and Linux, and the App Store link.
- Checkout through Lemon Squeezy (merchant of record: tax, receipts, license keys).
- A small license service: trial registry (hashed device id → first launch), activation by
  device id after checkout (so the app unlocks itself), validation, subscription webhooks.
- Sparkle appcast for macOS Direct updates.

It must never receive or store slot contents.

## Landing page (`site/`)

`site/index.html` is the supercopypaste.ca landing page: one self-contained file, no build step.
Before publishing, fill in `WAITLIST_ENDPOINT` (Formspree) and `CHECKOUT_URL` near the bottom
(search for "Fill these in"). To host it on AWS Amplify: zip `index.html` and drag the zip into
Amplify ("Deploy without Git"), then add supercopypaste.ca under Custom domains.
