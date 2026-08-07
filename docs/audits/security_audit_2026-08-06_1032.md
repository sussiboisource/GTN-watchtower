# GTN Watchtower — Pre-Production Security Audit
**Date**: 2026-08-06
**Time**: 10:32 IST
**Audited by**: Antigravity AI
**Project**: GTN Watchtower (c:\Users\ASUS\Projects\GTN Watchtower)
**GCP Project**: my-pharma-demo-4567 -> Production target
**Status at audit**: Pre-production / migrating from demo DB to company BigQuery

---

## WHAT IS ALREADY SAFE

| Area | Status | Detail |
|---|---|---|
| No disk writes of raw data | Safe | bigquery_client.py fetches all data into Python dicts in memory only. No CSV/JSON files written to disk |
| Read-only BQ connection | Safe | read_only: True flag set in GCP_CONFIG. ADC credentials should be scoped to roles/bigquery.dataViewer only - verify in GCP IAM Console |
| Raw PKs stripped before frontend | Safe | anonymizer.py sanitize_payload() strips PARTNER_ID, CUSTOMER_ID, ORDER_ID, LOAD_BATCH_ID, SKU_ID, BRAND_ID before any payload hits the browser |
| SQL injection prevention | Safe | User-supplied strings are escaped with .replace("'"'"'", "'"'"''"'"'") before being interpolated into SQL |
| No raw data in API responses | Safe | Both /api/status and /api/divisions run through sanitize_payload(). The internal "raw" key is also explicitly stripped |
| ADC auth only, no hardcoded secrets | Safe | Auth is Application Default Credentials (gcloud auth) - no API keys or service account JSON in source code |
| Aggregated data only in frontend | Safe | All BigQuery queries use GROUP BY + SUM() - no row-level order details or customer PII ever sent to browser |
| sanitize_payload on standalone HTML export | Safe | export_standalone_html.py runs sanitize_payload(standalone_data) before embedding in HTML bundle |

---

## ISSUES TO FIX BEFORE PRODUCTION

### Issue 1 - GCP Project ID hardcoded in config/params.py
File: config/params.py line 22
Severity: Medium
Risk: If this repo is pushed to GitHub or shared, the production GCP project ID leaks.
Fix: Move to env var:
    GCP_CONFIG = { "project_id": os.environ.get("GCP_PROJECT_ID", "my-pharma-demo-4567"), ... }
    Add GCP_PROJECT_ID=your-real-project-id to a .env file.

### Issue 2 - Full qualified BigQuery table names hardcoded with project ID
File: config/params.py lines 25-28
Severity: Medium
Risk: Same as Issue 1. Table paths also reveal project name.
Fix: Derive table names from env-var-driven project_id and dataset_id.

### Issue 3 - Standalone HTML embeds ALL data as plaintext JSON
File: export_standalone_html.py line 286
Severity: Known tradeoff (Orange)
Risk: Anyone with the .html file can open DevTools and read all KPI figures.
Assessment: By design for management sharing. Treat like a confidential PDF.
  - Raw DB identifiers (PKs) are already stripped by sanitize_payload
  - Control access at sharing layer (email, SharePoint permissions)
  - Optional: Add client-side AES password encryption via crypto-js

### Issue 4 - Flask server has ZERO authentication [HIGHEST PRIORITY]
File: dashboard_server.py
Severity: HIGH if network-exposed
Risk: Anyone on same network can hit http://<machine-ip>:5000 and read live BQ production data.
Fix options:
  - Localhost only (127.0.0.1:5000) -> No external exposure, fine
  - Cloud VM or server -> Put Google IAP or Nginx + Basic Auth in front
  - Do NOT run with debug=True in production

### Issue 5 - No .gitignore in project root
Severity: Medium
Risk: .env file or accidentally created credential JSON could be committed to git.
Minimum .gitignore:
    .env
    *.json
    __pycache__/
    *.pyc
    gtn_watchtower_dashboard.html

### Issue 6 - COALESCE(cp.CHANNEL_PARTNER, f.PARTNER_ID) raw ID fallback
Files: bigquery_client.py lines 96, 338, 525, 573
Severity: Low / Cosmetic
Risk: Raw internal PARTNER_ID value falls through as display name if partner has no dim table row.
Fix: COALESCE(NULLIF(TRIM(cp.CHANNEL_PARTNER), '"'"''"'"'), '"'"'Unknown Partner'"'"') AS CHANNEL_PARTNER

---

## SUMMARY CHECKLIST

| # | Issue | Severity | Status |
|---|---|---|---|
| 1 | Project ID hardcoded in config/params.py | Medium | Not fixed |
| 2 | Table names hardcoded with project ID | Medium | Not fixed |
| 3 | Standalone HTML = plaintext KPI JSON | Known tradeoff | Access-control at sharing layer |
| 4 | Flask server unauthenticated | HIGH if network-exposed | Not fixed |
| 5 | No .gitignore | Medium | Not fixed |
| 6 | PARTNER_ID raw fallback in SQL | Low | Not fixed |

---

## NEXT AUDIT TRIGGERS
Re-audit when:
- Flask server is moved to a cloud VM or shared machine
- Real production GCP project ID is configured
- Any new BigQuery table is added to the query surface
- Standalone HTML is shared outside the management team
- Authentication layer is added to Flask

---
Audit file: docs/audits/security_audit_2026-08-06_1032.md
