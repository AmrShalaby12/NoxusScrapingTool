# Noxus Browser Helper

This local Chrome extension lets the LinkedIn Actors use the browser session the
operator already has, without sharing any password or cookie with Noxus.

It is what makes the LinkedIn tab open **beside the Noxus tab, in the same
window and the same Chrome profile**. Because it is the operator's own profile,
"Continue with Google" is a single click — there is no separate Chromium window
and no signed-out browser to type credentials into.

## Install once

1. Open `chrome://extensions`.
2. Enable **Developer mode**.
3. Choose **Load unpacked** and select this `apps/browser-extension` folder.
4. Keep the extension enabled while using the local Noxus dashboard at
   `http://localhost:3000`.

The dashboard pings the helper on load. When it does not answer, the Store,
search, and Actor pages say so and explain these steps instead of silently
falling back.

## Flow

From **Job & talent search** or an Actor page, fill in the search and select
**Search** (or **Open LinkedIn and run**). Noxus reserves the run and hands the
helper one search URL plus a single-use token that expires in 15 minutes.

1. The helper opens that URL in a new tab directly to the right of the Noxus
   tab, in the same window.
2. The operator signs in there if LinkedIn asks. The dashboard updates itself to
   `signed in` as soon as the tab leaves LinkedIn's sign-in screens.
3. Selecting **Collect visible results** reuses that same tab — it is not
   replaced by another one — scrolls until the requested number of cards has
   rendered, reads only what is on screen, and posts it back with the token.
4. The Noxus tab is refocused and the run finishes with its dataset attached.

## What it does and does not read

It reads the visible DOM of the one page it was asked to open: job cards, people
cards, or one profile. It does not read, send, or persist passwords, cookies,
private messages, hidden content, CAPTCHA answers, or checkpoints, and it does
not automate sign-in. It stops with `access_limited` when LinkedIn presents a
sign-in wall, checkpoint, or CAPTCHA.

## Files

| File | Role |
| --- | --- |
| `manifest.json` | MV3 manifest; host permissions are limited to the local dashboard, the local API, and `www.linkedin.com`. |
| `background.js` | Service worker: side-tab placement, tab reuse, sign-in detection, and the single-use POST back to Noxus. |
| `collectors.js` | The self-contained functions injected into the LinkedIn tab to read visible profile, job, and people results. |
| `noxus-bridge.js` | Content script relaying messages between the dashboard page and the service worker. |
