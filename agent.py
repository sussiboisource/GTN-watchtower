"""
GTN Watchtower - Interactive CLI Agent
========================================
Run with: python agent.py

On startup:
  1. Loads .env (if present)
  2. Connects to BigQuery via Application Default Credentials
  3. Fetches the latest two periods of data
  4. Evaluates all 4 GTN lenses for every CHANNEL_PARTNER
  5. Starts interactive CLI — Python handles all filtering/sorting,
     LLM handles conversational Q&A (only if API key is present)
"""

import os
import sys
import json
import textwrap
from datetime import datetime

# ── Load .env if present ───────────────────────────────────────────────────
try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass   # dotenv not required; env vars can be set manually

# ── Project imports ────────────────────────────────────────────────────────
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from bigquery_client import fetch_data, fetch_available_months, fetch_available_partners
from lens_engine import evaluate_all, aggregate_by_partner_month, derive_gross_sales
from explainer import generate_explanation, generate_all_explanations
from llm import ask_llm, LLM_AVAILABLE

try:
    from tabulate import tabulate
    TABULATE_AVAILABLE = True
except ImportError:
    TABULATE_AVAILABLE = False

try:
    from colorama import init as colorama_init, Fore, Style
    colorama_init(autoreset=True)
    COLOR_AVAILABLE = True
except ImportError:
    COLOR_AVAILABLE = False

# ── State ──────────────────────────────────────────────────────────────────
_state = {
    "rows": [],           # raw rows from BigQuery
    "results": [],        # evaluated lens results (list of dicts)
    "current_month": "",
    "prev_month": "",
    "loaded_at": None,
}


# ════════════════════════════════════════════════════════════════════════════
# DISPLAY HELPERS
# ════════════════════════════════════════════════════════════════════════════

def _color(text: str, color_name: str) -> str:
    if not COLOR_AVAILABLE:
        return text
    c = {
        "red": Fore.RED, "green": Fore.GREEN, "yellow": Fore.YELLOW,
        "cyan": Fore.CYAN, "white": Fore.WHITE, "magenta": Fore.MAGENTA,
    }.get(color_name.lower(), "")
    return f"{c}{text}{Style.RESET_ALL}"


def _status_color(color: str) -> str:
    mapping = {"Red": "red", "Amber": "yellow", "Grey": "white"}
    return _color(f"● {color}", mapping.get(color, "white"))


def _print_banner():
    print(_color("""
╔══════════════════════════════════════════════════════════════════╗
║          GTN WATCHTOWER — GGINDIA  │  Live BigQuery Edition      ║
╚══════════════════════════════════════════════════════════════════╝
""", "cyan"))


def _print_help():
    print(_color("""
Commands:
─────────────────────────────────────────────────────────────────
  dashboard              Show full Red/Amber/Grey ranked table
  top <N>                Top N partners by leakage (default: 10)
  red                    Show only Red-flagged partners
  amber                  Show only Amber-flagged partners
  grey                   Show only Grey (stable) partners
  explain <PARTNER>      Full lens-by-lens explanation for a partner
  explain all            Full explanations for ALL partners
  partner <NAME>         Show raw metrics for a specific partner
  months                 List all available CUTOFF months
  partners               List all available partner names
  refresh [month] [prev] Re-fetch data (optionally specify months)
  json                   Dump current results as JSON
  why <PARTNER>          Ask LLM why a partner is flagged (if enabled)
  ask <question>         Ask LLM a free-form question (if enabled)
  status                 Show loaded data summary
  help                   Show this help message
  quit / exit            Exit the Watchtower
─────────────────────────────────────────────────────────────────
""", "cyan"))


# ════════════════════════════════════════════════════════════════════════════
# CORE TABLE DISPLAY
# ════════════════════════════════════════════════════════════════════════════

def _build_table_rows(results: list[dict], limit: int = None) -> list[list]:
    rows = []
    for i, r in enumerate(results[:limit] if limit else results, 1):
        status = _status_color(r["color"])
        anomaly = "⚡" if r.get("anomaly_flag") else ""
        rows.append([
            i,
            r["partner"][:35],
            status,
            r["act_count"],
            f"₹{r['absolute_leakage_inr']:>14,.0f}",
            f"{r['relative_severity_pct']:>6.2f}%",
            anomaly,
        ])
    return rows


_TABLE_HEADERS = ["#", "CHANNEL PARTNER", "STATUS", "ACT", "LEAKAGE (₹)", "SEVERITY %", "⚡"]


def _show_table(results: list[dict], limit: int = None, title: str = ""):
    if not results:
        print("[INFO] No results to display.")
        return
    if title:
        print(_color(f"\n  ─── {title} ───", "cyan"))
    rows = _build_table_rows(results, limit)
    if TABULATE_AVAILABLE:
        print(tabulate(rows, headers=_TABLE_HEADERS, tablefmt="rounded_outline"))
    else:
        print("  " + " | ".join(_TABLE_HEADERS))
        print("  " + "-" * 80)
        for r in rows:
            print("  " + " | ".join(str(x) for x in r))
    print(f"\n  Period: {_state['current_month']} vs {_state['prev_month']}  │  "
          f"Total partners: {len(results)}  │  "
          f"Loaded: {_state['loaded_at']}")


# ════════════════════════════════════════════════════════════════════════════
# DATA LOADING
# ════════════════════════════════════════════════════════════════════════════

def _load(current_month: str, prev_month: str):
    print(f"\n  Loading data for {current_month} (current) vs {prev_month} (previous)...")
    rows = fetch_data()
    if not rows:
        print("[WARN] No data returned. Check GCP connection and table access.")
        return

    _state["rows"] = rows
    _state["current_month"] = current_month
    _state["prev_month"] = prev_month
    _state["loaded_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    _state["results"] = evaluate_all(rows, current_month, prev_month)
    print(f"[OK] Evaluated {len(_state['results'])} channel partners.")


def _auto_pick_months(available: list[str]) -> tuple[str, str]:
    """Pick the two most recent months from available CUTOFF values."""
    if not available:
        return "", ""
    sorted_months = sorted(available, reverse=True)
    current = sorted_months[0]
    prev = sorted_months[1] if len(sorted_months) > 1 else sorted_months[0]
    return current, prev


# ════════════════════════════════════════════════════════════════════════════
# COMMAND HANDLERS
# ════════════════════════════════════════════════════════════════════════════

def _cmd_dashboard():
    _show_table(_state["results"], title="GTN Watchtower — Full Dashboard")


def _cmd_top(n: int = 10):
    _show_table(_state["results"], limit=n, title=f"Top {n} Partners by Leakage")


def _cmd_filter_color(color: str):
    filtered = [r for r in _state["results"] if r["color"] == color]
    _show_table(filtered, title=f"{color} Flagged Partners")


def _cmd_explain(partner_name: str):
    if partner_name.lower() == "all":
        print(generate_all_explanations(_state["results"]))
        return

    # Case-insensitive partial match
    matches = [
        r for r in _state["results"]
        if partner_name.lower() in r["partner"].lower()
    ]
    if not matches:
        print(f"[ERROR] No partner found matching '{partner_name}'.")
        return
    for r in matches:
        print(generate_explanation(r))


def _cmd_partner(name: str):
    matches = [r for r in _state["results"] if name.lower() in r["partner"].lower()]
    if not matches:
        print(f"[ERROR] No partner found matching '{name}'.")
        return
    for r in matches:
        print(f"\n  Partner     : {r['partner']}")
        print(f"  Period      : {r['cutoff']}")
        print(f"  Status      : {_status_color(r['color'])}")
        print(f"  Gross Sales : ₹{r['gross_sales_inr']:,.2f}")
        print(f"  Net Sales   : ₹{r['net_sales_inr']:,.2f}")
        print(f"  Leakage     : ₹{r['absolute_leakage_inr']:,.2f} ({r['relative_severity_pct']:.2f}%)")
        print(f"  Anomaly     : {'YES ⚡' if r['anomaly_flag'] else 'No'}")
        print(f"\n  Lens Results:")
        for k, v in r["lenses"].items():
            sup = " [SUPPRESSED]" if v.get("suppressed") else ""
            print(f"    {k:<45}: {v['status']:<5} ({v['value']:+.2f}%){sup}")


def _cmd_json():
    output = []
    for r in _state["results"]:
        row_copy = {k: v for k, v in r.items() if k != "raw"}
        output.append(row_copy)
    print(json.dumps(output, indent=2, default=str))


def _cmd_status():
    print(f"\n  Data loaded   : {_state['loaded_at'] or 'Not loaded'}")
    print(f"  Current month : {_state['current_month'] or '—'}")
    print(f"  Prev month    : {_state['prev_month'] or '—'}")
    print(f"  Total rows    : {len(_state['rows']):,}")
    print(f"  Partners eval : {len(_state['results'])}")
    print(f"  LLM enabled   : {'Yes (' + os.environ.get('LLM_PROVIDER','?') + ')' if LLM_AVAILABLE else 'No (running deterministic)'}")
    red = sum(1 for r in _state["results"] if r["color"] == "Red")
    amb = sum(1 for r in _state["results"] if r["color"] == "Amber")
    grey = sum(1 for r in _state["results"] if r["color"] == "Grey")
    print(f"\n  Red: {red}  │  Amber: {amb}  │  Grey: {grey}")


def _cmd_why(partner_name: str):
    matches = [r for r in _state["results"] if partner_name.lower() in r["partner"].lower()]
    if not matches:
        print(f"[ERROR] No partner found matching '{partner_name}'.")
        return
    r = matches[0]
    # Always show the deterministic explanation first
    print(generate_explanation(r))
    # If LLM available, also ask it
    if LLM_AVAILABLE:
        print(_color("\n  ── LLM Analysis ──", "magenta"))
        q = f"Why is {r['partner']} flagged {r['color']}? Explain in business terms."
        print(ask_llm(q, [r]))


def _cmd_ask(question: str):
    if not question.strip():
        print("[ERROR] Please provide a question.")
        return
    # Send top 20 results as context
    context = _state["results"][:20]
    if not LLM_AVAILABLE:
        print("[INFO] LLM not configured. Showing deterministic dashboard instead.")
        _show_table(context, title="Closest matching data")
        return
    print(_color("\n  ── LLM Answer ──", "magenta"))
    print(ask_llm(question, context))


def _cmd_refresh(parts: list[str]):
    available = fetch_available_months()
    if len(parts) >= 3:
        current_month, prev_month = parts[1], parts[2]
    elif len(parts) == 2:
        current_month = parts[1]
        prev_month = sorted(available, reverse=True)[1] if len(available) > 1 else current_month
    else:
        current_month, prev_month = _auto_pick_months(available)
    _load(current_month, prev_month)


# ════════════════════════════════════════════════════════════════════════════
# MAIN CLI LOOP
# ════════════════════════════════════════════════════════════════════════════

def main():
    _print_banner()

    # ── Initial data load ──────────────────────────────────────────────────
    print("  Connecting to BigQuery and fetching latest data...\n")
    available = fetch_available_months()

    if not available:
        print("[WARN] Could not fetch available months. "
              "Type 'refresh YYYY-MM YYYY-MM' to specify months manually.")
        current_month, prev_month = "", ""
    else:
        current_month, prev_month = _auto_pick_months(available)
        _load(current_month, prev_month)

    if _state["results"]:
        _cmd_dashboard()

    _print_help()

    # ── Interactive loop ───────────────────────────────────────────────────
    while True:
        try:
            raw = input(_color("\n  Watchtower > ", "cyan")).strip()
        except (EOFError, KeyboardInterrupt):
            print("\n  Goodbye.")
            break

        if not raw:
            continue

        parts = raw.split()
        cmd = parts[0].lower()

        if cmd in ("quit", "exit", "q"):
            print("  Goodbye.")
            break

        elif cmd == "help":
            _print_help()

        elif cmd == "dashboard":
            _cmd_dashboard()

        elif cmd == "top":
            n = int(parts[1]) if len(parts) > 1 and parts[1].isdigit() else 10
            _cmd_top(n)

        elif cmd == "red":
            _cmd_filter_color("Red")

        elif cmd == "amber":
            _cmd_filter_color("Amber")

        elif cmd == "grey":
            _cmd_filter_color("Grey")

        elif cmd == "explain":
            if len(parts) < 2:
                print("  Usage: explain <PARTNER NAME>  or  explain all")
            else:
                _cmd_explain(" ".join(parts[1:]))

        elif cmd == "partner":
            if len(parts) < 2:
                print("  Usage: partner <NAME>")
            else:
                _cmd_partner(" ".join(parts[1:]))

        elif cmd == "months":
            months = fetch_available_months()
            print("  Available CUTOFF months:", ", ".join(months) if months else "None")

        elif cmd == "partners":
            names = fetch_available_partners()
            print(f"  {len(names)} partners available:")
            for n in names:
                print(f"    {n}")

        elif cmd == "json":
            _cmd_json()

        elif cmd == "status":
            _cmd_status()

        elif cmd == "refresh":
            _cmd_refresh(parts)

        elif cmd == "why":
            if len(parts) < 2:
                print("  Usage: why <PARTNER NAME>")
            else:
                _cmd_why(" ".join(parts[1:]))

        elif cmd == "ask":
            _cmd_ask(" ".join(parts[1:]))

        else:
            print(f"  Unknown command '{cmd}'. Type 'help' for available commands.")


if __name__ == "__main__":
    main()
