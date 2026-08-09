# LinkedIn Jobs Search

Finds open roles on LinkedIn and returns only what is visibly rendered on the
search results page.

## How it runs

Preferred: with the **Noxus Browser Helper** installed, the search opens in a tab
beside the Noxus tab, in the Chrome profile you are already signed in to, so
signing in with Google is one click. Noxus receives only the visible results.

Fallback: without the helper, the Actor opens a separate persistent Chromium
profile and waits for you to sign in there. That profile carries none of your
existing sessions.

Either way the Actor never accepts credentials or cookies and never attempts to
bypass a CAPTCHA, checkpoint, auth wall, or rate limit. It returns
`access_limited` instead.

## Input

| Field | Meaning |
| --- | --- |
| `keywords` | Job title or keywords, e.g. `Backend Developer`. Required. |
| `city`, `country` | Joined into LinkedIn's location box, e.g. `Cairo, Egypt`. |
| `date_posted` | `any`, `past_24_hours`, `past_week`, `past_month`. |
| `experience_levels` | `internship`, `entry_level`, `associate`, `mid_senior`, `director`, `executive`. |
| `employment_types` | `full_time`, `part_time`, `contract`, `temporary`, `internship`, `volunteer`, `other`. |
| `workplace_types` | `on_site`, `remote`, `hybrid`. |
| `easy_apply_only` | Restrict to Easy Apply postings. |
| `sort_by` | `relevance` or `most_recent`. |
| `geo_id` | Exact LinkedIn location id, when you already know it. |
| `limit` | Maximum visible results, 1-100. |

These map onto LinkedIn's own search facets (`f_TPR`, `f_E`, `f_JT`, `f_WT`,
`f_AL`, `sortBy`) — the Actor opens the same URL a person would reach by using
those filters themselves.

## Output

One record per visible job card: `job_id`, `job_url`, `title`, `company`,
`location`, `posted`, `easy_apply`, `promoted`, `visible_text`, `source_url`,
`captured_at`, and `collection_status`.

Results are limited to what the signed-in account can visibly access.
