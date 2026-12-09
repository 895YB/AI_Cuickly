# 02 — Customer Validation & Pilot Strategy

> Goal: before Phase 7 is finished, prove that the beachhead (software companies spending $10k–$500k/month on AI) will **pay**,
> not only say the idea is "interesting".

---

## 1. Riskiest assumptions, in order

1. **Pain:** AI spend is large and volatile enough that leaders want to explain it monthly, not quarterly.
2. **Gap:** Provider consoles, gateways and spreadsheets are not "good enough".
3. **Access:** Customers will hand over read-only **admin** API keys. This is a security concern, because admin keys are often broad.
4. **Attribution:** Mapping keys, projects and workspaces to teams is enough to produce useful showback, with no proxy.
5. **Willingness to pay:** at the H2 price points in `01-product-strategy.md` §8.
6. **Buyer:** the CTO can buy without CFO or procurement for deals under $3k/month.

---

## 2. Interview plan

- **Target:** 25 interviews in 4 weeks. Mix: 12 CTO/VP Eng, 6 finance/FinOps, 4 platform/ML leads, 3 IT-services delivery or finance heads.
- **Sourcing:** founder network, engineering-leader communities, LinkedIn outreach to people who post about AI costs, AI meetups, accelerator networks.
- **Rule:** ask about **past behaviour, not hypotheticals** (Mom Test style). Do not pitch until the last 5 minutes.
- **Record:** a structured note per interview in a shared spreadsheet. Score pain 1–5 and capture current spend, providers, tools and quotes.

### Interview questions

**Context (5 min)**
1. Which AI providers, models and tools does your company pay for today: APIs, chat subscriptions, coding assistants?
2. Roughly what was last month's total AI spend in USD? How confident are you in that number?
3. Who owns the AI budget? Who approves new AI tools?

**Last time it hurt (15 min). This is the most important block.**
4. Tell me about the last time AI spend surprised someone. What happened? Who noticed, and how?
5. How long did it take to find out why? Which tools or spreadsheets did you use?
6. What decision did you make afterwards: cut, cap, switch model, nothing?
7. How do you allocate AI cost to teams, products or customers today? Show me if you can.
8. How do you know whether your Copilot, Cursor or ChatGPT seats are being used?
9. Have you ever paid for duplicate AI subscriptions or unused seats? How did you find out?

**Current workarounds (10 min)**
10. What do you use today: provider dashboards, a gateway (LiteLLM, Portkey, Helicone), Langfuse, a FinOps tool, spreadsheets?
11. What does that NOT tell you that you wish it did?
12. How much time per month does someone spend reconciling AI invoices?
13. Have you evaluated or bought a tool for this? Why or why not?

**Measurement and ROI (5 min)**
14. Has leadership asked you to justify AI spend or prove ROI? What did you show them?
15. What metric would convince your CFO that an AI tool is worth it?

**Access and security (5 min)**
16. Would you give a third party a **read-only** admin or usage API key for OpenAI or Anthropic? What would it need to prove first?
17. Would you accept a tool that sees **metadata only** (tokens, cost, model, key, project) and never prompts?
18. Which security documents would your team need: SOC 2, DPA, pen test?

**Willingness to pay (5 min, at the end)**
19. If this showed spend by team and model, explained month-over-month changes, and found unused seats, what would it be worth to you per month?
20. At what price would it be too expensive to consider? At what price would it be so cheap you would doubt it?
21. Who else would need to approve this purchase?
22. Would you join a 60-day pilot with a pre-agreed conversion price if we hit success criteria you define?

---

## 3. Signals: what counts as evidence

| Weak signal (do not count) | Strong signal (count) |
|---|---|
| "Interesting, send me info" | Shares real spend numbers or a screen of their spreadsheet |
| "We'd probably use that" | Agrees to connect read-only keys in a pilot |
| Likes the demo | Signs a pilot agreement with a conversion price |
| Asks about features | Introduces their CFO or another buyer |
| — | Pays for the pilot, or signs an LOI with a stated monthly price |

---

## 4. Go / pivot / kill criteria (decided now, before the data)

Evaluated after 25 interviews and 6 pilot attempts:

| Result | Decision |
|---|---|
| ≥ 60% describe a specific recent spend surprise **and** ≥ 5 agree to a pilot **and** ≥ 3 commit to a price ≥ $500/mo | **Go.** Build the MVP as planned. |
| The pain is real but people will not share admin keys | **Pivot the access model.** CSV/invoice import first, or a self-hosted collector. |
| The pain sits mainly with IT services firms (client chargeback) | **Pivot the beachhead** to IT services. |
| < 30% report the pain, or no price commitments | **Stop or reposition.** Possibly toward coding-assistant seat ROI only. |

---

## 5. Pilot program (design partners)

- **Size:** 5–8 design partners from the beachhead.
- **Length:** 60 days. Free, or a nominal paid pilot (preferred: $500 credited toward the first year).
- **Data scope:** read-only OpenAI and Anthropic usage and cost data, Copilot and Cursor seat data, CSV org chart. **No prompts or responses.**
- **Success criteria, agreed in writing at kickoff and defined by the customer**, for example:
  - ≥ 90% of monthly AI spend is visible in Cairn and reconciles to invoices within ±2%.
  - ≥ 80% of API spend is attributed to a team or project.
  - At least one spend change explained and confirmed as correct by the customer.
  - Savings opportunities identified ≥ 3× the planned subscription price.
- **Cadence:** kickoff → weekly 30-minute check-in → day-30 review → day-60 conversion decision.
- **What we learn:** which views they open each week, which exports go to finance, and which numbers they dispute. Disputed numbers are the most valuable bug reports.

---

## 6. Validation timeline alongside the build

| Week | Validation | Build phase |
|---|---|---|
| 1–4 | 25 interviews. Refine the ICP. Clickable prototype of the homepage and cost views. | Phases 2–3 |
| 5–8 | Recruit 5–8 design partners. Sign pilot agreements. | Phases 4–5 |
| 9–14 | Pilots run on real OpenAI and Anthropic data. | Phases 5–7 |
| 15–16 | Conversion decisions. Pricing validated. | Phases 9–10 |

> Note. The roadmap (`08-roadmap.md`) moves the first real integrations earlier than the original Phase 11, so
> pilots can run on real data. A pilot on demo data validates nothing.
