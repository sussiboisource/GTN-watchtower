"""
GTN Watchtower - Parameter Configuration
==========================================
All business-tunable parameters live in this single file.
Nothing here should require touching pipeline/SQL code to change.

Every parameter is versioned. When you change a value, bump PARAM_VERSION
and update EFFECTIVE_FROM so historical runs can be explained against the
version that produced them.
"""

PARAM_VERSION = "v2.0"
EFFECTIVE_FROM = "2026-08-03"


# ---------------------------------------------------------------------------
# 0. LIVE BIGQUERY SDK & GCP PROJECT CONFIGURATION
# ---------------------------------------------------------------------------
# Watchtower connects live to Google Cloud BigQuery via google-cloud-bigquery SDK.
# Data is fetched on-demand into memory (Python dicts). No permanent JSON files are written.
GCP_CONFIG = {
    "project_id": "my-pharma-demo-4567",       # Enterprise GCP Project ID
    "dataset_id": "curated",                   # BigQuery Dataset ID
    "location": "asia-south1",                 # GCP Region
    "source_table": "`my-pharma-demo-4567.curated.layer4_FT_VW_FACT_ORDER_DETAILS`",
    "dim_partner_table": "`my-pharma-demo-4567.curated.dim_channel_partner`",
    "dim_division_table": "`my-pharma-demo-4567.curated.dim_division`",
    "dim_hq_table": "`my-pharma-demo-4567.curated.dim_hq`",
    "default_bu_filter": "1=1",                # Read all BU divisions by default
    "use_gcp_project": True,                   # Direct GCP BigQuery SDK connection flag
    "read_only": True,                         # Strict Read-Only mode enforcement
}


# ---------------------------------------------------------------------------
# 0.1 IN-MEMORY DATA PIPELINE & QUERY TOOL CONFIGURATION
# ---------------------------------------------------------------------------
# Transient in-memory data structures (Python dictionaries / memory JSON)
# feed directly into Python filtering, sorting, lens math, and LLM reasoning.
IN_MEMORY_PIPELINE_CONFIG = {
    "storage_mode": "IN_MEMORY_DICTS",         # Temporary interchange format, not disk database
    "sdk_package": "google-cloud-bigquery",    # Python BigQuery SDK
    "auth_method": "APPLICATION_DEFAULT_CREDENTIALS", # gcloud auth or GOOGLE_APPLICATION_CREDENTIALS
    "cache_in_memory": True,                   # Retain active query result in agent memory during session
    "refresh_command": "refresh",              # CLI command to re-fetch live BigQuery data on demand
    "tool_calling_mode": "PARAMETERIZED_SQL",  # Dynamic SQL generation for large datasets / date ranges
    "schema_fields": [
        "CHANNEL_PARTNER",
        "DIVISION_NAME",
        "BU",
        "ORDER_DATE",
        "CUTOFF",
        "PTS",
        "BONUS",
        "FDN",
        "DISCOUNTS",
        "SCHEME_DISCOUNT",
        "CASH_DISCOUNT",
        "RETURN_VALUE_INR",
        "GROSS_SALES_VALUE_INR",
        "NET_SALES_VALUE_INR",
    ],
}


# ---------------------------------------------------------------------------
# 1. LENS THRESHOLDS (ACT / CHECK / TAIL)
# ---------------------------------------------------------------------------
# Each of the 4 core lenses gets its own threshold band. These are PRESET
# for now (fixed round numbers). They are placeholders, not calibrated
# values — see docs/calibration_plan.md for how these get tuned later
# using percentile-based and outcome-based methods.
#
# unit: "percent" means the lens metric is expressed as a % gap/change.
# tail  -> low-risk / fine band
# check -> watch band
# act   -> PROBLEM band. This is what counts toward the final Red/Amber/
#          Grey ranking below (see FINAL_RANK_RULES). Multiple ACT lenses
#          on the same division = Red.

LENS_THRESHOLDS = {
    "gross_vs_net_growth_gap": {
        "unit": "percent",
        "tail": {"op": "<", "value": 1.0},
        "check": {"op": "between", "min": 1.0, "max": 3.0},
        "act": {"op": ">", "value": 3.0},
        "horizon_window_periods": 3,   # months of trailing history used for persistence
    },
    "discounted_vs_non_discounted_contribution": {
        "unit": "percent",
        "tail": {"op": "<", "value": 1.0},
        "check": {"op": "between", "min": 1.0, "max": 3.0},
        "act": {"op": ">", "value": 3.0},
        "horizon_window_periods": 3,
    },
    "discounted_vs_non_discounted_growth_gap": {
        "unit": "percent",
        "tail": {"op": "<", "value": 1.0},
        "check": {"op": "between", "min": 1.0, "max": 3.0},
        "act": {"op": ">", "value": 3.0},
        "horizon_window_periods": 3,
    },
    "sales_returns_pct_change": {
        "unit": "percent",
        "tail": {"op": "<", "value": 1.0},
        "check": {"op": "between", "min": 1.0, "max": 3.0},
        "act": {"op": ">", "value": 3.0},
        "horizon_window_periods": 2,   # returns are noisier, shorter window
    },
}


# ---------------------------------------------------------------------------
# 2. FINAL RANK RULE (Red / Amber / Grey)
# ---------------------------------------------------------------------------
FINAL_RANK_RULES = {
    "red_min_act_count": 2,     # >= this many ACT lenses -> Red
    "amber_act_count": 1,       # exactly this many ACT lenses -> Amber
    "grey_act_count": 0,        # zero ACT lenses -> Grey
}


# ---------------------------------------------------------------------------
# 3. PRIORITY / SORT ORDER WITHIN EACH COLOR BAND
# ---------------------------------------------------------------------------
# Stage 1 approach (current, fixed): sort by ACT count first, then by
# absolute leakage value, then by persistence. No fitted weights yet —
# this is intentional. See docs/calibration_plan.md, Section 2.
#
# absolute_leakage_field: which field represents recoverable rupee value
# for a division (used as tiebreaker within a color band).

PRIORITY_SORT_ORDER = [
    "act_count",              # descending
    "absolute_leakage_inr",   # descending
    "persistence_score",      # descending
]

# Reserved for Stage 2 (fitted weights), not used yet:
PRIORITY_SCORE_WEIGHTS = {
    "severity": None,
    "persistence": None,
    "agreement": None,
    "acceleration": None,
    "recovery": None,
}


# ---------------------------------------------------------------------------
# 4. SEVERITY DEFINITIONS (exposed separately, not merged into one score)
# ---------------------------------------------------------------------------
SEVERITY_DEFINITIONS = {
    "absolute_leakage_inr": "gap_value_inr = leakage_pct * net_sales_value_inr",
    "relative_severity_pct": "leakage_pct as % of the division's own gross sales value",
}


# ---------------------------------------------------------------------------
# 5. CONTEXT / FALSE-POSITIVE SUPPRESSION
# ---------------------------------------------------------------------------
CONTEXT_CHECK = {
    "method": "cross_division_correlation",
    "description": (
        "If a threshold breach is shared by a large share of divisions in "
        "the same period, treat it as a broad/external dip rather than a "
        "division-specific issue."
    ),
    "broad_dip_share_threshold": 0.5,   # e.g. 50%+ of divisions dipping together
}


# ---------------------------------------------------------------------------
# 6. ANOMALY / SPIKE SIGNAL (5th signal, separate from the 4 leakage lenses)
# ---------------------------------------------------------------------------
ANOMALY_SIGNAL = {
    "enabled": True,
    "metric": "gross_sales_value_inr",       # confirm against curated field availability
    "method": "mad",                          # median absolute deviation (robust to outliers)
    "trailing_window_periods": 10,
    "deviation_threshold": 3.0,               # MAD multiples to flag as anomalous
    "direction": "positive_only",             # only flag unusually HIGH periods
    "confirmation_delay_periods": 1,          # wait 1 period before finalizing flag
    "counts_toward_act": False,               # kept OUT of Red/Amber/Grey color logic
    "output_field": "anomaly_flag",           # separate field in serving table
}


# ---------------------------------------------------------------------------
# 7. EXPLAINABILITY ENGINE & COLOR SCHEMA REASON TEMPLATES
# ---------------------------------------------------------------------------
# Every division status must include a plain-English explanation of WHY
# it was assigned its color status (Red / Amber / Grey) and what exact
# lens metrics caused it.
EXPLAINABILITY_CONFIG = {
    "enabled": True,
    "llm_optional": True,                      # LLM is optional; system works 100% standalone without an API key
    "fallback_mode": "DETERMINISTIC_TEMPLATES", # Default mode if no LLM API key is present
    "generation_mode": "HYBRID",               # Deterministic templates for primary reasons, LLM if key available
    "json_input_source": "lens_results_json",  # In-memory dict / JSON data source
    "color_templates": {
        "Red": (
            "CRITICAL WARNING (Red): Division '{division_id}' is in danger due to {act_count} active lens breaches. "
            "Primary drivers: {lens_breach_summary}. Total estimated leakage: ₹{absolute_leakage_inr:,.2f} ({relative_severity_pct:.2f}% of gross sales)."
        ),
        "Amber": (
            "ATTENTION REQUIRED (Amber): Division '{division_id}' triggered 1 active lens breach ({lens_breach_summary}). "
            "Monitor closely over the next period. Total estimated leakage: ₹{absolute_leakage_inr:,.2f} ({relative_severity_pct:.2f}% of gross sales)."
        ),
        "Grey": (
            "STABLE (Grey): Division '{division_id}' shows no active lens breaches. All leakage indicators are within normal parameters."
        ),
    },
    "lens_explanation_templates": {
        "gross_vs_net_growth_gap": (
            "Gross sales growth exceeded Net sales growth by {metric_value:.2f}% (Threshold: {threshold_val}%), signaling growing gross-to-net leakage over {horizon_window} periods."
        ),
        "discounted_vs_non_discounted_contribution": (
            "Non-discounted channel sales contribution dropped by {metric_value:.2f}% (Threshold: {threshold_val}%), indicating heavy margin erosion towards discounted channels."
        ),
        "discounted_vs_non_discounted_growth_gap": (
            "Discounted channel growth outpaced non-discounted channel growth by {metric_value:.2f}% (Threshold: {threshold_val}%)."
        ),
        "sales_returns_pct_change": (
            "Sales returns as a percentage of gross sales rose by {metric_value:.2f}% (Threshold: {threshold_val}%), exceeding historical baseline."
        ),
    },
}


# ---------------------------------------------------------------------------
# 8. VALIDATION RULES (enforced by a validator script, not this file)
# ---------------------------------------------------------------------------
# - Lens threshold bands must be mutually exclusive and exhaustive.
# - PARAM_VERSION and EFFECTIVE_FROM are mandatory on every change.
# - Old versions must be retained (not overwritten) for audit/explainability.
