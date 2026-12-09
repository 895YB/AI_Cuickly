# ADR 0011: More integrations (Phase 11)

Status: accepted, 2026-12-09 (Cursor live test pending)

## Context

Phase 11 adds Cursor, Azure OpenAI, AWS Bedrock, Google Vertex AI / Gemini billing and the Google Workspace directory.
The roadmap gate is that each connector is tested live before it is labelled *Available*. Only a Cursor team is
available for a live test; the others have no test account.

## Decisions

1. **Two statuses, shown everywhere.** `PROVIDER_STATUS` in the connector registry is the single source: *available*
   (tested against a real account: OpenAI and Anthropic, Phase 5) or *beta* (built from the provider's current
   documentation and tested against fakes that follow it). The Integrations page, each integration panel and the public
   homepage show it. A beta connector says "Beta: not yet tested on a real account" before anyone connects it. Moving a
   connector to *available* is a one-line change made only after its live test, and the homepage test asserts that only
   the live-tested connectors are claimed as available. GitHub Copilot stays beta until its pilot-org check (Phase 6).
2. **Fakes follow the documentation, including its limits.** Each fake rejects what the real API rejects (bad auth,
   ranges over the documented maximum) and pages as documented, so a connector that breaks a documented rule fails in
   tests. Facts the documentation does not state are listed in each provider's page as *to confirm on the first live
   test*, never guessed silently: the Bedrock service name is looked up at run time, the Azure resource type and the
   Vertex service names are editable settings with documented defaults.
3. **Secrets vs settings.** Each integration has one encrypted secret (API key, client secret, role ARN or service
   account JSON key) and a `config` JSON column of non-secret settings (Azure tenant/client IDs and scope, BigQuery
   table, Workspace admin email). The API validates settings per provider, rejects unknown ones, and shows them on the
   integration. Credential hints never reveal a secret: Google keys show the end of `private_key_id`.
4. **AWS through role assumption with an external ID.** Customers never give Cairn a long-lived key. Cairn's own AWS
   identity (installation settings) assumes the customer's read-only role with the external ID `cairn-<org id>`.
   Requests are signed with a small SigV4 implementation over httpx (tested against AWS's published example) instead
   of boto3, so the same HTTP client, retry handling and test transports apply. Without an installation identity the
   connector is shown as unavailable.
5. **No currency conversion, again.** Azure, AWS and Google can report other currencies; those rows are held out and
   flagged, as for every connector.
6. **Cursor: seats, activity and on-demand money.** Cursor is both a seat provider (Adoption, Optimization) and a spend
   source. Only on-demand charges and adjustments count as spend; included usage is covered by the seat price the
   customer enters as a subscription, so counting it too would double-count. The sync now runs activity *and* facts
   for a provider that has both, and the facts rebuild reads only cost and usage rows.
7. **Workspace fills the directory without overriding people.** Departments and "*Department* (Google Workspace)"
   teams are created as needed; a team someone chose by hand is never changed; nobody is deleted.
8. **One HTTP helper.** `connectors/http.py` holds the retry (transport errors, 429 and 5xx, honouring `Retry-After`
   and Azure's own retry header), error mapping and secret scrubbing for the new connectors. OAuth token errors show
   `error_description` (RFC 6749), which carries the useful text (for example Microsoft's `AADSTS…` codes).

## Gate (proposed)

Phase 11 is complete when: all five connectors are on `main` with their docs and tests; the Cursor connector has been
connected to a real team through the Integrations page and its seat count matches the Cursor dashboard and its on-demand
spend for a full month matches the invoice within 0.5%, after which it is marked *Available*; the other four stay
*Beta* with their "to confirm" lists open until a real account is available.
