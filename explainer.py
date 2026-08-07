"""
GTN Watchtower - Deterministic Explainability Engine
=====================================================
Generates human-readable root-cause explanations for every division's
Red/Amber/Grey status from in-memory lens result dicts.

This module works 100% WITHOUT an LLM API key.
It uses the template strings in config/params.py to produce exact,
auditable, number-backed reason strings.
"""

import sys
import os

sys.path.insert(0, os.path.dirname(__file__))
from config.params import EXPLAINABILITY_CONFIG

# Friendly display names for each lens
LENS_DISPLAY_NAMES = {
    "gross_vs_net_growth_gap":                  "Gross vs Net Growth Gap",
    "discounted_vs_non_discounted_contribution": "Discounted Channel Share Shift",
    "discounted_vs_non_discounted_growth_gap":   "Discounted vs Non-Discounted Growth Gap",
    "sales_returns_pct_change":                  "Sales Returns % Change",
}

# Short one-liners for breach summary in the color template
LENS_SHORT_BREACH = {
    "gross_vs_net_growth_gap": (
        "gross sales growth outpacing net sales growth by {v:.2f}pp"
    ),
    "discounted_vs_non_discounted_contribution": (
        "discounted channel share rising by {v:.2f}pp"
    ),
    "discounted_vs_non_discounted_growth_gap": (
        "discounted channel growing {v:.2f}pp faster than non-discounted"
    ),
    "sales_returns_pct_change": (
        "returns rate rising by {v:.2f}pp vs prior period"
    ),
}


def _breach_summary(lens_results: dict) -> str:
    """Build a comma-separated one-liner of all ACT lens breaches."""
    parts = []
    for key, data in lens_results.items():
        if data.get("status") == "ACT" and not data.get("suppressed"):
            v = data["value"]
            template = LENS_SHORT_BREACH.get(key, key)
            parts.append(template.format(v=v))
    if not parts:
        return "no active breaches (suppressed by broad-market context)"
    return "; ".join(parts)


def _lens_detail_lines(lens_results: dict) -> list[str]:
    """Return one explanation line per breached lens."""
    templates = EXPLAINABILITY_CONFIG["lens_explanation_templates"]
    lines = []
    for key, data in lens_results.items():
        status = data.get("status", "TAIL")
        suppressed = data.get("suppressed", False)
        val = data["value"]
        thresh = data.get("threshold", "?")

        if status == "ACT" and not suppressed:
            tmpl = templates.get(key, "Lens {key} breached threshold.")
            line = tmpl.format(
                metric_value=val,
                threshold_val=thresh,
                horizon_window=3,
            )
            lines.append(f"  ⚠ [ACT]   {LENS_DISPLAY_NAMES.get(key, key)}: {line}")

        elif status == "ACT" and suppressed:
            reason = data.get("suppression_reason", "broad market dip")
            lines.append(
                f"  ↓ [SUPPRESSED] {LENS_DISPLAY_NAMES.get(key, key)}: "
                f"Would have been ACT ({val:.2f}%) but suppressed — {reason}"
            )

        elif status == "CHECK":
            lines.append(
                f"  ~ [CHECK]  {LENS_DISPLAY_NAMES.get(key, key)}: "
                f"Metric at {val:.2f}% — approaching threshold ({thresh}%). Monitor closely."
            )

        else:
            lines.append(
                f"  ✓ [TAIL]   {LENS_DISPLAY_NAMES.get(key, key)}: "
                f"Metric at {val:.2f}% — within normal range."
            )
    return lines


def generate_explanation(result: dict) -> str:
    """
    Generate a complete, human-readable explanation for a single
    CHANNEL_PARTNER result dict as returned by lens_engine.evaluate_all().

    This is entirely deterministic — no LLM required.
    """
    color_templates = EXPLAINABILITY_CONFIG["color_templates"]
    partner = result["partner"]
    color = result["color"]
    act_count = result["act_count"]
    abs_leakage = result["absolute_leakage_inr"]
    rel_pct = result["relative_severity_pct"]
    lens_results = result["lenses"]
    anomaly = result.get("anomaly_flag", False)

    breach_summary = _breach_summary(lens_results)
    lens_lines = _lens_detail_lines(lens_results)

    # Top-level color reason
    header = color_templates[color].format(
        division_id=partner,
        act_count=act_count,
        lens_breach_summary=breach_summary,
        absolute_leakage_inr=abs_leakage,
        relative_severity_pct=rel_pct,
    )

    # Anomaly addendum
    anomaly_note = ""
    if anomaly:
        anomaly_note = (
            "\n  ⚡ [ANOMALY] Unusual positive spike detected in gross sales "
            "for this period. Verify whether this is a genuine win or a "
            "reporting/channel-stuffing irregularity."
        )

    # Lens detail block
    lens_block = "\n".join(lens_lines)

    return (
        f"\n{'═' * 72}\n"
        f"  {header}\n"
        f"{'─' * 72}\n"
        f"  Lens-by-Lens Breakdown:\n"
        f"{lens_block}"
        f"{anomaly_note}\n"
        f"{'═' * 72}\n"
    )


def generate_all_explanations(results: list[dict]) -> str:
    """Generate and concatenate explanations for all partner results."""
    return "\n".join(generate_explanation(r) for r in results)
