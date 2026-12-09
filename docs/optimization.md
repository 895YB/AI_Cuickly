# Optimization guide

**Optimization** (`/app/optimization`) answers "Where can we spend less for the same result?" Recommendations come
from fixed rules over your data. Accepting or dismissing one records a decision only: Cairn never changes seats, keys
or models at a provider. All amounts are USD.

## Recommendations
| Rule | What it finds | Estimate |
|---|---|---|
| Unused seats | Seats with no activity for 30 days (or never used and assigned more than 30 days ago) | unused seats × seat price, from the subscription linked to the tool |
| Duplicate tools | The same person with seats in two tools of one category; or two apps of one category in use | the cheaper seat; for apps, no estimate (overlap unknown) |
| Idle API keys | Active keys with no usage for 30 days | none: a security item |
| Cheaper model candidates | A project's tokens priced on a cheaper model of the same provider | cost now − the same tokens at the other model's price |
| Budget risk | The forecast is above a budget | none: shows the overrun |

Open **How this is worked out** on any recommendation for the formula, every input with its value and source, and
the evidence. People are listed only for roles that can see members.

**Seat prices** come from a subscription linked to the seat tool (Cost → Subscriptions, "Seats come from").
Without one, unused seats are counted but not priced.

**Confidence:** high when every input is measured or entered; low when a price comes only from your measured cost
or the size of an overlap is unknown. The headline counts high and medium confidence only.

## Decisions
Owners, admins and finance can **Mark accepted**, **Mark realized**, **Dismiss** (with a reason) or **Reopen**.
Every decision is in the audit log. When you mark one realized, Cairn measures the saving from your data: the
linked subscriptions' cost for seats, the project's cost with the provider for models. You make the change yourself
at the provider; Cairn does not.

## Model comparison and price catalog
**Model comparison** shows, per model you use, the tokens and measured cost for the last 30 days, the cost per 1M
tokens by type, and the same tokens at the list price you entered. Latency and quality are not measured.

**Price catalog:** Cairn ships no prices. Enter the list price per 1M tokens (input, output, optional cache read
and write) with the https page you took it from and the date you checked it. Prices checked more than 90 days ago
are flagged. Give models a family to keep candidates within it.

## Settings
Days until a seat is unused (default 30) and a key is idle (30); for model candidates, the minimum monthly spend
($100) and minimum saving (30%). Changes are audited.
