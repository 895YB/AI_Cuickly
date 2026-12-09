# Control guide

**Control** (`/app/control`) answers "Which budgets, approvals and alert rules keep AI spend in check?" Cairn records
decisions and raises alerts. It never blocks an app, revokes a key or changes anything at a provider.

## Budgets
Budgets for the organization, a department, team, project, provider or model, with alert thresholds. See
`docs/cost-and-alerts.md`. Owners, admins and finance manage them.

## Apps (the registry)
- Record each AI app's status: **Approved**, **Under review**, **Not approved** or **Retired**, with vendor,
  category, owner team, a review-by date (overdue reviews are flagged) and a decision note.
- Link each app to the connected integrations and subscriptions that show it in use; its spend for the selected
  range is the sum of those. A source can belong to only one app.
- **In your data, not in the registry** lists integrations and subscriptions no app covers yet, with *Add to
  registry*. It does not discover apps Cairn has no data for.
- Owners and admins change the registry; everyone else can read it. Every change is in the audit log.

## Alert rules
For each kind of alert, choose whether it is raised, whether it is emailed, and to which roles:
budget threshold crossed, budget forecast to be exceeded, unusual daily spend, spend on an app that is not
approved (checked monthly), and integration failing. Team leads can receive budget alerts, only for their own
teams' budgets. Owners, admins and finance change rules.

## Access
- The role matrix shows what each role can do. Change a member's role in Settings, Members.
- **Team leads** see spend only for the teams chosen for them here. Spend not attributed to one of their teams is not
  included, and they cannot open the organization-wide Visibility and Asset Graph views. A team lead with no teams
  sees no spend. Owners and admins choose the teams.

## Audit log
Every change, newest first. Entries cannot be edited or deleted. Owners, admins and finance can read it.

All amounts are USD only.
