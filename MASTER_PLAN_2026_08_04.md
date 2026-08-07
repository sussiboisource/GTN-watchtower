# GTN Watchtower — Master Plan (2026-08-04)

> **Single source of truth.** Consolidation of all features and architecture.

---

## 1. What GTN Watchtower Is

**GTN = Gross-to-Net** — the gap between what a company sells at list/gross price and what it actually collects as net revenue, after discounts, returns, bonuses, and other deductions.

**Watchtower** is a monitoring dashboard designed to:
- Pull live data from BigQuery via Google CLI (the sole data source)
- Evaluate every division, HQ, and stockist against four defined risk lenses
- Present findings through a guided decision tree so the user **reaches the conclusion themselves**
- Reduce cognitive load at every step: Division -> HQ -> Stockist -> Abnormal Behavior (Anomaly Detection)

---

## 2. Data Anonymization & Confidentiality Engine

To protect company database privacy and hide internal warehouse primary keys/schema codes:
- **`anonymizer.py`** intercepts all outgoing API payloads in `dashboard_server.py`.
- Strips raw primary key fields (`PARTNER_ID`, `CUSTOMER_ID`, `ORDER_ID`, `LOAD_BATCH_ID`).
- Cleanses string names (e.g. `Mumbai Central (HQ00125)` -> `Mumbai Central`).
- Masks raw HQ codes into clean public tokens (`HQ-125`).

---

## 3. Decision Tree Hierarchy & Guided Reasoning

1. **Level 1: Division** (Macro View)
   - Evaluates Division-level Net Margin %, Discount Rate %, and GTN Lenses.
   - Highlights divisions in Red / Amber / Grey.
   - Includes **`🔍 Detailed Focus`** button to open the Entity Inspector Modal.

2. **Level 2: HQ (Territory Headquarters) — Collapsible**
   - Drills down into specific HQ locations.
   - Minimizable toggle to save space.

3. **Level 3: Stockist (Channel Partner) — Collapsible**
   - Drills down into individual stockists/distributors within the selected HQ.
   - Minimizable toggle.

4. **Level 4: Abnormal Behavior (Anomaly Detection)**

---

## 4. Multi-Grain Period Selection & Comparison Engine

Supported Grains:
- **Day**: `YYYY-MM-DD`
- **Week**: `YYYY-MM-Ww`
- **Month**: `YYYY-MM` (Default)
- **Quarter**: `YYYY-Qx`
- **Year**: `YYYY`

Changing the Grain in the header dynamically regenerates the Period dropdowns (`Current Period` vs `Baseline Period`) and calculates accurate period-over-period deltas across all 5 divisions in the **PM & TM Period Comparison Benchmark Modal**.

---

## 5. Detailed Overview Entity Inspector Modal

Clicking **`🔍 Detailed Focus`** opens an executive modal providing:
- Gross Revenue (₹)
- Net Sales %
- Absolute GTN Leakage ₹
- Territory HQ breakdown table for the selected entity.

---

Document updated: 2026-08-04
