"""
GTN Watchtower - HTML Dashboard Server
========================================
Flask web server serving the finance-focused division dashboard.
Provides REST API endpoints for live BigQuery data, lens evaluations,
and division-level time-series metrics for Chart.js trend charts.

Run with: python dashboard_server.py
"""

import os
import sys
from datetime import datetime
from flask import Flask, jsonify, render_template, request

# Load dotenv if present
try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from bigquery_client import (
    fetch_data,
    fetch_division_data,
    fetch_hq_data,
    fetch_stockist_data,
    fetch_available_months,
    fetch_available_partners,
)
from lens_engine import evaluate_all, evaluate_divisions, evaluate_hqs, get_periods_for_grain
from explainer import generate_explanation
from anonymizer import sanitize_payload

# Optional LLM — kept for external site integration but not exposed in UI
try:
    # pyrefly: ignore [missing-import]
    from llm import ask_llm, LLM_AVAILABLE
except Exception:
    LLM_AVAILABLE = False
    def ask_llm(q, ctx):
        return "LLM not available."

app = Flask(__name__, template_folder="templates", static_folder="static")

# ── Server State ─────────────────────────────────────────────────────────────
_state = {
    "rows": [],              # partner-level rows (for existing evaluate_all)
    "division_rows": [],     # division-level rows (for evaluate_divisions)
    "hq_rows": [],           # hq-level rows (for evaluate_hqs)
    "results": [],           # partner-level results
    "division_results": [],  # division-level results
    "current_month": "",
    "prev_month": "",
    "loaded_at": None,
    "error": None,
}


def _auto_pick_months(available: list[str]) -> tuple[str, str]:
    if not available:
        return "", ""
    sorted_months = sorted(available, reverse=True)
    current = sorted_months[0]
    prev = sorted_months[1] if len(sorted_months) > 1 else sorted_months[0]
    return current, prev


def _load_data(current_month: str = None, prev_month: str = None):
    _state["error"] = None
    try:
        available = fetch_available_months()
        if not available:
            _state["error"] = "No available CUTOFF months returned from BigQuery."
            return

        if not current_month or not prev_month:
            current_month, prev_month = _auto_pick_months(available)

        # Fetch partner-level, division-level, and hq-level data
        _state["rows"] = fetch_data()
        _state["division_rows"] = fetch_division_data()
        _state["hq_rows"] = fetch_hq_data()

        _state["current_month"] = current_month
        _state["prev_month"] = prev_month
        _state["loaded_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        _state["results"] = evaluate_all(_state["rows"], current_month, prev_month)
        _state["division_results"] = evaluate_divisions(
            _state["division_rows"], current_month, prev_month
        )
        _state["error"] = None
    except Exception as e:
        _state["error"] = str(e)
        print(f"[ERROR] Failed loading BigQuery data: {e}")


# ── Routes ───────────────────────────────────────────────────────────────────

@app.route("/")
def index():
    return render_template("dashboard.html")


@app.route("/api/status")
def api_status():
    if not _state["division_results"]:
        _load_data()

    div_results = _state["division_results"]
    red_count   = sum(1 for r in div_results if r["color"] == "Red")
    amber_count = sum(1 for r in div_results if r["color"] == "Amber")
    grey_count  = sum(1 for r in div_results if r["color"] == "Grey")
    total_leakage = sum(r["absolute_leakage_inr"] for r in div_results)
    avg_margin = (
        sum(r["net_margin_pct"] for r in div_results) / len(div_results)
        if div_results else 0
    )

    return jsonify(sanitize_payload({
        "loaded_at":         _state["loaded_at"],
        "current_month":     _state["current_month"],
        "prev_month":        _state["prev_month"],
        "total_rows":        len(_state["rows"]),
        "total_divisions":   len(div_results),
        "red_count":         red_count,
        "amber_count":       amber_count,
        "grey_count":        grey_count,
        "total_leakage_inr": total_leakage,
        "avg_net_margin_pct": round(avg_margin, 4),
        "error":             _state["error"],
    }))


@app.route("/api/divisions")
def api_divisions():
    """
    Division-level GTN rankings with full per-month timeseries data.
    Primary endpoint for the finance dashboard charts and decision tree.
    """
    if not _state["division_results"]:
        _load_data()

    clean_results = []
    for r in _state["division_results"]:
        item = {k: v for k, v in r.items() if k != "raw"}
        clean_results.append(item)

    return jsonify(sanitize_payload({
        "current_month": _state["current_month"],
        "prev_month":    _state["prev_month"],
        "loaded_at":     _state["loaded_at"],
        "divisions":     clean_results,
    }))


from bigquery_client import (
    fetch_data,
    fetch_division_data,
    fetch_hq_data,
    fetch_stockist_data,
    fetch_available_months,
    fetch_available_partners,
    fetch_brand_data,
    fetch_sku_data,
    fetch_channel_partner_data,
)
from lens_engine import evaluate_all, evaluate_divisions, evaluate_hqs, get_periods_for_grain
from explainer import generate_explanation
from anonymizer import sanitize_payload


@app.route("/api/breakdown")
def api_breakdown():
    """
    Dimension breakdown endpoint (Territory HQ, Brand, SKU, Channel Partner).
    Query params: dimension (hq|brand|sku|partner), division (optional), month (optional)
    """
    dimension = request.args.get("dimension", "hq").strip().lower()
    division = request.args.get("division", "").strip()
    month = request.args.get("month", "").strip() or _state["current_month"]

    if dimension == "brand":
        rows = fetch_brand_data(division_name=division if division else None, cutoff_month=month)
    elif dimension == "sku":
        rows = fetch_sku_data(division_name=division if division else None, cutoff_month=month)
    elif dimension == "partner":
        rows = fetch_channel_partner_data(division_name=division if division else None, cutoff_month=month)
    else: # hq
        if not _state["hq_rows"]:
            _load_data()
        hq_results = evaluate_hqs(_state["hq_rows"], month, division if division else None)
        return jsonify(sanitize_payload({"dimension": "hq", "current_month": month, "division": division, "items": hq_results}))

    clean_items = []
    for r in rows:
        gross = float(r.get("GROSS_SALES_VALUE_INR") or 0)
        net = float(r.get("NET_SALES_VALUE_INR") or 0)
        disc = float(r.get("DISCOUNTS") or 0) + float(r.get("SCHEME_DISCOUNT") or 0) + float(r.get("CASH_DISCOUNT") or 0)
        ret = float(r.get("RETURN_VALUE_INR") or 0)
        leak = disc + ret + float(r.get("BONUS") or 0) + float(r.get("FDN") or 0)
        gtn_leakage_pct = round((leak / gross * 100) if gross else 0, 2)

        color = "Red" if gtn_leakage_pct > 12.0 else ("Amber" if gtn_leakage_pct > 8.0 else "Grey")

        clean_items.append({
            "dimension_name": r.get("DIMENSION_NAME", "Item"),
            "hq_name": r.get("DIMENSION_NAME", "Item"),
            "city": "N/A",
            "state": "N/A",
            "division": r.get("DIVISION_NAME"),
            "gross_sales_inr": round(gross, 2),
            "net_sales_inr": round(net, 2),
            "net_margin_pct": round((net / gross * 100) if gross else 0, 2),
            "discount_rate_pct": round((disc / gross * 100) if gross else 0, 2),
            "gtn_leakage_pct": gtn_leakage_pct,
            "absolute_leakage_inr": round(leak, 2),
            "color": color,
        })

    clean_items.sort(key=lambda x: -x["absolute_leakage_inr"])
    return jsonify(sanitize_payload({"dimension": dimension, "current_month": month, "division": division, "items": clean_items}))


@app.route("/api/hqs")
def api_hqs():
    """
    HQ-level GTN metrics for Level 2 Decision Tree drill-down and Chart 2.
    Query params: division (optional), month (optional)
    """
    if not _state["hq_rows"]:
        _load_data()

    division = request.args.get("division", "").strip()
    month = request.args.get("month", "").strip() or _state["current_month"]

    hq_results = evaluate_hqs(_state["hq_rows"], month, division if division else None)
    return jsonify(sanitize_payload({
        "current_month": month,
        "division": division,
        "hqs": hq_results
    }))



@app.route("/api/stockists")
def api_stockists():
    """
    Stockist/Partner GTN metrics for Level 3 Decision Tree drill-down.
    Query params: division (optional), hq_code (optional), hq_name (optional), month (optional)
    """
    division = request.args.get("division", "").strip()
    hq_code = request.args.get("hq_code", "").strip()
    hq_name = request.args.get("hq_name", "").strip()
    month = request.args.get("month", "").strip() or _state["current_month"]

    rows = fetch_stockist_data(
        division_name=division if division else None,
        hq_code=hq_code if hq_code else None,
        hq_name=hq_name if hq_name else None,
        cutoff_month=month
    )

    clean_stockists = []
    for r in rows:
        gross = float(r.get("GROSS_SALES_VALUE_INR") or 0)
        net = float(r.get("NET_SALES_VALUE_INR") or 0)
        disc = float(r.get("DISCOUNTS") or 0) + float(r.get("SCHEME_DISCOUNT") or 0) + float(r.get("CASH_DISCOUNT") or 0)
        ret = float(r.get("RETURN_VALUE_INR") or 0)
        leak = disc + ret + float(r.get("BONUS") or 0) + float(r.get("FDN") or 0)

        clean_stockists.append({
            "division": r.get("DIVISION_NAME"),
            "hq_name": r.get("HQ_NAME"),
            "hq_code": r.get("HQ_CODE"),
            "stockist_name": r.get("STOCKIST_NAME"),
            "cutoff": r.get("CUTOFF"),
            "gross_sales_inr": round(gross, 2),
            "net_sales_inr": round(net, 2),
            "net_margin_pct": round((net / gross * 100) if gross else 0, 2),
            "discount_rate_pct": round((disc / gross * 100) if gross else 0, 2),
            "return_rate_pct": round((ret / gross * 100) if gross else 0, 2),
            "absolute_leakage_inr": round(leak, 2),
        })

    clean_stockists.sort(key=lambda x: -x["absolute_leakage_inr"])
    return jsonify(sanitize_payload({
        "current_month": month,
        "division": division,
        "hq_code": hq_code,
        "stockists": clean_stockists
    }))


@app.route("/api/months")
def api_months():
    grain = request.args.get("grain", "month").strip().lower()
    months = fetch_available_months()
    periods = get_periods_for_grain(months, grain)
    return jsonify({"months": periods, "grain": grain})


@app.route("/api/channels")
def api_channels():
    """
    Channel-level discount rate vs net revenue % timeseries for Chart 3.
    Query param: division (optional)
    """
    division = request.args.get("division", "").strip()
    from bigquery_client import fetch_channel_timeseries
    rows = fetch_channel_timeseries(division_name=division if division else None)

    channels_map = {}
    for r in rows:
        ch = r.get("CHANNEL_NAME") or "General Trade"
        cutoff = r.get("CUTOFF")
        gross = float(r.get("GROSS_SALES_VALUE_INR") or 0)
        net = float(r.get("NET_SALES_VALUE_INR") or 0)
        disc = float(r.get("TOTAL_DISCOUNTS") or 0)

        disc_rate = round((disc / gross * 100) if gross else 0, 2)
        net_margin = round((net / gross * 100) if gross else 0, 2)

        if ch not in channels_map:
            channels_map[ch] = []

        channels_map[ch].append({
            "cutoff": cutoff,
            "discount_rate_pct": disc_rate,
            "net_margin_pct": net_margin,
            "gross_sales_inr": gross,
            "net_sales_inr": net
        })

    return jsonify(sanitize_payload({"division": division, "channels": channels_map}))


@app.route("/api/entity_details")
def api_entity_details():
    """
    Detailed Overview Inspector for PMs and TMs to focus on a Division or HQ.
    Returns executive metrics, top stockist breakdown, and lens statuses.
    """
    division = request.args.get("division", "").strip()
    hq_name = request.args.get("hq_name", "").strip()
    month = request.args.get("month", "").strip() or _state["current_month"]

    if not _state["division_results"]:
        _load_data()

    target_div = None
    for d in _state["division_results"]:
        if d["division"].lower() == division.lower():
            target_div = {k: v for k, v in d.items() if k != "raw"}
            break

    hq_breakdown = evaluate_hqs(_state["hq_rows"], month, division)

    return jsonify(sanitize_payload({
        "division": division,
        "hq_name": hq_name,
        "month": month,
        "metrics": target_div,
        "hqs": hq_breakdown[:8],
    }))


@app.route("/api/dashboard")
def api_dashboard():
    """Partner-level dashboard — kept for backward compatibility."""
    if not _state["results"]:
        _load_data()

    clean_results = []
    for r in _state["results"]:
        item = {k: v for k, v in r.items() if k != "raw"}
        item["explanation"] = generate_explanation(r)
        clean_results.append(item)

    return jsonify(sanitize_payload({
        "current_month": _state["current_month"],
        "prev_month":    _state["prev_month"],
        "loaded_at":     _state["loaded_at"],
        "results":       clean_results,
    }))


@app.route("/api/refresh", methods=["POST"])
def api_refresh():
    data = request.json or {}
    curr = data.get("current_month")
    prev = data.get("prev_month")
    _load_data(curr, prev)
    return jsonify({"success": True, "loaded_at": _state["loaded_at"]})


@app.route("/api/ask", methods=["POST"])
def api_ask():
    """
    LLM conversational endpoint — kept for external site integration.
    """
    data = request.json or {}
    question = data.get("question", "").strip()
    partner_name = data.get("partner", "").strip()

    if not question:
        return jsonify({"error": "No question provided"}), 400

    if partner_name:
        context = [r for r in _state["results"] if partner_name.lower() in r["partner"].lower()]
    else:
        context = _state["results"][:15]

    answer = ask_llm(question, context)
    return jsonify({"question": question, "answer": answer})


if __name__ == "__main__":
    print("[INFO] Starting GTN Watchtower Finance Dashboard...")
    _load_data()
    app.run(host="0.0.0.0", port=5000, debug=True)


