# Google Workspace (directory)

**Status: Beta.** Built from the Admin SDK Directory API and service-account documentation (checked 2026-12-09) and
tested against a fake that follows them. Not yet tested against a real Workspace.

## What Cairn reads

`GET https://admin.googleapis.com/admin/directory/v1/users?customer=my_customer` (all pages): each user's primary
email, full name, primary organization's department and title, and whether they are suspended or archived. Nothing
else: no mail, files, groups or calendars. Cairn never changes the directory.

## What it does in Cairn

On each sync:

- Everyone in the directory becomes (or updates) a **person** on Settings → Directory, matched by email.
- Suspended or archived users are marked **inactive**.
- A person **with no team** who has a department joins the team "*Department* (Google Workspace)" in a department of
  that name. Both are created if needed and can be renamed or reorganised afterwards.
- A team you chose by hand is **never** changed. Nobody is deleted, even if they leave the directory.

This fills in "adoption by department" and team-lead scoping without a CSV import.

## Setup

1. Create a service account for Cairn in any Google Cloud project and create a JSON key for it.
2. In the Admin console → Security → API controls → **Domain-wide delegation**, add the service account's client ID with
   exactly one scope: `https://www.googleapis.com/auth/admin.directory.user.readonly`.
3. In Cairn: Integrations → *Google Workspace*. Enter the email of an admin who can read users (Cairn acts on their
   behalf, read-only) and choose the JSON key file.

## Sign-in

An RS256 JWT with `sub` set to that admin, exchanged at Google's token endpoint for a one-hour token. Cairn shows the
key's `private_key_id` ending, never any part of the private key.

## Freshness and sync

Hourly with the other integrations; a directory change appears within the hour.

## Errors

| Answer | Cairn shows |
|---|---|
| Token endpoint 400/401 | Google did not accept the service account: check the key and that domain-wide delegation grants the read-only directory scope for that admin |
| 403 | The admin cannot read users |

## To confirm on the first live test

- [ ] Delegation with only the read-only user scope is enough for `users.list` with `customer=my_customer`.
- [ ] Departments come through `organizations[].department` as entered in the Admin console.
- [ ] People count matches the Admin console's user list.
