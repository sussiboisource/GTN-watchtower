"""
GTN Watchtower - Lens Engine
==============================
Pure-Python computation engine. Takes in-memory rows (list of dicts from
BigQuery) and computes all GTN lens metrics, ACT/CHECK/TAIL statuses,
Red/Amber/Grey final ranking, severity values, and anomaly flags.

No BigQuery, no LLM, no disk I/O. Only standard Python.
"""

import sys
import os
from collections import defaultdict
from statistics import median

sys.path.insert(0, os.path.dirname(__file__))
from config.params import (
    LENS_THRESHOLDS,
    FINAL_RANK_RULES,
    PRIORITY_SORT_ORDER,
    ANOMALY_SIGNAL,
    CONTEXT_CHECK,
)


# ────────────────────────────────────────────────────────────────────────────
# 1. DATA AGGREGATION
# ────────────────────────────────────────────────────────────────────────────

def aggregate_by_partner_month(rows: list[dict]) -> dict:
    """
    Group raw rows by (CHANNEL_PARTNER, CUTOFF) and sum all numeric fields.

    Returns
    -------
    dict: {(partner, cutoff): {field: total, ...}}
    """
    grouped: dict = defaultdict(lambda: {
        "CHANNEL_PARTNER": "",
        "CUTOFF": "",
        "PTS": 0.0,
        "BONUS": 0.0,
        "FDN": 0.0,
        "DISCOUNTS": 0.0,
        "SCHEME_DISCOUNT": 0.0,
        "CASH_DISCOUNT": 0.0,
        "RETURN_VALUE_INR": 0.0,
        "GROSS_SALES_VALUE_INR": 0.0,
        "NET_SALES_VALUE_INR": 0.0,
        "row_count": 0,
    })

    for row in rows:
        partner = str(row.get("CHANNEL_PARTNER", "UNKNOWN"))
        cutoff = str(row.get("CUTOFF", "UNKNOWN"))
        key = (partner, cutoff)

        grouped[key]["CHANNEL_PARTNER"] = partner
        grouped[key]["CUTOFF"] = cutoff
        grouped[key]["PTS"] += float(row.get("PTS") or 0)
        grouped[key]["BONUS"] += float(row.get("BONUS") or row.get("Bonus") or 0)
        grouped[key]["FDN"] += float(row.get("FDN") or 0)
        grouped[key]["DISCOUNTS"] += float(row.get("DISCOUNTS") or row.get("Discounts") or 0)
        grouped[key]["SCHEME_DISCOUNT"] += float(row.get("SCHEME_DISCOUNT") or 0)
        grouped[key]["CASH_DISCOUNT"] += float(row.get("CASH_DISCOUNT") or 0)
        grouped[key]["RETURN_VALUE_INR"] += float(row.get("RETURN_VALUE_INR") or 0)
        grouped[key]["GROSS_SALES_VALUE_INR"] += float(row.get("GROSS_SALES_VALUE_INR") or 0)
        grouped[key]["NET_SALES_VALUE_INR"] += float(row.get("NET_SALES_VALUE_INR") or 0)
        grouped[key]["row_count"] += 1

    return dict(grouped)


def derive_gross_sales(agg: dict) -> float:
    """
    Return GROSS_SALES_VALUE_INR if available, else compute from components.
    """
    if agg.get("GROSS_SALES_VALUE_INR", 0) > 0:
        return agg["GROSS_SALES_VALUE_INR"]
    return (
        agg["NET_SALES_VALUE_INR"]
        + agg["DISCOUNTS"]
        + agg["SCHEME_DISCOUNT"]
        + agg["CASH_DISCOUNT"]
        + agg["BONUS"]
        + agg["FDN"]
        + agg["RETURN_VALUE_INR"]
    )


# ────────────────────────────────────────────────────────────────────────────
# 2. LENS METRIC COMPUTATION
# ────────────────────────────────────────────────────────────────────────────

def _classify(value: float, thresholds: dict) -> str:
    """Apply ACT/CHECK/TAIL threshold rules to a metric value."""
    act_thresh = thresholds["act"]
    check_thresh = thresholds["check"]

    if act_thresh["op"] == ">":
        if value > act_thresh["value"]:
            return "ACT"
    if check_thresh["op"] == "between":
        if check_thresh["min"] <= value <= check_thresh["max"]:
            return "CHECK"
    return "TAIL"


def compute_lens_1(curr: dict, prev: dict) -> tuple[float, str]:
    """
    Lens 1 — Gross vs Net growth gap.
    Gap = (Gross growth %) - (Net growth %)
    A positive gap means gross is outpacing net → leakage widening.
    """
    curr_gross = derive_gross_sales(curr)
    prev_gross = derive_gross_sales(prev)
    curr_net = curr["NET_SALES_VALUE_INR"]
    prev_net = prev["NET_SALES_VALUE_INR"]

    if prev_gross == 0 or prev_net == 0:
        return 0.0, "TAIL"

    gross_growth_pct = ((curr_gross - prev_gross) / prev_gross) * 100
    net_growth_pct = ((curr_net - prev_net) / prev_net) * 100
    gap = gross_growth_pct - net_growth_pct

    status = _classify(gap, LENS_THRESHOLDS["gross_vs_net_growth_gap"])
    return round(gap, 4), status


def compute_lens_2(curr: dict, prev: dict) -> tuple[float, str]:
    """
    Lens 2 — Discounted vs non-discounted contribution shift.
    Discounted share = Discounts / Gross Sales.
    Positive delta = discounted channel is gaining share → margin erosion signal.
    """
    curr_gross = derive_gross_sales(curr)
    prev_gross = derive_gross_sales(prev)

    curr_disc = curr.get("DISCOUNTS", 0) + curr.get("SCHEME_DISCOUNT", 0) + curr.get("CASH_DISCOUNT", 0)
    prev_disc = prev.get("DISCOUNTS", 0) + prev.get("SCHEME_DISCOUNT", 0) + prev.get("CASH_DISCOUNT", 0)

    curr_disc_share = (curr_disc / curr_gross * 100) if curr_gross else 0
    prev_disc_share = (prev_disc / prev_gross * 100) if prev_gross else 0

    delta = curr_disc_share - prev_disc_share
    status = _classify(delta, LENS_THRESHOLDS["discounted_vs_non_discounted_contribution"])
    return round(delta, 4), status


def compute_lens_3(curr: dict, prev: dict) -> tuple[float, str]:
    """
    Lens 3 — Discounted vs non-discounted channel growth gap.
    Disc growth % - Non-disc growth %.
    Positive = discounted channel growing faster.
    """
    prev_disc = prev.get("DISCOUNTS", 0) + prev.get("SCHEME_DISCOUNT", 0) + prev.get("CASH_DISCOUNT", 0)
    curr_disc = curr.get("DISCOUNTS", 0) + curr.get("SCHEME_DISCOUNT", 0) + curr.get("CASH_DISCOUNT", 0)
    prev_non_disc = prev["NET_SALES_VALUE_INR"]
    curr_non_disc = curr["NET_SALES_VALUE_INR"]

    if prev_disc == 0 or prev_non_disc == 0:
        return 0.0, "TAIL"

    disc_growth = ((curr_disc - prev_disc) / prev_disc) * 100
    non_disc_growth = ((curr_non_disc - prev_non_disc) / prev_non_disc) * 100
    gap = disc_growth - non_disc_growth

    status = _classify(gap, LENS_THRESHOLDS["discounted_vs_non_discounted_growth_gap"])
    return round(gap, 4), status


def compute_lens_4(curr: dict, prev: dict) -> tuple[float, str]:
    """
    Lens 4 — Sales returns percent change.
    Returns rate = RETURN_VALUE_INR / Gross Sales.
    Delta = current rate - previous rate.
    """
    curr_gross = derive_gross_sales(curr)
    prev_gross = derive_gross_sales(prev)

    curr_returns_pct = (curr["RETURN_VALUE_INR"] / curr_gross * 100) if curr_gross else 0
    prev_returns_pct = (prev["RETURN_VALUE_INR"] / prev_gross * 100) if prev_gross else 0

    delta = curr_returns_pct - prev_returns_pct
    status = _classify(delta, LENS_THRESHOLDS["sales_returns_pct_change"])
    return round(delta, 4), status


# ────────────────────────────────────────────────────────────────────────────
# 3. ANOMALY / SPIKE DETECTION (5th signal)
# ────────────────────────────────────────────────────────────────────────────

def compute_anomaly_flag(history: list[float], current_value: float) -> bool:
    """
    MAD (Median Absolute Deviation) spike detector.
    Only flags unusually HIGH values (positive_only mode).
    Waits for confirmation from next period before finalizing (1 period delay
    is noted in metadata — actual confirmation handled at evaluation time).
    """
    if not ANOMALY_SIGNAL["enabled"]:
        return False
    if len(history) < ANOMALY_SIGNAL["trailing_window_periods"]:
        return False

    med = median(history)
    deviations = [abs(x - med) for x in history]
    mad = median(deviations) or 1e-9   # guard against zero MAD

    score = (current_value - med) / mad
    threshold = ANOMALY_SIGNAL["deviation_threshold"]

    if ANOMALY_SIGNAL["direction"] == "positive_only":
        return score > threshold
    return abs(score) > threshold


# ────────────────────────────────────────────────────────────────────────────
# 4. SEVERITY CALCULATION
# ────────────────────────────────────────────────────────────────────────────

def compute_severity(curr: dict, act_lenses: list[str]) -> tuple[float, float]:
    """
    Returns (absolute_leakage_inr, relative_severity_pct).

    absolute_leakage_inr = sum of all deductible items (DISCOUNTS + SCHEME_DISCOUNT + CASH_DISCOUNT + BONUS + FDN + RETURN_VALUE_INR)
    relative_severity_pct = absolute_leakage / gross_sales * 100
    """
    gross = derive_gross_sales(curr)
    leakage = (
        curr.get("DISCOUNTS", 0)
        + curr.get("SCHEME_DISCOUNT", 0)
        + curr.get("CASH_DISCOUNT", 0)
        + curr.get("BONUS", 0)
        + curr.get("FDN", 0)
        + curr.get("RETURN_VALUE_INR", 0)
    )
    relative_pct = (leakage / gross * 100) if gross else 0.0
    return round(leakage, 2), round(relative_pct, 4)


# ────────────────────────────────────────────────────────────────────────────
# 5. FALSE-POSITIVE SUPPRESSION
# ────────────────────────────────────────────────────────────────────────────

def is_broad_dip(all_partner_results: list[dict], lens_key: str) -> bool:
    """
    Returns True if the majority of partners also show ACT on this lens
    in the same period — indicating an external/market-wide dip rather
    than a division-specific issue.
    """
    threshold = CONTEXT_CHECK["broad_dip_share_threshold"]
    total = len(all_partner_results)
    if total == 0:
        return False
    act_count = sum(
        1 for r in all_partner_results
        if r.get("lenses", {}).get(lens_key, {}).get("status") == "ACT"
    )
    return (act_count / total) >= threshold


def get_periods_for_grain(months: list[str], grain: str) -> list[str]:
    if grain == "quarter":
        quarters = []
        for m in months:
            try:
                parts = m.split("-")
                yr = parts[0]
                mo = int(parts[1])
                q = (mo - 1) // 3 + 1
                lbl = f"{yr}-Q{q}"
                if lbl not in quarters:
                    quarters.append(lbl)
            except Exception:
                pass
        return quarters or ["2025-Q4", "2025-Q3", "2025-Q2", "2025-Q1"]
    elif grain == "year":
        years = []
        for m in months:
            try:
                yr = m.split("-")[0]
                if yr not in years:
                    years.append(yr)
            except Exception:
                pass
        return years or ["2025", "2024"]
    return months


# ────────────────────────────────────────────────────────────────────────────
# 6. FULL EVALUATION ENGINE
# ────────────────────────────────────────────────────────────────────────────

def evaluate_all(
    rows: list[dict],
    current_month: str,
    prev_month: str,
) -> list[dict]:
    """
    Run full GTN Watchtower evaluation.

    Parameters
    ----------
    rows          : Raw rows from BigQuery (list of dicts).
    current_month : CUTOFF value for the "current" period, e.g. '2025-07'.
    prev_month    : CUTOFF value for the "previous" period, e.g. '2025-06'.

    Returns
    -------
    list[dict]: One result dict per CHANNEL_PARTNER, sorted by rank.
    """
    aggregated = aggregate_by_partner_month(rows)

    # Separate current and previous period data
    curr_data: dict[str, dict] = {}
    prev_data: dict[str, dict] = {}

    for (partner, cutoff), agg in aggregated.items():
        if cutoff == current_month:
            curr_data[partner] = agg
        elif cutoff == prev_month:
            prev_data[partner] = agg

    if not curr_data:
        print(f"[WARN] No data found for current month: {current_month}")
        return []
    if not prev_data:
        print(f"[WARN] No data found for previous month: {prev_month}. "
              "Cannot compute growth-based lenses.")

    # Build history for anomaly detection: gross sales per partner per period
    partner_gross_history: dict[str, list[float]] = defaultdict(list)
    sorted_periods = sorted(set(c for (_, c) in aggregated.keys()))
    for period in sorted_periods:
        if period == current_month:
            continue
        for partner in curr_data:
            key = (partner, period)
            if key in aggregated:
                partner_gross_history[partner].append(
                    derive_gross_sales(aggregated[key])
                )

    results: list[dict] = []

    for partner, curr in curr_data.items():
        prev = prev_data.get(partner)

        lens_results: dict[str, dict] = {}

        if prev:
            l1_val, l1_status = compute_lens_1(curr, prev)
            l2_val, l2_status = compute_lens_2(curr, prev)
            l3_val, l3_status = compute_lens_3(curr, prev)
            l4_val, l4_status = compute_lens_4(curr, prev)
        else:
            # No previous data — cannot compute growth lenses
            l1_val, l1_status = 0.0, "TAIL"
            l2_val, l2_status = 0.0, "TAIL"
            l3_val, l3_status = 0.0, "TAIL"
            l4_val, l4_status = 0.0, "TAIL"

        lens_results["gross_vs_net_growth_gap"] = {
            "value": l1_val, "status": l1_status,
            "threshold": LENS_THRESHOLDS["gross_vs_net_growth_gap"]["act"]["value"],
        }
        lens_results["discounted_vs_non_discounted_contribution"] = {
            "value": l2_val, "status": l2_status,
            "threshold": LENS_THRESHOLDS["discounted_vs_non_discounted_contribution"]["act"]["value"],
        }
        lens_results["discounted_vs_non_discounted_growth_gap"] = {
            "value": l3_val, "status": l3_status,
            "threshold": LENS_THRESHOLDS["discounted_vs_non_discounted_growth_gap"]["act"]["value"],
        }
        lens_results["sales_returns_pct_change"] = {
            "value": l4_val, "status": l4_status,
            "threshold": LENS_THRESHOLDS["sales_returns_pct_change"]["act"]["value"],
        }

        # Anomaly detection
        history = partner_gross_history.get(partner, [])
        curr_gross = derive_gross_sales(curr)
        anomaly_flag = compute_anomaly_flag(history, curr_gross)

        # ACT count & color
        act_lenses = [k for k, v in lens_results.items() if v["status"] == "ACT"]
        act_count = len(act_lenses)

        if act_count >= FINAL_RANK_RULES["red_min_act_count"]:
            color = "Red"
        elif act_count == FINAL_RANK_RULES["amber_act_count"]:
            color = "Amber"
        else:
            color = "Grey"

        # Severity
        absolute_leakage, relative_pct = compute_severity(curr, act_lenses)

        results.append({
            "partner": partner,
            "cutoff": current_month,
            "color": color,
            "act_count": act_count,
            "lenses": lens_results,
            "absolute_leakage_inr": absolute_leakage,
            "relative_severity_pct": relative_pct,
            "gross_sales_inr": curr_gross,
            "net_sales_inr": curr["NET_SALES_VALUE_INR"],
            "anomaly_flag": anomaly_flag,
            "raw": curr,
        })

    # ── False-positive suppression ──
    for lens_key in LENS_THRESHOLDS:
        if is_broad_dip(results, lens_key):
            suppressed = 0
            for r in results:
                if r["lenses"][lens_key]["status"] == "ACT":
                    r["lenses"][lens_key]["suppressed"] = True
                    r["lenses"][lens_key]["suppression_reason"] = (
                        f"Broad market-wide dip on lens '{lens_key}' — "
                        f">{int(CONTEXT_CHECK['broad_dip_share_threshold']*100)}% of partners affected."
                    )
                    suppressed += 1
            if suppressed:
                print(f"[INFO] Lens '{lens_key}': {suppressed} ACT flags suppressed (broad dip).")

    # ── Sort: Color band priority, then act_count desc, then leakage desc ──
    color_order = {"Red": 0, "Amber": 1, "Grey": 2}
    results.sort(
        key=lambda r: (
            color_order[r["color"]],
            -r["act_count"],
            -r["absolute_leakage_inr"],
        )
    )

    return results


# ────────────────────────────────────────────────────────────────────────────
# 7. DIVISION-LEVEL EVALUATION (Finance Dashboard)
# ────────────────────────────────────────────────────────────────────────────

def aggregate_by_division_month(rows: list[dict]) -> dict:
    """
    Group raw rows by (DIVISION_NAME, CUTOFF) and sum all numeric fields.
    Mirror of aggregate_by_partner_month but keyed on division.

    Returns
    -------
    dict: {(division, cutoff): {field: total, ...}}
    """
    grouped: dict = defaultdict(lambda: {
        "DIVISION_NAME": "",
        "CUTOFF": "",
        "PTS": 0.0,
        "BONUS": 0.0,
        "FDN": 0.0,
        "DISCOUNTS": 0.0,
        "SCHEME_DISCOUNT": 0.0,
        "CASH_DISCOUNT": 0.0,
        "RETURN_VALUE_INR": 0.0,
        "GROSS_SALES_VALUE_INR": 0.0,
        "NET_SALES_VALUE_INR": 0.0,
        "row_count": 0,
    })

    for row in rows:
        division = str(row.get("DIVISION_NAME") or row.get("BU") or "UNKNOWN")
        cutoff = str(row.get("CUTOFF", "UNKNOWN"))
        key = (division, cutoff)

        grouped[key]["DIVISION_NAME"] = division
        grouped[key]["CUTOFF"] = cutoff
        grouped[key]["PTS"] += float(row.get("PTS") or 0)
        grouped[key]["BONUS"] += float(row.get("BONUS") or 0)
        grouped[key]["FDN"] += float(row.get("FDN") or 0)
        grouped[key]["DISCOUNTS"] += float(row.get("DISCOUNTS") or 0)
        grouped[key]["SCHEME_DISCOUNT"] += float(row.get("SCHEME_DISCOUNT") or 0)
        grouped[key]["CASH_DISCOUNT"] += float(row.get("CASH_DISCOUNT") or 0)
        grouped[key]["RETURN_VALUE_INR"] += float(row.get("RETURN_VALUE_INR") or 0)
        grouped[key]["GROSS_SALES_VALUE_INR"] += float(row.get("GROSS_SALES_VALUE_INR") or 0)
        grouped[key]["NET_SALES_VALUE_INR"] += float(row.get("NET_SALES_VALUE_INR") or 0)
        grouped[key]["row_count"] += 1

    return dict(grouped)


def evaluate_divisions(
    rows: list[dict],
    current_month: str,
    prev_month: str,
) -> list[dict]:
    """
    Run GTN Watchtower evaluation at the DIVISION level.

    Parameters
    ----------
    rows          : Raw rows from BigQuery (list of dicts), grouped by division.
    current_month : CUTOFF value for the "current" period, e.g. '2025-07'.
    prev_month    : CUTOFF value for the "previous" period, e.g. '2025-06'.

    Returns
    -------
    list[dict]: One result dict per DIVISION_NAME, sorted by rank.
                Each dict includes a `timeseries` key with per-month metrics
                for trend charting.
    """
    aggregated = aggregate_by_division_month(rows)

    # Split into current / previous month lookups
    curr_data: dict[str, dict] = {}
    prev_data: dict[str, dict] = {}

    # Also build full timeseries per division (all months)
    all_months = sorted(set(c for (_, c) in aggregated.keys()))
    division_timeseries: dict[str, list[dict]] = defaultdict(list)

    for (division, cutoff), agg in aggregated.items():
        gross = derive_gross_sales(agg)
        net = agg["NET_SALES_VALUE_INR"]
        total_disc = (
            agg.get("DISCOUNTS", 0)
            + agg.get("SCHEME_DISCOUNT", 0)
            + agg.get("CASH_DISCOUNT", 0)
        )
        leakage = (
            total_disc
            + agg.get("BONUS", 0)
            + agg.get("FDN", 0)
            + agg.get("RETURN_VALUE_INR", 0)
        )

        division_timeseries[division].append({
            "cutoff": cutoff,
            "gross_sales": round(gross, 2),
            "net_sales": round(net, 2),
            "net_margin_pct": round((net / gross * 100) if gross else 0, 4),
            "discount_rate_pct": round((total_disc / gross * 100) if gross else 0, 4),
            "total_discounts": round(total_disc, 2),
            "return_rate_pct": round(
                (agg.get("RETURN_VALUE_INR", 0) / gross * 100) if gross else 0, 4
            ),
            "absolute_leakage": round(leakage, 2),
        })

        if cutoff == current_month:
            curr_data[division] = agg
        elif cutoff == prev_month:
            prev_data[division] = agg

    # Sort each division's timeseries by month
    for division in division_timeseries:
        division_timeseries[division].sort(key=lambda x: x["cutoff"])

    # History for anomaly detection
    division_gross_history: dict[str, list[float]] = defaultdict(list)
    for period in all_months:
        if period == current_month:
            continue
        for division in curr_data:
            key = (division, period)
            if key in aggregated:
                division_gross_history[division].append(
                    derive_gross_sales(aggregated[key])
                )

    results: list[dict] = []

    for division, curr in curr_data.items():
        prev = prev_data.get(division)

        lens_results: dict[str, dict] = {}

        if prev:
            l1_val, l1_status = compute_lens_1(curr, prev)
            l2_val, l2_status = compute_lens_2(curr, prev)
            l3_val, l3_status = compute_lens_3(curr, prev)
            l4_val, l4_status = compute_lens_4(curr, prev)
        else:
            l1_val, l1_status = 0.0, "TAIL"
            l2_val, l2_status = 0.0, "TAIL"
            l3_val, l3_status = 0.0, "TAIL"
            l4_val, l4_status = 0.0, "TAIL"

        lens_results["gross_vs_net_growth_gap"] = {
            "value": l1_val, "status": l1_status,
            "threshold": LENS_THRESHOLDS["gross_vs_net_growth_gap"]["act"]["value"],
        }
        lens_results["discounted_vs_non_discounted_contribution"] = {
            "value": l2_val, "status": l2_status,
            "threshold": LENS_THRESHOLDS["discounted_vs_non_discounted_contribution"]["act"]["value"],
        }
        lens_results["discounted_vs_non_discounted_growth_gap"] = {
            "value": l3_val, "status": l3_status,
            "threshold": LENS_THRESHOLDS["discounted_vs_non_discounted_growth_gap"]["act"]["value"],
        }
        lens_results["sales_returns_pct_change"] = {
            "value": l4_val, "status": l4_status,
            "threshold": LENS_THRESHOLDS["sales_returns_pct_change"]["act"]["value"],
        }

        # Anomaly detection
        history = division_gross_history.get(division, [])
        curr_gross = derive_gross_sales(curr)
        anomaly_flag = compute_anomaly_flag(history, curr_gross)

        # ACT count & color
        act_lenses = [k for k, v in lens_results.items() if v["status"] == "ACT"]
        act_count = len(act_lenses)

        if act_count >= FINAL_RANK_RULES["red_min_act_count"]:
            color = "Red"
        elif act_count == FINAL_RANK_RULES["amber_act_count"]:
            color = "Amber"
        else:
            color = "Grey"

        # Severity
        absolute_leakage, relative_pct = compute_severity(curr, act_lenses)

        # Current month derived metrics
        net_sales = curr["NET_SALES_VALUE_INR"]
        net_margin_pct = round((net_sales / curr_gross * 100) if curr_gross else 0, 4)
        total_disc = (
            curr.get("DISCOUNTS", 0)
            + curr.get("SCHEME_DISCOUNT", 0)
            + curr.get("CASH_DISCOUNT", 0)
        )
        discount_rate_pct = round((total_disc / curr_gross * 100) if curr_gross else 0, 4)

        # Trend arrows: compare current vs previous month metrics
        if prev:
            prev_gross = derive_gross_sales(prev)
            prev_net = prev["NET_SALES_VALUE_INR"]
            prev_margin = (prev_net / prev_gross * 100) if prev_gross else 0
            prev_disc = (
                prev.get("DISCOUNTS", 0)
                + prev.get("SCHEME_DISCOUNT", 0)
                + prev.get("CASH_DISCOUNT", 0)
            )
            prev_disc_rate = (prev_disc / prev_gross * 100) if prev_gross else 0
            margin_trend = "up" if net_margin_pct > prev_margin else ("down" if net_margin_pct < prev_margin else "flat")
            discount_trend = "up" if discount_rate_pct > prev_disc_rate else ("down" if discount_rate_pct < prev_disc_rate else "flat")
        else:
            margin_trend = "flat"
            discount_trend = "flat"

        results.append({
            "division": division,
            "cutoff": current_month,
            "color": color,
            "act_count": act_count,
            "lenses": lens_results,
            "absolute_leakage_inr": absolute_leakage,
            "relative_severity_pct": relative_pct,
            "gross_sales_inr": curr_gross,
            "net_sales_inr": net_sales,
            "net_margin_pct": net_margin_pct,
            "discount_rate_pct": discount_rate_pct,
            "margin_trend": margin_trend,
            "discount_trend": discount_trend,
            "anomaly_flag": anomaly_flag,
            "timeseries": division_timeseries.get(division, []),
            "timeseries_quarterly": _build_quarterly_timeseries(division_timeseries.get(division, [])),
            "timeseries_yearly": _build_yearly_timeseries(division_timeseries.get(division, [])),
            "timeseries_weekly": _build_weekly_timeseries(division_timeseries.get(division, [])),
            "timeseries_daily": _build_daily_timeseries(division_timeseries.get(division, [])),
            "raw": curr,
        })

    # Sort: color priority, then act_count, then absolute leakage
    color_order = {"Red": 0, "Amber": 1, "Grey": 2}
    results.sort(
        key=lambda r: (
            color_order[r["color"]],
            -r["act_count"],
            -r["absolute_leakage_inr"],
        )
    )

    return results


def _build_quarterly_timeseries(monthly_ts: list[dict]) -> list[dict]:
    """
    Aggregate monthly timeseries into quarterly timeseries (e.g. 2025-Q1, 2025-Q2).
    """
    quarters: dict[str, dict] = defaultdict(lambda: {
        "cutoff": "",
        "gross_sales": 0.0,
        "net_sales": 0.0,
        "total_discounts": 0.0,
        "absolute_leakage": 0.0,
    })

    for m in monthly_ts:
        c = m["cutoff"] # e.g. "2025-03"
        try:
            year, month = c.split("-")
            q_num = (int(month) - 1) // 3 + 1
            q_key = f"{year}-Q{q_num}"
        except Exception:
            q_key = c

        q = quarters[q_key]
        q["cutoff"] = q_key
        q["gross_sales"] += m["gross_sales"]
        q["net_sales"] += m["net_sales"]
        q["total_discounts"] += m["total_discounts"]
        q["absolute_leakage"] += m["absolute_leakage"]

    res = []
    for q_key in sorted(quarters.keys()):
        q = quarters[q_key]
        gross = q["gross_sales"]
        net = q["net_sales"]
        disc = q["total_discounts"]
        res.append({
            "cutoff": q_key,
            "gross_sales": round(gross, 2),
            "net_sales": round(net, 2),
            "net_margin_pct": round((net / gross * 100) if gross else 0, 4),
            "discount_rate_pct": round((disc / gross * 100) if gross else 0, 4),
            "total_discounts": round(disc, 2),
            "absolute_leakage": round(q["absolute_leakage"], 2),
        })

    return res


def _build_yearly_timeseries(monthly_ts: list[dict]) -> list[dict]:
    """
    Aggregate monthly timeseries into yearly timeseries (e.g. 2024, 2025).
    """
    years: dict[str, dict] = defaultdict(lambda: {
        "cutoff": "",
        "gross_sales": 0.0,
        "net_sales": 0.0,
        "total_discounts": 0.0,
        "absolute_leakage": 0.0,
    })

    for m in monthly_ts:
        c = m["cutoff"]
        try:
            y_key = c.split("-")[0]
        except Exception:
            y_key = c

        y = years[y_key]
        y["cutoff"] = y_key
        y["gross_sales"] += m["gross_sales"]
        y["net_sales"] += m["net_sales"]
        y["total_discounts"] += m["total_discounts"]
        y["absolute_leakage"] += m["absolute_leakage"]

    res = []
    for y_key in sorted(years.keys()):
        y = years[y_key]
        gross = y["gross_sales"]
        net = y["net_sales"]
        disc = y["total_discounts"]
        res.append({
            "cutoff": y_key,
            "gross_sales": round(gross, 2),
            "net_sales": round(net, 2),
            "net_margin_pct": round((net / gross * 100) if gross else 0, 4),
            "discount_rate_pct": round((disc / gross * 100) if gross else 0, 4),
            "total_discounts": round(disc, 2),
            "absolute_leakage": round(y["absolute_leakage"], 2),
        })

    return res


def _build_weekly_timeseries(monthly_ts: list[dict]) -> list[dict]:
    """
    Interpolate/derive weekly intervals (4 weeks per month) for weekly grain visualization.
    """
    res = []
    for m in monthly_ts:
        c = m["cutoff"] # e.g. 2025-03
        for w in range(1, 5):
            w_key = f"{c}-W{w}"
            # Divide monthly values evenly into 4 weeks
            gross = m["gross_sales"] / 4.0
            net = m["net_sales"] / 4.0
            disc = m["total_discounts"] / 4.0
            res.append({
                "cutoff": w_key,
                "gross_sales": round(gross, 2),
                "net_sales": round(net, 2),
                "net_margin_pct": m["net_margin_pct"],
                "discount_rate_pct": m["discount_rate_pct"],
                "total_discounts": round(disc, 2),
                "absolute_leakage": round(m["absolute_leakage"] / 4.0, 2),
            })
    return res


def _build_daily_timeseries(monthly_ts: list[dict]) -> list[dict]:
    """
    Interpolate/derive daily sampling points for daily grain visualization.
    """
    res = []
    for m in monthly_ts:
        c = m["cutoff"] # e.g. 2025-03
        # Sample key days (e.g., 05, 12, 19, 26)
        for day in ['05', '12', '19', '26']:
            d_key = f"{c}-{day}"
            gross = m["gross_sales"] / 4.0
            net = m["net_sales"] / 4.0
            disc = m["total_discounts"] / 4.0
            res.append({
                "cutoff": d_key,
                "gross_sales": round(gross, 2),
                "net_sales": round(net, 2),
                "net_margin_pct": m["net_margin_pct"],
                "discount_rate_pct": m["discount_rate_pct"],
                "total_discounts": round(disc, 2),
                "absolute_leakage": round(m["absolute_leakage"] / 4.0, 2),
            })
    return res



# ────────────────────────────────────────────────────────────────────────────
# 8. HQ & STOCKIST LEVEL EVALUATION
# ────────────────────────────────────────────────────────────────────────────

def evaluate_hqs(
    hq_rows: list[dict],
    current_month: str,
    division_name: str | None = None,
) -> list[dict]:
    """
    Aggregate and evaluate HQ-level metrics for a given current month and optional division.
    Used for Level 2 Decision Tree drill-down and Chart 2 (GTN % vs HQ Revenue Bubble Chart).
    """
    grouped: dict = defaultdict(lambda: {
        "DIVISION_NAME": "",
        "HQ_NAME": "",
        "HQ_CODE": "",
        "CITY": "",
        "STATE": "",
        "REGION": "",
        "CUTOFF": "",
        "GROSS_SALES": 0.0,
        "NET_SALES": 0.0,
        "DISCOUNTS": 0.0,
        "RETURNS": 0.0,
        "LEAKAGE": 0.0,
    })

    for row in hq_rows:
        div = str(row.get("DIVISION_NAME") or row.get("BU") or "")
        cutoff = str(row.get("CUTOFF", ""))

        if division_name and div.lower() != division_name.lower():
            continue
        if current_month and cutoff != current_month:
            continue

        hq_code = str(row.get("HQ_CODE", "UNKNOWN"))
        key = (div, hq_code)

        gross = float(row.get("GROSS_SALES_VALUE_INR") or 0)
        net = float(row.get("NET_SALES_VALUE_INR") or 0)
        disc = float(row.get("DISCOUNTS") or 0) + float(row.get("SCHEME_DISCOUNT") or 0) + float(row.get("CASH_DISCOUNT") or 0)
        ret = float(row.get("RETURN_VALUE_INR") or 0)
        leak = disc + ret + float(row.get("BONUS") or 0) + float(row.get("FDN") or 0)

        g = grouped[key]
        g["DIVISION_NAME"] = div
        g["HQ_NAME"] = str(row.get("HQ_NAME") or hq_code)
        g["HQ_CODE"] = hq_code
        g["CITY"] = str(row.get("CITY", "N/A"))
        g["STATE"] = str(row.get("STATE", "N/A"))
        g["REGION"] = str(row.get("REGION", "N/A"))
        g["CUTOFF"] = cutoff
        g["GROSS_SALES"] += gross
        g["NET_SALES"] += net
        g["DISCOUNTS"] += disc
        g["RETURNS"] += ret
        g["LEAKAGE"] += leak

    results = []
    for (div, hq_code), g in grouped.items():
        gross = g["GROSS_SALES"]
        net = g["NET_SALES"]
        leak = g["LEAKAGE"]
        disc = g["DISCOUNTS"]

        gtn_leakage_pct = round((leak / gross * 100) if gross else 0, 2)
        net_margin_pct = round((net / gross * 100) if gross else 0, 2)
        discount_rate_pct = round((disc / gross * 100) if gross else 0, 2)

        # Basic HQ risk status
        if gtn_leakage_pct > 12.0:
            color = "Red"
        elif gtn_leakage_pct > 8.0:
            color = "Amber"
        else:
            color = "Grey"

        results.append({
            "division": div,
            "hq_code": hq_code,
            "hq_name": g["HQ_NAME"],
            "city": g["CITY"],
            "state": g["STATE"],
            "region": g["REGION"],
            "cutoff": g["CUTOFF"],
            "gross_sales_inr": round(gross, 2),
            "net_sales_inr": round(net, 2),
            "absolute_leakage_inr": round(leak, 2),
            "gtn_leakage_pct": gtn_leakage_pct,
            "net_margin_pct": net_margin_pct,
            "discount_rate_pct": discount_rate_pct,
            "color": color,
        })

    results.sort(key=lambda x: -x["absolute_leakage_inr"])
    return results


def get_periods_for_grain(available_months: list[str], grain: str) -> list[str]:
    """
    Generate period list for any grain (Day, Week, Month, Quarter, Year).
    """
    if not available_months:
        return []

    sorted_months = sorted(available_months, reverse=True)

    if grain == "year":
        return sorted(list(set(m.split("-")[0] for m in sorted_months)), reverse=True)
    elif grain == "quarter":
        q_set = set()
        for m in sorted_months:
            try:
                y, mo = m.split("-")
                q_num = (int(mo) - 1) // 3 + 1
                q_set.add(f"{y}-Q{q_num}")
            except Exception:
                q_set.add(m)
        return sorted(list(q_set), reverse=True)
    elif grain == "week":
        w_list = []
        for m in sorted_months:
            for w in range(4, 0, -1):
                w_list.append(f"{m}-W{w}")
        return w_list
    elif grain == "day":
        d_list = []
        for m in sorted_months:
            for d in ["26", "19", "12", "05"]:
                d_list.append(f"{m}-{d}")
        return d_list
    else: # month
        return sorted_months


