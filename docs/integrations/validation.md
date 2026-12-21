# Integration validation status

Two kinds of evidence, never mixed:

- **Automated (mocked):** the connector is tested against provider-shaped fakes in
  `backend/tests/`. This proves Cairn's own logic (paging, retries, normalization, money,
  error handling) against the documented API shape. It does **not** prove the real API still
  behaves that way.
- **Real account:** the connector was connected to an authorized real account and its numbers
  were compared with the provider's own console or invoice.

A connector is labelled *Available* in the product (`PROVIDER_STATUS` in
`backend/app/integrations/connectors/__init__.py`) only after the real-account check in the
last section passes, including a month of non-zero spend that reconciles within ±0.5% for
spend connectors. Everything else is *Beta: not yet validated on a real account*. A connection
to a real account that only reconciled $0 does not count.

Status as of 2026-12-21 (OpenAI and Anthropic moved from Available to Beta on that date,
because their real accounts had $0 spend):

| Connector | Label | Real-account evidence | What remains |
|---|---|---|---|
| OpenAI | Beta | Connected to a real organization (Phase 5): Admin key validated, sync ran, reconciliation recorded. That account had **$0** spend. | Reconcile a month with non-zero spend within ±0.5%. |
| Anthropic | Beta | Same as OpenAI (Phase 5); **$0** spend. | Reconcile a month with non-zero spend within ±0.5%. |
| GitHub Copilot | Beta | None (fakes only). | Pilot org: seats match GitHub billing; idle seats match last-activity dates. |
| Cursor | Beta | None yet; the owner has a team available. | Seat count matches the Cursor dashboard; a month's on-demand spend matches the invoice within 0.5%. |
| Azure OpenAI | Beta | None (no account available). | As below. |
| AWS Bedrock | Beta | None (no account available). | As below. |
| Google Vertex AI / Gemini | Beta | None (no account available). | As below. |
| Google Workspace | Beta | None (no account available). | Directory people and departments match the admin console. |

## Automated evidence per connector

All connectors share these behaviours, tested once: credentials encrypted per organization and
never returned (`test_integrations.py`), errors shown to users with secrets scrubbed
(`test_provider_detail_is_bounded_and_tolerant`, `*_without_echoing_it`), re-syncing a window
replaces it instead of adding to it (`test_sync_builds_facts_that_reconcile_and_resync_is_idempotent`),
raw rows de-duplicated by hash (`uq_raw_usage_records_hash`), one sync per integration at a time
(Redis lock), scheduled syncs every `SYNC_INTERVAL_MINUTES` with a 3-day overlap, pause / rotate
/ delete (`test_pause_rotate_and_delete`), non-USD rows held out and counted, never converted
(`test_non_usd_rows_are_held_out`), reconciliation against the provider's total recorded on
every sync.

| Connector | Auth checked | Paging | Rate limit / retry | Timeouts | Normalization and money | Tests |
|---|---|---|---|---|---|---|
| OpenAI | Admin key validated on connect; missing scope explained | cursor pages | 429/5xx with Retry-After, jitter, 5 tries | 30 s | Decimal from strings, tokens split, snapshot dates stripped | `test_connectors.py` |
| Anthropic | Admin key; workspaces discovered | SDK page iterator | SDK retries (4) | 30 s | Cents → dollars exactly | `test_connectors.py` |
| GitHub Copilot | `read:org` checked; missing access explained | `page`/`per_page` | Retry-After and rate-limit reset headers | 30 s / 60 s downloads | Report downloads never get the token; HTTPS-only links; "no report" is an error, not zero use | `test_adoption.py` |
| Cursor | Bad key rejected without echo | range limits and paging | Retry-After | 60 s (shared client) | Only on-demand and adjustments count as spend | `test_more_integrations.py` |
| Azure OpenAI | Settings checked before any request; missing access explained | `nextLink` followed only on Azure's host | Azure's own retry-after header | 60 s | Other currencies held out | `test_more_integrations.py` |
| AWS Bedrock | Role ARN checked; assumes role with the org's external ID; wrong ID explained | — | shared client | 60 s | SigV4 verified against AWS's published example | `test_more_integrations.py` |
| Google Vertex AI | Service-account JWT signed; key Google did not issue rejected | BigQuery job polling | shared client | 60 s query timeout | Strict table name; job IDs validated before use | `test_more_integrations.py` |
| Google Workspace | Acts for the named admin | every page read | shared client | 60 s | Never overrides teams set by hand | `test_more_integrations.py` |

**Disconnect and revocation:** deleting an integration deletes its encrypted credential and its
data (cascade) and is audited. Cairn cannot revoke a key at the provider; the Integrations page
and [incident-response.md](../operations/incident-response.md) tell customers to revoke it there.

## Real-account validation procedure

Run on a production or staging deployment, with an account the owner is authorized to use.
Credentials are entered by the account owner in the Integrations page, never in chat, tickets
or the repository.

1. Connect the integration with the least-privilege credential its doc page lists
   (`docs/integrations/<provider>.md`). Record the date and the account (by name, not secret).
2. Wait for the first sync to finish (or press **Sync now**). It must be `succeeded`.
3. **Totals:** pick a closed calendar month with non-zero spend. Compare Cairn's total for that
   month (Cost → Explorer, filter to the provider) with the provider's console or invoice. The
   difference must be within ±0.5%. Note taxes, credits and commitments the provider adds on
   the invoice that the usage API does not report: list them, don't adjust silently.
4. **Breakdown:** spot-check three models or projects against the provider's own breakdown.
5. **Seats (Copilot, Cursor):** seat count equals the provider's billing page; three idle seats'
   last-activity dates match.
6. **Errors:** pause and resume; rotate to a wrong key and confirm the error message is
   understandable and contains no secret; rotate back.
7. **Disconnect:** delete the integration and confirm its data is gone from every page.
8. Record the evidence (dates, totals, difference) in this file and in the connector's doc. Only
   then change `PROVIDER_STATUS[...]` to `"available"`, together with the frontend list in
   `frontend/src/pages/Home.tsx` and the count in `home.test.tsx`.
