# Azure OpenAI

**Status: Beta.** Built from Microsoft Learn's Cost Management and Entra ID documentation (checked 2026-12-09) and
tested against a fake that follows it. Not yet tested against a real subscription.

## What Cairn reads

Daily **pre-tax cost** from Azure Cost Management for one scope (a subscription, or a resource group in it), filtered to
one resource type and grouped by resource group:

```
POST https://management.azure.com/{scope}/providers/Microsoft.CostManagement/query?api-version=2025-03-01
{ "type": "Usage", "timeframe": "Custom", "timePeriod": {...},
  "dataset": { "granularity": "Daily",
               "aggregation": { "totalCost": { "name": "PreTaxCost", "function": "Sum" } },
               "grouping": [ { "type": "Dimension", "name": "ResourceGroup" } ],
               "filter": { "dimensions": { "name": "ResourceType", "operator": "In", "values": [ <resource type> ] } } } }
```

The same query without grouping gives the total Cairn reconciles against. It reads no prompts and changes nothing.

Azure OpenAI is billed through **Azure Cognitive Services** accounts. The default resource type is
`microsoft.cognitiveservices/accounts`, which also includes other Azure AI services on those accounts. If you run
other Cognitive Services, expect their cost too, or narrow the scope to the resource groups that hold Azure OpenAI.

## Setup

1. In Microsoft Entra ID, register an application for Cairn and add a **client secret**.
2. Give the app the **Cost Management Reader** role on the subscription (or resource group) Cairn should read.
3. In Cairn: Integrations → *Azure OpenAI*. Enter the directory (tenant) ID, the application (client) ID, the scope
   (`subscriptions/<id>` or `subscriptions/<id>/resourceGroups/<name>`) and the secret **value** (not its ID).

Only the client secret is encrypted as the credential. The tenant ID, client ID, scope and resource type are settings
and are shown on the integration.

## Sign-in

Client credentials: `POST https://login.microsoftonline.com/{tenant}/oauth2/v2.0/token` with `client_id`,
`client_secret`, `grant_type=client_credentials` and `scope=https://management.azure.com/.default`. One token per sync.

## Limits, freshness and sync

- Cairn asks for at most 31 days per query, follows `nextLink` paging, and syncs hourly.
- On a 429 Cairn waits as long as `x-ms-ratelimit-microsoft.consumption-retry-after` (or `Retry-After`) says.
- Azure cost data usually lags by several hours to a day; Cairn imports complete UTC days only.
- Rows in a currency other than USD are held out and flagged, never converted.

## Errors

| Answer | Cairn shows |
|---|---|
| Token endpoint 400/401 | Entra ID rejected the app credentials, with Microsoft's own message (for example `AADSTS7000215`) |
| 403 | The app cannot read cost for that scope; give it Cost Management Reader |
| 404 | The scope was not found |

## To confirm on the first live test

- [ ] The resource type Azure OpenAI cost appears under (Cost analysis → group by Resource type), and whether a meter
      filter (`MeterCategory`, `MeterSubCategory`) is the better narrowing.
- [ ] The exact `UsageDate` format and the maximum range Cost Management accepts per query.
- [ ] Whether Cost Management Reader is the least role that works.
- [ ] A month's total matches Cost analysis for the same scope and filter (within 0.5%).
