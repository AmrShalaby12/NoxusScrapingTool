# LinkedIn People Search

Finds people — developers, engineers, or any role — on LinkedIn and returns only
what is visibly rendered on the search results page.

## How it runs

Preferred: with the **Noxus Browser Helper** installed, the search opens in a tab
beside the Noxus tab, in the Chrome profile you are already signed in to, so
signing in with Google is one click. Noxus receives only the visible results.

Fallback: without the helper, the Actor opens a separate persistent Chromium
profile and waits for you to sign in there.

The Actor never accepts credentials or cookies and never attempts to bypass a
CAPTCHA, checkpoint, auth wall, or rate limit. It returns `access_limited`
instead.

## Input

| Field | Meaning |
| --- | --- |
| `keywords` | Role or keywords, e.g. `Flutter Developer`. Required. |
| `city`, `country` | Added to the query, e.g. `Cairo, Egypt`. |
| `skills` | Extra terms, one per line, folded into the query. |
| `current_company` | Company name, folded into the query. |
| `network_depth` | `F` (1st), `S` (2nd), `O` (3rd+). |
| `limit` | Maximum visible results, 1-100. |

## Output

One record per visible people card: `profile_url`, `full_name`, `headline`,
`location`, `connection_degree`, `visible_text`, `source_url`, `captured_at`,
and `collection_status`.

Results are limited to what the signed-in account can visibly access.
