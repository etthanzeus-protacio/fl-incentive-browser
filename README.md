# FL Incentive Hub v0.23 — browser UAT

Static browser application. No server-side Python, no API, no database, no app installation. All sample inputs are fictional. The public UAT must not be used to process real personal/payment/business data until approved by the company. Hosting exposes the app source and the general validation logic, including template fields. Actual memo-specific mappings, source hashes, reviewed corrections, rates, and dealer rosters are **not** included in this deployment.

## GitHub Pages deployment (synthetic testing)

1. Extract the deployment ZIP.
2. Create a **separate** public repository, e.g. `fl-incentive-browser`, for the static UAT build. Keep the old Render demo untouched.
3. In the new repository, use **Add file > Upload files**. Drag the **contents** of the extracted folder (index.html, app.js, worker.js, style.css, engine, vendor, demo, README.md and .nojekyll) onto the page. Commit to main. Do not upload the ZIP itself or the enclosing folder.
4. Check that index.html is at the repository root and the engine/vendor/demo folders are at that same level. The .nojekyll marker is intended to prevent Jekyll processing; if the Windows upload omits it, create a new empty file named `.nojekyll` at the repo root.
5. Settings > Pages > Build and deployment > Source: Deploy from a branch > main > / (root) > Save. Wait for GitHub to show Visit site.
6. Open the site. Wait for **Local engine ready**. The browser downloads its static engine assets and consumes files locally. Check the fictional test below on the final host.
7. Share this **test** site only with intended reviewers. Do not load actual company data or publish a real private reference without company authorization.

GitHub Pages is a public static host when using a free public repository; sharing the URL narrowly is not access control. Current official instructions: https://docs.github.com/en/pages/quickstart and https://docs.github.com/en/pages/getting-started-with-github-pages/configuring-a-publishing-source-for-your-github-pages-site .

## Synthetic UAT (download the five files from the page)

1. References: import DEMO_Reference.xlsx. The current fictional payment file will be loaded in the weekly batch.
2. Memo & monthly setup: choose December 2026, select HP-only scope, extract DEMO_CVIS_Memo.pdf and DEMO_WVIS_Memo.pdf one at a time. Enter fictional reviewer and approval text; verify displayed dates and rates; activate each memo. No private memo reference needed for this test.
3. Confirm no memo for MIN, NCR, CLU, SLU. For CVIS choose RKA; for WVIS choose RKA + SME. Confirm both exhaustive dealer classes. For this fictional case choose WVIS Credit Memo verified none. Confirm the monthly scope. To test automatic restore within the same reviewed month, opt in to remember the reviewed setup and save.
4. Weekly processing: in Select both weekly files together, choose DEMO_Raw.xlsx and DEMO_Payments.xlsx (in either order). The app checks the file headers and loads the payment reference. Select Week 2 (the generic filename does not encode the filing week). The Generate button displays the chosen period. Click it; no routine weekly checkboxes are required. Expected: ₱350, 2 payable transactions, ₱250 GCash and ₱100 BDO. Download the supporting-documents ZIP (Excel, review and provenance filenames include period and payment channel when applicable, e.g. DRAFT_FL_2026-12_Week_2_GCash_Funding.xlsx), verify the funding totals, and never file or import the drafts.
5. Reload: a remembered reviewed setup for the current month restores automatically, but payments are session-only. For a synthetic historic month, review the restored setup again. Try a batch with two payment files and check that the previous ZIP, payment and week clear. Replace the raw query with a correctly structured file with an unrecognized filename and check that the week clears. An unresolved model or missing payment must prevent a filing bundle. Clear the session and stored setup after testing.

## Private operational workflow (only on an approved and trusted host/device)

The separate **FL_Private_Memo_Rules_v0.16.json** is an internal business reference, not part of this repository. Keep it private with BOE reference files; do not commit, host, email publicly, or publish it. It includes prior confirmed, hash-bound exact-source memo interpretations and a product phrase mapping. New files must be extracted and reviewed; unsupported or ambiguous formats remain held.

Import a reference catalog, then in Memo & monthly setup expand Private memo reference, choose the local JSON, check trusted reference confirmation, and load it. It is processed in browser memory. Import/verify new applicable PDF(s), then confirm scope. Reviewed rate snapshots are saved only if you explicitly opt in or export a reviewed setup. To restore a setup for weekly use, you do not need to reload memo PDFs or this policy until you extract a new memo. Payment snapshots remain session-only; the current authorized XLSX/CSV export and raw XLSX query can be selected together. Reject unrecognized, duplicate-category or ambiguous inputs. Separate manual inputs remain available.

Important limitations: no OCR for arbitrary scanned memos, no live Google Sheets login/sync, no automatic K3 import or filing, no auth within the app, no independent security audit. Private policy JSON is an authorized reference, not cryptographically signed approval. A compromised host or device can defeat local controls; source code and deployment integrity must be approved. No personal subscription is required for synthetic static-host testing, subject to host terms and limits. Production host/access policy requires company authorization. 

## Version and dependencies
v0.23 keeps the local browser engine and adds a two-file batch selector with content-based classification. No Google sign-in or API key is required for this workflow. Funding, Master Sell-Out and K3 draft exports approximate the original visible layout, colors, fonts and widths from template structural metadata. Master summary remains static, not an original live PivotTable or macro-enabled workbook. It supports reviewed model edits, restores a remembered current-month setup, detects supported Monday query filenames, clears stale week selections, and makes the reconciled ZIP the primary output. It uses bundled unmodified Pyodide 0.29.3 and local Python wheels. See THIRD_PARTY_NOTICES.md. 
