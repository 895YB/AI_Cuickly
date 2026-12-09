# Cursor (Grok Build)

**Status: Beta.** Built from Cursor's Admin API documentation (checked 2026-12-09) and tested against a fake that
follows it. It becomes *Available* after a live test against a real team (see the end of this page).

Cursor was renamed **Grok Build** on 2026-11-30. The Admin API host (`api.cursor.com`) and its endpoints did not change.
Its documentation now lives at docs.grok.com → Build → Agents window → Account → Teams → Admin API.

## What Cairn reads

| Call | Used for |
|---|---|
| `GET /teams/members` | Seats: member email, name, role; removed members are skipped. Also checks the key. |
| `POST /teams/daily-usage-data` | Per-person daily activity: active or not, Tab, Chat, Agent/Composer, Cmd+K, Bugbot counts, lines added and accepted, most-used model. |
| `GET /v2/teams/billing-items` | Charges, summed per day, product, usage type, charge category and model. |

It never reads code, prompts or completions, and never changes the team.

People are matched by **email**. Daily usage reports a numeric user ID and the other endpoints a `user_…` ID, and
Cursor does not document how the two relate.

## What counts as spend

| Billing item | In Cairn |
|---|---|
| `chargeCategory: usage`, `usageType: on_demand` | Spend |
| `chargeCategory: adjustment` | Spend (can be negative) |
| `usageType: included` | Zero. The seat price covers it; enter the seat price as a subscription on the Cost page. The amount Cursor attaches is kept on the row as `not_charged_usd`. |
| `credits`, `free` | Zero |

Amounts are USD decimal strings (`pricing.contracted`). A billing item in any other currency is held out and flagged,
never converted. Cursor offers no total for an arbitrary window, so there is no reconciliation figure for Cursor.

## Setup

1. A **team admin** opens the Cursor (Grok Build) dashboard → Settings → Advanced → **Admin API keys** and creates a key
   for Cairn. Billing items need a key with a `read:*` or `admin:*` scope.
2. In Cairn: Integrations → Connect a provider → *Cursor*. Paste the key; Cairn checks it before saving.

## Limits, freshness and sync

- Authentication: HTTP Basic, the key as the username and an empty password.
- Daily usage: at most 30 days per request, 20 requests a minute. Cursor asks integrations to poll at most once an hour,
  which is Cairn's sync interval. Avoid pressing *Sync now* repeatedly.
- Billing items: at most 31 days per request (end exclusive), up to 500 per page, 60 requests a minute.
- On a 429, Cairn waits as long as `Retry-After` says (Cursor sends 60 seconds), up to five attempts.
- Only complete UTC days are imported; today appears tomorrow.
- "Last active" on a seat looks back 90 days. Someone idle for longer shows *No recorded activity*.

## Errors

| Cursor answer | Cairn shows |
|---|---|
| 401 | The key was rejected (wrong, revoked or missing scope) |
| 403 | The key cannot read that data; use an admin key with a read or admin scope |
| 400 | Cursor's own message (for example a range that is too long) |
| 429, 5xx | Retried; then "Cursor is rate limiting requests" or "returned an error" |

## Security

The key is encrypted at rest (AES-GCM, per-organization data key) and only the last four characters are kept for
display. It is sent only to `api.cursor.com`, and every error message is scrubbed of it.

## To confirm on the first live test

- [ ] `daily-usage-data` paging: whether `pageSize` counts people or rows, and the largest page size allowed.
- [ ] `isActive` matches what the Cursor dashboard calls an active user.
- [ ] On-demand totals for a month match the Cursor invoice (USD, within 0.5%).
- [ ] The billing-item `usage` meter names (Cairn maps names containing input/output/cache/prompt/completion to tokens).
- [ ] Seat count matches the dashboard's member list.
