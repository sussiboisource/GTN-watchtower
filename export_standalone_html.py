"""
GTN Watchtower - Standalone Single HTML Generator
=================================================
Fetches BigQuery data (or loads cached evaluation) and generates a self-contained
`gtn_watchtower_dashboard.html` file containing all HTML, CSS, JS, and embedded data.

This file can be emailed, shared, or opened in ANY browser without needing Python,
Flask, or BigQuery access running locally!

Run with: python export_standalone_html.py
"""

import os
import sys
import json
from datetime import datetime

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
    fetch_brand_data,
    fetch_sku_data,
    fetch_channel_partner_data,
    fetch_channel_timeseries,
)
from lens_engine import evaluate_all, evaluate_divisions, evaluate_hqs, get_periods_for_grain
from anonymizer import sanitize_payload


def generate_standalone_html(output_filename="gtn_watchtower_dashboard.html"):
    print("[1/4] Fetching data from BigQuery...")

    available_months = fetch_available_months()
    if not available_months:
        print("[ERROR] No cutoff months returned from BigQuery.")
        sys.exit(1)

    sorted_months = sorted(available_months, reverse=True)
    current_month = sorted_months[0]
    prev_month = sorted_months[1] if len(sorted_months) > 1 else sorted_months[0]

    print(f"      Current Month: {current_month} | Baseline Month: {prev_month}")

    rows = fetch_data()
    division_rows = fetch_division_data()
    hq_rows = fetch_hq_data()
    brand_rows = fetch_brand_data(cutoff_month=current_month)
    sku_rows = fetch_sku_data(cutoff_month=current_month)
    partner_rows = fetch_channel_partner_data(cutoff_month=current_month)
    stockist_rows = fetch_stockist_data(cutoff_month=current_month)
    channel_ts_rows = fetch_channel_timeseries()

    print("[2/4] Evaluating GTN Lenses & Dimension Metrics...")

    division_results = evaluate_divisions(division_rows, current_month, prev_month)
    clean_div_results = [{k: v for k, v in r.items() if k != "raw"} for r in division_results]

    hq_items = evaluate_hqs(hq_rows, current_month)

    # Process brand items
    brand_items = []
    for r in brand_rows:
        gross = float(r.get("GROSS_SALES_VALUE_INR") or 0)
        net = float(r.get("NET_SALES_VALUE_INR") or 0)
        disc = float(r.get("DISCOUNTS") or 0) + float(r.get("SCHEME_DISCOUNT") or 0) + float(r.get("CASH_DISCOUNT") or 0)
        ret = float(r.get("RETURN_VALUE_INR") or 0)
        leak = disc + ret + float(r.get("BONUS") or 0) + float(r.get("FDN") or 0)
        gtn_leakage_pct = round((leak / gross * 100) if gross else 0, 2)
        color = "Red" if gtn_leakage_pct > 12.0 else ("Amber" if gtn_leakage_pct > 8.0 else "Grey")
        brand_items.append({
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
    brand_items.sort(key=lambda x: -x["absolute_leakage_inr"])

    # Process SKU items
    sku_items = []
    for r in sku_rows:
        gross = float(r.get("GROSS_SALES_VALUE_INR") or 0)
        net = float(r.get("NET_SALES_VALUE_INR") or 0)
        disc = float(r.get("DISCOUNTS") or 0) + float(r.get("SCHEME_DISCOUNT") or 0) + float(r.get("CASH_DISCOUNT") or 0)
        ret = float(r.get("RETURN_VALUE_INR") or 0)
        leak = disc + ret + float(r.get("BONUS") or 0) + float(r.get("FDN") or 0)
        gtn_leakage_pct = round((leak / gross * 100) if gross else 0, 2)
        color = "Red" if gtn_leakage_pct > 12.0 else ("Amber" if gtn_leakage_pct > 8.0 else "Grey")
        sku_items.append({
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
    sku_items.sort(key=lambda x: -x["absolute_leakage_inr"])

    # Process Partner items
    partner_items = []
    for r in partner_rows:
        gross = float(r.get("GROSS_SALES_VALUE_INR") or 0)
        net = float(r.get("NET_SALES_VALUE_INR") or 0)
        disc = float(r.get("DISCOUNTS") or 0) + float(r.get("SCHEME_DISCOUNT") or 0) + float(r.get("CASH_DISCOUNT") or 0)
        ret = float(r.get("RETURN_VALUE_INR") or 0)
        leak = disc + ret + float(r.get("BONUS") or 0) + float(r.get("FDN") or 0)
        gtn_leakage_pct = round((leak / gross * 100) if gross else 0, 2)
        color = "Red" if gtn_leakage_pct > 12.0 else ("Amber" if gtn_leakage_pct > 8.0 else "Grey")
        partner_items.append({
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
    partner_items.sort(key=lambda x: -x["absolute_leakage_inr"])

    # Process stockist items
    clean_stockists = []
    for r in stockist_rows:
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

    # Process channel timeseries
    channels_map = {}
    for r in channel_ts_rows:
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

    red_count   = sum(1 for r in clean_div_results if r["color"] == "Red")
    amber_count = sum(1 for r in clean_div_results if r["color"] == "Amber")
    grey_count  = sum(1 for r in clean_div_results if r["color"] == "Grey")
    total_leakage = sum(r["absolute_leakage_inr"] for r in clean_div_results)
    avg_margin = (
        sum(r["net_margin_pct"] for r in clean_div_results) / len(clean_div_results)
        if clean_div_results else 0
    )

    status_payload = {
        "loaded_at":         datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "current_month":     current_month,
        "prev_month":        prev_month,
        "total_rows":        len(rows),
        "total_divisions":   len(clean_div_results),
        "red_count":         red_count,
        "amber_count":       amber_count,
        "grey_count":        grey_count,
        "total_leakage_inr": total_leakage,
        "avg_net_margin_pct": round(avg_margin, 4),
        "error":             None,
    }

    standalone_data = {
        "status": status_payload,
        "divisions": clean_div_results,
        "hqs": hq_items,
        "brands": brand_items,
        "skus": sku_items,
        "partners": partner_items,
        "stockists": clean_stockists,
        "available_months": sorted_months,
        "grain_periods": {
            "month": sorted_months,
            "quarter": get_periods_for_grain(sorted_months, "quarter"),
            "year": get_periods_for_grain(sorted_months, "year"),
        },
        "channels": channels_map,
    }

    sanitized_standalone_data = sanitize_payload(standalone_data)

    print("[3/4] Bundling HTML, CSS, and JS into single standalone HTML file...")

    base_dir = os.path.dirname(os.path.abspath(__file__))
    html_path = os.path.join(base_dir, "templates", "dashboard.html")
    css_path  = os.path.join(base_dir, "static", "style.css")
    js_path   = os.path.join(base_dir, "static", "app.js")

    with open(html_path, "r", encoding="utf-8") as f:
        html_content = f.read()

    with open(css_path, "r", encoding="utf-8") as f:
        css_content = f.read()

    with open(js_path, "r", encoding="utf-8") as f:
        js_content = f.read()

    # Replace CDN vendor script tags with inlined JS code for 100% offline self-contained dashboard
    chart_js_url = "https://cdn.jsdelivr.net/npm/chart.js@4.4.4/dist/chart.umd.min.js"
    hammer_js_url = "https://cdn.jsdelivr.net/npm/hammerjs@2.0.8/hammer.min.js"
    zoom_js_url = "https://cdn.jsdelivr.net/npm/chartjs-plugin-zoom@2.0.1/dist/chartjs-plugin-zoom.min.js"

    try:
        import urllib.request
        def get_script_content(url):
            req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
            with urllib.request.urlopen(req, timeout=8) as r:
                return r.read().decode('utf-8')

        print("      Inlining Chart.js and Zoom plugin libraries into HTML bundle...")
        cj_code = get_script_content(chart_js_url)
        hj_code = get_script_content(hammer_js_url)
        zj_code = get_script_content(zoom_js_url)

        cdn_tags = '<script src="https://cdn.jsdelivr.net/npm/chart.js@4.4.4/dist/chart.umd.min.js"></script>\n  <script src="https://cdn.jsdelivr.net/npm/hammerjs@2.0.8/hammer.min.js"></script>\n  <script src="https://cdn.jsdelivr.net/npm/chartjs-plugin-zoom@2.0.1/dist/chartjs-plugin-zoom.min.js"></script>'
        inline_vendor = f"<script>\n{cj_code}\n</script>\n<script>\n{hj_code}\n</script>\n<script>\n{zj_code}\n</script>"
        if cdn_tags in html_content:
            html_content = html_content.replace(cdn_tags, inline_vendor)
    except Exception as err:
        print(f"      Warning: Could not inline CDN scripts: {err}")

    # Replace external CSS link with inline <style>
    css_link_tag = '<link rel="stylesheet" href="{{ url_for(\'static\', filename=\'style.css\') }}">'
    if css_link_tag in html_content:
        html_content = html_content.replace(css_link_tag, f"<style>\n{css_content}\n</style>")

    # Replace app.js script tag with embedded STANDALONE_DATA + app.js
    js_script_tag = '<script src="{{ url_for(\'static\', filename=\'app.js\') }}"></script>'

    embedded_js = f"""
  <script>
    window.STANDALONE_MODE = true;
    window.STANDALONE_DATA = {json.dumps(sanitized_standalone_data, indent=2)};
  </script>
  <script>
    {js_content}
  </script>
"""

    if js_script_tag in html_content:
        html_content = html_content.replace(js_script_tag, embedded_js)
    else:
        html_content = html_content.replace("</body>", f"{embedded_js}\n</body>")

    output_path = os.path.join(base_dir, output_filename)
    with open(output_path, "w", encoding="utf-8") as f:
        f.write(html_content)

    file_size_mb = os.path.getsize(output_path) / (1024 * 1024)
    print(f"[4/4] SUCCESS! Standalone HTML generated at:")
    print(f"      -> {output_path} ({file_size_mb:.2f} MB)")
    print("      Double-click this HTML file in Windows Explorer to open and view the full interactive dashboard offline!")


if __name__ == "__main__":
    generate_standalone_html()
