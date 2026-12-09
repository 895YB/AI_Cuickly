# AWS Bedrock

**Status: Beta.** Built from the AWS STS and Cost Explorer API references (checked 2026-12-09) and tested against a
fake that follows them. Request signing (SigV4) is tested against AWS's own published example. Not yet tested against a
real AWS account.

## How Cairn connects

Cairn never stores a long-lived key of yours. You create an **IAM role** that Cairn's own AWS identity may assume, only
when it presents your organization's **external ID** (shown on the connect form, `cairn-<organization id>`). The external
ID prevents the confused-deputy problem: another Cairn customer cannot point Cairn at your account.

1. Cairn calls `sts:AssumeRole` with your role ARN and external ID, for a 15-minute session.
2. With that session it calls Cost Explorer (`ce.us-east-1.amazonaws.com`):
   - `GetDimensionValues` (dimension `SERVICE`, search "Bedrock") to find the exact service name AWS uses, rather than
     assuming one; Cost Explorer values are case-sensitive.
   - `GetCostAndUsage`, daily, `UnblendedCost` and `UsageQuantity`, filtered to that service and grouped by
     `USAGE_TYPE` and `LINKED_ACCOUNT`. The monthly total of the same filter is the reconciliation figure.

Cost is **unblended, before credits and discounts**. Days AWS marks as estimated are flagged on the row.

## Setup

1. Create a role (for example `CairnCostReader`) with this trust policy. The connect form shows it filled in, with
   Cairn's principal and your external ID:

   ```json
   { "Version": "2012-10-17",
     "Statement": [ { "Effect": "Allow",
                      "Principal": { "AWS": "<Cairn's AWS principal>" },
                      "Action": "sts:AssumeRole",
                      "Condition": { "StringEquals": { "sts:ExternalId": "cairn-<your organization id>" } } } ] }
   ```

2. Attach a policy that allows only `ce:GetCostAndUsage` and `ce:GetDimensionValues` (resource `*`).
3. Use the management (payer) account to see all linked accounts, or a member account to see only its own.
4. In Cairn: Integrations → *AWS Bedrock*, paste the role ARN.

## For whoever runs Cairn

Set `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY` (and `AWS_SESSION_TOKEN` if temporary), plus `AWS_PRINCIPAL_ARN` to
show customers. Use an identity that can do nothing but `sts:AssumeRole`. Without these settings the connector is shown
as unavailable and cannot be connected.

## Limits, cost, freshness and sync

- **AWS charges for each Cost Explorer API request** (see AWS's Cost Explorer pricing page). A sync makes one
  `GetDimensionValues` call, one `GetCostAndUsage` call per 90 days of window (plus pages) and one for the total.
  Syncs run hourly, so expect roughly three paid requests an hour per connected account.
- Cost Explorer data typically lags up to a day, and recent days are estimates until AWS finalises them.
- Cairn imports complete UTC days only. Amounts not in USD are held out and flagged, never converted.

## Errors

| Answer | Cairn shows |
|---|---|
| AssumeRole denied | "AWS did not let Cairn assume the role": check the trust policy (principal and external ID) and permissions |
| 401 on AssumeRole | Cairn's own credentials were rejected: an installation problem, not yours |
| Cost Explorer 400/403 | AWS's own message, with what the role needs |

## To confirm on the first live test

- [ ] The Cost Explorer `SERVICE` value for Bedrock (the lookup is designed to find it; check what it returns), and
      whether Bedrock usage of third-party models (Anthropic, Meta and others via AWS Marketplace) appears under it.
- [ ] Usage-type names, to map tokens per model in a later phase.
- [ ] Whether AWS needs Cost Explorer turned on in the account first.
- [ ] A month's total matches Cost Explorer for the same filter (within 0.5%).
