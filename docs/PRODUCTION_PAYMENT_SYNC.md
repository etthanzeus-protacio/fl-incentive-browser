# Production payment sync decision record (not deployed)

The public GitHub Pages demo is only a fictional UAT. The `sync-uat/`
route accepts the exact fictional raw file; it is not an operational
payment integration. Keep the current batch-upload flow available until
the company authorizes the production environment.

## One-time administrator setup

1. Obtain authorization from the GCash reference owner and the relevant
   company IT/data owner for a managed host, authorized operators, and
   retention/security controls. Do not make the source spreadsheet public.
2. Have Sales/BOE maintain a restricted minimum-data spreadsheet or
   approved view containing only `FL No.` and `GCASH #` (text), without
   unrelated employee personal details. Do not share the full employee
   database with a new application solely to read two columns.
3. Preferred production design: an authenticated company-managed
   application endpoint uses a dedicated service identity with **Viewer**
   access only to the minimum-data spreadsheet. Request Sheets read-only
   OAuth scope; store credentials in approved secret management or use the
   host's managed identity, not browser code or GitHub.
4. Enforce BOE operator authentication, authorized group membership,
   approved spreadsheet/range pinned server-side, HTTPS and restrictive
   same-origin access. Do not let browser input change the sheet ID, scope,
   account, URL, or range.
5. Verify the identity cannot edit the source or access unrelated Drive
   files. Never embed OAuth client secrets, service account keys, actual
   IDs, account rows or access tokens in the public repo.

Google's browser `drive.file` scope limits access to selected files but can
permit edits when the signed-in user is an editor; it is not a true
read-only scope. The Sheets read-only scope covers accessible spreadsheets,
not just a tab or range. See the [Google Sheets scopes](https://developers.google.com/workspace/sheets/api/scopes)
and [Drive API scopes](https://developers.google.com/workspace/drive/api/guides/api-specific-auth).

## Production runtime contract

- Operator reviews and saves the approved monthly memo; catalog remains
  local on an authorized browser. Weekly, operator uploads only a raw query.
- Generate clears prior payment rows, prior output and any stale run state.
  The approved private host fetches the current pinned A:B range from
  Sheets, checks exact headers/string identifiers, validates uniqueness and
  forwards only the required fields to the local worker, with retrieval time
  and source provenance. No token or Google secret reaches the worker.
- Reject unavailable, malformed, conflicting or unverified sources and
  withhold financial/K3 output. Do not use a stale cached payout account or
  silently fall back to an old reference. The operator may deliberately
  return to the current verified export workflow if authorized.
- Payment values and raw rows are session-only; no browser persistent
  storage, analytics, public logs or account-number display. Approved
  output storage and final payout/filing approval remain unchanged.
- Validate against actual already-approved historical runs on the approved
  environment, verify the original sheet remains unmodified, and conduct a
  no-coaching operator trial before production sign-off.

The UAT tests only the public fictional user experience and browser-side
fail-closed controls. It does not establish company authorization or the
production service identity, host, data access or security audit.
