# Legal documents: status and what the owner must do

**Status: not published. Nothing here is legal advice, and nothing here has been reviewed by a
lawyer.** The public pages `/privacy`, `/terms` and `/dpa` say the documents are being written,
which is true, and must keep saying so until the owner publishes reviewed versions.

| Document | File | State |
|---|---|---|
| Data handling facts | [data-handling.md](data-handling.md) | Written from the code; the input a lawyer needs. Keep it in step with the code. |
| Privacy policy | [privacy-policy-draft.md](privacy-policy-draft.md) | Draft structure with the factual parts filled in. Needs owner details and legal review. |
| Terms of service | [terms-outline.md](terms-outline.md) | Outline of required sections only. Must be written with a lawyer. |
| Data processing agreement | [dpa-outline.md](dpa-outline.md) | Outline plus the factual annexes (measures, sub-processors). Must be written with a lawyer. |

Placeholders look like **[OWNER: …]** (a fact only the owner knows: legal entity, address,
jurisdiction, prices) or **[LEGAL: …]** (a decision for counsel: liability caps, governing law,
transfer mechanisms). Do not fill either kind with a guess.

## Before launch

1. Owner: supply every **[OWNER]** item: legal entity name, registered address, contact
   for privacy requests, the hosting provider and region, the SMTP provider, and WorkOS.
2. Lawyer: review the privacy policy, write the terms and the DPA, decide every **[LEGAL]**
   item, and confirm what the target markets require (for example GDPR/UK GDPR, CCPA/CPRA).
3. Publish: replace the placeholder text in `frontend/src/pages/Legal.tsx` with the approved
   documents (or link to where they are hosted), with an effective date.
4. Keep [data-handling.md](data-handling.md) and the published documents in step whenever the
   code changes what is collected, where it goes or how long it stays.
