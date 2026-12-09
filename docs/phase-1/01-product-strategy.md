# 01 — Product Strategy

> Phase 1 deliverable. Status: **draft, awaiting founder approval.**
> Product name used here: **"Cairn"**. It is a working codename only. See §9 for naming.

---

## 1. Challenging the idea first

The brief says: *"One platform to discover, understand, measure, govern and optimize every AI investment."* I believe the problem is real. As written, though, the plan would fail. Here is why.

| Assumption in the brief | Challenge | What I recommend instead |
|---|---|---|
| Six equally deep workspaces at launch | Guickly already markets exactly these six dashboards. Building six shallow ones makes us a copy with less funding. Depth is what wins, not breadth. | Keep the six workspaces as the **information architecture**. Ship real depth in **Cost** and **Visibility** first. Ship thin, honest versions of the rest. |
| "Every tool, every agent, every user" | Full coverage needs browser extensions, network inspection, SDKs or proxies. Each one is a security review, a procurement fight and a deployment project. Guickly claims "no SDK, no instrumentation" but does not explain the mechanism. | Start with data that is **available from read-only admin and billing APIs** (OpenAI, Anthropic, GitHub Copilot, Cursor), plus CSV and invoice upload. That gives value within an hour of connecting, with no install. |
| ROI that is "automated from day one" | Nobody can measure business outcomes automatically from usage metadata. A claim like that loses trust with a CFO the first time it is wrong. | Show two labelled kinds of ROI: **Measured** (adoption, cost per active user, cost per unit of work) and **Estimated** (time saved, using assumptions the customer enters and can see). Real outcome attribution is future research. |
| Agent observability as a core pillar | Langfuse, LangSmith, Datadog, Arize, Helicone and others already do per-trace observability well. We would be the tenth entrant. | **Do not build a tracer.** Later, ingest OpenTelemetry GenAI spans from tools customers already use, and add the *financial* layer on top: cost per agent task and per workflow. |
| Shadow AI discovery in the MVP | This needs network, browser, email or OAuth-grant data. Security buyers already have Nudge, Harmonic and similar tools. | Post-MVP. Start with lightweight signals: SSO/OAuth app grants (Google Workspace / Okta) and expense or card data (CSV). |
| An Optimization Copilot that "recommends cheaper models" | You cannot say a cheaper model is "just as good" without quality evidence. A wrong recommendation can break a product. | Recommendations come from **deterministic rules** with their assumptions shown. A model switch is always labelled a *candidate to evaluate*, never a guaranteed saving. An LLM only explains recommendations and answers questions over the structured data. |
| Interest = demand | Every engineering leader will say "yes, that's interesting". | Validate with **paid pilots or signed letters of intent**, with pre-agreed kill criteria (see `02-validation-plan.md`). |

**Conclusion.** The defensible wedge is not "AI observability" and not "AI governance". It is the
**finance-grade AI ledger**: one normalized, attributed and explainable record of what every AI dollar was
spent on, across API tokens *and* seats *and* people. Everything else (adoption, ROI, control, optimization)
is a view on that ledger. A ledger that is correct, explained and attributed is hard to copy. Dashboards are easy to copy.

---

## 2. Who has the problem? Buyer vs. user vs. champion

| Role | Pain | Role in the deal |
|---|---|---|
| **CTO / VP Engineering** | "Our LLM bill went from $18k to $61k in a quarter and I can't say which feature or team did it." Copilot and Cursor seats are spread across teams with no view of who uses them. | **Economic buyer** in software companies under ~1,000 people. Usually also the champion. |
| **CFO / Finance / FinOps** | AI spend arrives as 6–15 invoices and card charges. No forecast, no allocation to cost centers or customers, so gross margin is unclear. | **Co-buyer / approver.** The main buyer in larger companies. Daily user of Cost and Showback. |
| **Platform / ML engineering lead** | Owns the API keys. Gets asked to "find out why spend spiked" by hand, using several provider consoles. | **Daily user.** Sets up integrations and attribution rules. |
| **Head of IT / Procurement** | Duplicate ChatGPT, Claude and Gemini subscriptions. Unused seats. Renewal surprises. | User of license management. Buyer in later segments. |
| **CISO / Compliance** | Unknown AI tools, unclear data exposure. | Influencer in the MVP. Becomes a buyer when Control matures (post-MVP). |

---

## 3. What do companies use today instead?

1. **Provider consoles** (OpenAI usage dashboard, Anthropic Console, GitHub Copilot metrics, Cursor admin). They are free and accurate, but each covers one provider and has no attribution to their org chart.
2. **Spreadsheets** built from monthly invoices. This is the real incumbent. It is slow, a month late and not attributed.
3. **LLM gateways and observability** (LiteLLM, Portkey, Helicone, Langfuse). These are good per-request records, but only for traffic routed through them. They are built for developers and do not cover seats.
4. **Cloud FinOps platforms** (Vantage, CloudZero, Finout and others). They are finance-grade, but AI is one line item. They do not join token spend to people, seats and adoption.
5. **SaaS management** (Zylo, Productiv, Torii, Zluri, Nudge Security). They cover seats and shadow apps, but have no token-level or model-level economics.
6. **Engineering intelligence** (DX, Jellyfish, LinearB, Faros). They measure the impact of coding assistants on delivery, but not API spend.

> **Verification note.** These competitor descriptions come from public information as of mid-2026, plus a
> review of guickly.com on 2026-12-09. Vendors add AI-cost features quickly. Re-check every row before using it in
> sales material.

---

## 4. Competitor analysis

| Competitor / category | Strength | Weakness we exploit | Threat level |
|---|---|---|---|
| **Guickly** (direct) | Same six-dashboard story, aimed at CXOs. "Live in an hour". | The public site (reviewed 2026-12-09) shows no named integrations, no pricing, no certifications and no explanation of how ROI is computed. "Smart Model Routing" is roadmap. We win on **transparency**: named, tested integrations, visible assumptions and evidence labels. | High. Same story, so we must differ in substance. |
| **Cloud FinOps** (Vantage, CloudZero, Finout) | Finance buyers trust them. Allocation engines. Existing budgets. | They treat AI as a cost line. They have no people or seat view and no model economics such as cost per 1M tokens or price/volume/mix explanation. | High in the enterprise. Medium for the beachhead. |
| **LLM observability / gateways** (Langfuse, Helicone, Portkey, LiteLLM, LangSmith, Datadog) | Request-level truth, latency, errors, traces. | They need a proxy or SDK. They are built for developers, not finance. They cover no seats or subscriptions. | Medium. They could add finance views. **We integrate with them, not against them.** |
| **SaaS management** (Zylo, Torii, Productiv, Nudge) | Seat and license discovery, procurement workflows. | No token economics, no model view, no API attribution. | Medium. |
| **Engineering intelligence** (DX, Jellyfish, LinearB) | Credible coding-assistant ROI. | No spend ledger across providers. | Low–medium. Possible partner. |
| **AI security** (Harmonic, Prompt Security, Witness AI, Lasso) | DLP, prompt inspection. | Not about cost or ROI. | Low. Different buyer. |
| **Provider-native tools** | Free and accurate. | One provider each. No attribution to the org chart. | Medium, and it rises as providers improve their consoles. |
| **Spreadsheets** | Free and flexible. | Manual and always late. | The real competitor for the first 50 customers. |

---

## 5. Choosing the initial customer segment

Each segment is scored 1–5 (5 = best).

| Segment | Pain intensity | Data accessible without install | Sales cycle | Budget authority | Reachability for us | **Total** |
|---|---|---|---|---|---|---|
| **AI-native startups** (AI is the product) | 5: token spend is COGS | 5: API-heavy | 5: weeks | 4 | 4 | **23** |
| **SaaS companies adding AI features** | 4 | 5 | 4 | 4 | 4 | **21** |
| **IT services companies** | 4: need client chargeback | 3: mixed tools | 3 | 3 | 4 | **17** |
| **Software dev organizations (in-house)** | 3: mainly seats | 4 | 3 | 3 | 3 | **16** |
| **GCCs / enterprise AI teams** | 4 | 2: security reviews, Azure/Bedrock | 1: 6–12 months | 2: HQ decides | 3 | **12** |

### Recommendation: beachhead segment

> **Software companies (AI-native and SaaS-with-AI) with 50–1,000 employees, spending $10k–$500k per month on AI
> across at least 2 model providers, plus coding-assistant seats.**

Why this segment:
- **The data is accessible.** OpenAI and Anthropic expose organization usage and cost data through admin APIs. GitHub Copilot and Cursor expose seat and usage data. We can show real value with **read-only keys and no install**. *(Exact endpoints, scopes and limits are verified in Phase 11. See `04-architecture.md` §8.)*
- **The pain is acute and recurring.** For AI-native companies, token spend is cost of goods sold. Unexplained changes hurt gross margin every month.
- **The buyer is close.** The CTO can buy a $500–$3,000/month tool without a 9-month procurement process.
- **They are easy to reach.** Founder communities, engineering-leader networks, AI meetups, and content about the cost of AI.

**Second segment (next 6–12 months):** IT services companies. Their killer feature is **client and project chargeback**, the same ledger with a different allocation dimension.
**Later segment:** GCCs and enterprises. They need Azure OpenAI, Bedrock, SSO/SCIM, SOC 2 and data residency first.

---

## 6. Positioning

**Category:** AI Spend Intelligence. We avoid "AI observability" (crowded, developer-focused) and "AI governance" (security budget).

**Positioning statement**
> For engineering and finance leaders at software companies whose AI bill is growing faster than their ability
> to explain it, **Cairn** is the AI ledger that turns every provider bill, API key and seat into one attributed,
> explainable record of spend, so you know what every AI dollar buys and where to cut. Unlike provider consoles,
> it covers every provider in one place. Unlike observability tools, it needs no proxy or SDK. Unlike FinOps
> platforms, it understands models, tokens, seats and people.

**Homepage headline candidates**
1. *"Know what every AI dollar buys."* ← recommended
2. *"Your AI bill, finally explained."*
3. *"One ledger for every model, agent and seat."*

**Three proof pillars**
1. **Connected in an hour, read-only.** No proxy, no SDK, no prompts collected.
2. **Every number shows its evidence.** Each figure is labelled *Measured*, *Estimated* or *Demo*, with its source and freshness.
3. **Explains, not just charts.** "Spend rose $4,210 (+38%). 71% came from higher input volume on model X in project Y. 18% came from a price change."

---

## 7. Differentiation (what makes it worth paying for)

1. **A unified AI ledger.** API token spend, seat subscriptions and invoices, normalized into one USD fact table with attribution to department → team → project → person.
2. **Spend change explanation.** Every period-over-period change is split into *volume*, *price* and *mix* effects, per model and per attribution dimension. This is computed deterministically, not generated by an LLM. Provider consoles and FinOps tools do not offer this for AI. It is our headline feature.
3. **An evidence grammar.** Every metric carries its provenance (source, sync time, Measured / Estimated / Demo). This builds trust with finance, and Guickly visibly lacks it.
4. **Attribution without instrumentation.** We map provider-side constructs (OpenAI projects and API keys, Anthropic workspaces and API keys, Copilot seats, Cursor members) to the org chart using rules. We do not proxy traffic.
5. **The AI Asset Graph** as the way to navigate the ledger. Click any node to see its spend, trend, owners and related assets.
6. **Recommendations with their assumptions shown.** Every estimated saving shows its formula and inputs, and no change is ever made automatically.

---

## 8. Business model hypotheses (to be validated, not assumed)

| # | Hypothesis | How we test it |
|---|---|---|
| H1 | Customers will pay a platform fee **tiered by monitored monthly AI spend**, not per seat. Seats would penalize wide adoption, which is the behaviour we want. | Pricing conversations in 15+ interviews. Price shown to pilot accounts before conversion. |
| H2 | Indicative tiers: **Starter ~$500/mo** (≤ $25k monitored spend), **Growth ~$1,500–3,000/mo** (≤ $250k), **Enterprise custom** (SSO/SCIM, Azure/Bedrock, chargeback, SLA). | Van Westendorp-style questions plus actual pilot-to-paid conversion. *These numbers are placeholders, not research.* |
| H3 | The value anchor is **savings identified** (unused seats, model mix) plus **finance hours saved** on month-end allocation. | Track identified versus actioned savings in pilots. |
| H4 | A free single-provider tier (for example, OpenAI only, 30-day history) drives bottom-up adoption without cannibalizing paid plans. | Run after MVP. Measure free-to-paid conversion. |
| H5 | IT services firms will pay more for per-client chargeback reports. | Interview 5 IT-services delivery and finance heads. |

**All prices are in USD.** Annual contracts get a discount. No usage fee as a percentage of spend at launch, because finance teams resist it.

---

## 9. Naming and brand risk (decision needed)

- The project folder is named `Ai_Cuickly`. That name is one letter away from **Guickly**, a live competitor in the
  same category. Using it publicly would create a likely **trademark confusion risk** and signal "clone".
  **I strongly recommend a distinct name.**
- Working codename in these documents: **Cairn** (a stack of stones that marks the trail). Alternatives: *Tallyline*, *Ledgerwise*, *Kestrel*.
  Each needs a trademark and domain check before use. I have not done that check.
- "AI Operations Command Center" is the **visual identity and in-app concept**, not the company name.

---

## 10. What success looks like in the first month for a customer

| Day | Value delivered |
|---|---|
| Day 0 (≤ 1 hour) | OpenAI and Anthropic connected read-only. 30–90 days of history backfilled. Spend by provider, model, project and API key in USD. |
| Week 1 | Org chart imported (CSV, or Google Workspace later). Attribution rules map keys and projects to teams. First showback by department. |
| Week 2 | Copilot and Cursor seats connected. The unused-seat report shows the first concrete savings in USD. |
| Week 3 | Budgets and alerts set. End-of-month forecast. First "why did spend change" explanation. |
| Week 4 | Monthly AI spend report exported for the CFO or board. Recommendations list with estimated savings and their assumptions. |

If we cannot deliver Day 0 and Week 2 reliably, the product is not ready to sell.
