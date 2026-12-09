# Google Vertex AI and Gemini

**Status: Beta.** Built from Google's Cloud Billing export and BigQuery API documentation (checked 2026-12-09) and
tested against a fake that follows them, including a real RS256 signature check. Not yet tested against a real billing
account.

## What Cairn reads

Your **Cloud Billing standard usage cost export** in BigQuery (table `gcp_billing_export_v1_<billing account id>`).
Cairn runs one query per sync, through BigQuery `jobs.query`, with the dates and services passed as query parameters:

```sql
SELECT DATE(usage_start_time) AS day, service.description AS service, sku.description AS sku,
       project.id AS project, currency, SUM(cost) AS cost,
       SUM(IFNULL((SELECT SUM(c.amount) FROM UNNEST(credits) c), 0)) AS credits,
       SUM(usage.amount) AS usage_amount, ANY_VALUE(usage.unit) AS usage_unit
FROM `<your table>`
WHERE usage_start_time >= @start AND usage_start_time < @end
  AND service.description IN UNNEST(@services)
GROUP BY day, service, sku, project, currency
```

Each row becomes one line in Cairn: the SKU, net of credits (`cost + credits`, as Google computes it), with gross and
credits kept on the row. The total of the same filter is the reconciliation figure. Rows in a currency other than USD
are held out and flagged, never converted, even though the export carries a conversion rate.

The table name is checked against a strict pattern before it is used, so it cannot change the query.

## Setup

1. Turn on the **standard usage cost** export: Billing → Billing export → BigQuery export. It starts on the day it is
   turned on; earlier history is not exported.
2. Create a service account for Cairn. Give it **BigQuery Data Viewer** on the export dataset and **BigQuery Job User**
   on the project queries run in (by default, the table's project).
3. Create a **JSON key** for it.
4. In Cairn: Integrations → *Google Vertex AI*. Enter the table (`project.dataset.gcp_billing_export_v1_…`), check the
   service names, and choose the JSON key file. It is read in your browser and sent once.

## Sign-in

An RS256 JWT signed with the service account key (`iss`, `scope=…/auth/bigquery.readonly`,
`aud=https://oauth2.googleapis.com/token`, one-hour expiry), exchanged at Google's token endpoint. One token per sync.
Cairn shows the key's `private_key_id` ending, never any part of the private key.

## Limits, cost, freshness and sync

- BigQuery bills the queries to the project they run in. The query reads a few columns of a date range of the export.
- Export data usually arrives within a day and can be revised for a few days; each sync re-reads the recent days.
- Cairn waits for slow queries (`jobComplete: false`) and follows result pages. It syncs hourly.

## To confirm on the first live test

- [ ] The `service.description` values Vertex AI and Gemini API usage appear under in the export (the defaults are
      *Vertex AI* and *Gemini API*; they can be edited on the connect form).
- [ ] SKU names, to map token types per model in a later phase.
- [ ] A month's net total matches the Cloud Billing reports page for the same services (within 0.5%).
