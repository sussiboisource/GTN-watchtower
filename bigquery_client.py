"""
GTN Watchtower - BigQuery Client
==================================
Live BigQuery SDK connection. Fetches data directly from GCP into
in-memory Python dictionaries. No JSON files are written to disk.

Authentication is handled by Application Default Credentials (ADC):
  - On work laptop: run `gcloud auth application-default login`
  - Or set GOOGLE_APPLICATION_CREDENTIALS env var to a service account key path.
"""

import os
import sys
from datetime import datetime

try:
    from google.cloud import bigquery
    # pyrefly: ignore [missing-import]
    from google.api_core.exceptions import GoogleAPIError
except ImportError:
    print(
        "\n[ERROR] google-cloud-bigquery is not installed.\n"
        "  Run: pip install -r requirements.txt\n"
    )
    sys.exit(1)

# ---------------------------------------------------------------------------
# Load config from params.py
# ---------------------------------------------------------------------------
sys.path.insert(0, os.path.dirname(__file__))
from config.params import GCP_CONFIG, IN_MEMORY_PIPELINE_CONFIG

# ---------------------------------------------------------------------------
# Client initialisation
# ---------------------------------------------------------------------------
_client: bigquery.Client | None = None


def get_client() -> bigquery.Client:
    """Return a cached BigQuery client, creating it on first call."""
    global _client
    if _client is None:
        project = os.environ.get("GCP_PROJECT_ID", GCP_CONFIG["project_id"])
        try:
            _client = bigquery.Client(project=project)
            print(f"[OK] Connected to BigQuery project: {project}")
        except Exception as exc:
            print(
                f"\n[ERROR] Could not connect to BigQuery: {exc}\n"
                "  Make sure you have run:\n"
                "    gcloud auth application-default login\n"
                "  Or set GOOGLE_APPLICATION_CREDENTIALS in your .env file.\n"
            )
            sys.exit(1)
    return _client


# ---------------------------------------------------------------------------
# Core fetch function
# ---------------------------------------------------------------------------
def fetch_data(
    partner: str | None = None,
    month: str | None = None,
    cutoff_from: str | None = None,
    cutoff_to: str | None = None,
    limit: int | None = None,
) -> list[dict]:
    """
    Fetch sales data from BigQuery into a list of Python dicts (in-memory).
    """
    fact_table = GCP_CONFIG["source_table"]
    partner_table = GCP_CONFIG["dim_partner_table"]
    bu_filter = GCP_CONFIG["default_bu_filter"]

    where_clauses = [bu_filter]

    if partner:
        safe_partner = partner.replace("'", "''")
        where_clauses.append(f"cp.CHANNEL_PARTNER = '{safe_partner}'")

    if month:
        safe_month = month.replace("'", "''")
        where_clauses.append(f"FORMAT_DATE('%Y-%m', f.ORDER_DATE) = '{safe_month}'")
    elif cutoff_from and cutoff_to:
        where_clauses.append(f"FORMAT_DATE('%Y-%m', f.ORDER_DATE) BETWEEN '{cutoff_from}' AND '{cutoff_to}'")
    elif cutoff_from:
        where_clauses.append(f"FORMAT_DATE('%Y-%m', f.ORDER_DATE) >= '{cutoff_from}'")
    elif cutoff_to:
        where_clauses.append(f"FORMAT_DATE('%Y-%m', f.ORDER_DATE) <= '{cutoff_to}'")

    where_sql = " AND ".join(where_clauses)
    limit_sql = f"LIMIT {limit}" if limit else ""

    query = f"""
        SELECT
            COALESCE(cp.CHANNEL_PARTNER, f.PARTNER_ID) AS CHANNEL_PARTNER,
            f.BU AS DIVISION_NAME,
            f.BU,
            FORMAT_DATE('%Y-%m', f.ORDER_DATE) AS CUTOFF,
            SUM(f.PTS) AS PTS,
            SUM(f.BONUS) AS BONUS,
            SUM(f.FDN) AS FDN,
            SUM(f.DISCOUNTS) AS DISCOUNTS,
            SUM(f.SCHEME_DISCOUNT) AS SCHEME_DISCOUNT,
            SUM(f.CASH_DISCOUNT) AS CASH_DISCOUNT,
            SUM(f.RETURN_VALUE_INR) AS RETURN_VALUE_INR,
            SUM(f.GROSS_SALES_VALUE_INR) AS GROSS_SALES_VALUE_INR,
            SUM(f.NET_SALES_VALUE_INR) AS NET_SALES_VALUE_INR
        FROM
            {fact_table} f
        LEFT JOIN
            {partner_table} cp ON f.PARTNER_ID = cp.PARTNER_ID
        WHERE
            {where_sql}
        GROUP BY
            CHANNEL_PARTNER, f.BU, CUTOFF
        {limit_sql}
    """

    client = get_client()
    print(f"[{datetime.now().strftime('%H:%M:%S')}] Fetching aggregated GTN data from BigQuery...")
    try:
        rows = client.query(query).result()
        data = [dict(row.items()) for row in rows]
        print(f"[OK] Loaded {len(data):,} aggregated rows from BigQuery.")
        return data
    except GoogleAPIError as exc:
        print(f"\n[ERROR] BigQuery query failed: {exc}\n")
        return []


# ---------------------------------------------------------------------------
# Convenience helpers
# ---------------------------------------------------------------------------
def fetch_available_months() -> list[str]:
    """Return sorted list of all available CUTOFF month values (YYYY-MM)."""
    fact_table = GCP_CONFIG["source_table"]
    bu_filter = GCP_CONFIG["default_bu_filter"]
    query = f"""
        SELECT DISTINCT FORMAT_DATE('%Y-%m', ORDER_DATE) AS CUTOFF
        FROM {fact_table}
        WHERE {bu_filter}
        ORDER BY CUTOFF
    """
    client = get_client()
    try:
        rows = client.query(query).result()
        return [str(row["CUTOFF"]) for row in rows if row["CUTOFF"]]
    except GoogleAPIError as exc:
        print(f"[ERROR] Could not fetch available months: {exc}")
        return []


def fetch_division_data(
    cutoff_from: str | None = None,
    cutoff_to: str | None = None,
) -> list[dict]:
    """
    Fetch sales data aggregated by Division (BU) × CUTOFF month.

    Returns ALL months in range (default: all available), one row per
    (division, month). Used for time-series trend charts on the dashboard.
    """
    fact_table = GCP_CONFIG["source_table"]
    bu_filter = GCP_CONFIG["default_bu_filter"]

    where_clauses = [bu_filter]

    if cutoff_from and cutoff_to:
        where_clauses.append(
            f"FORMAT_DATE('%Y-%m', f.ORDER_DATE) BETWEEN '{cutoff_from}' AND '{cutoff_to}'"
        )
    elif cutoff_from:
        where_clauses.append(
            f"FORMAT_DATE('%Y-%m', f.ORDER_DATE) >= '{cutoff_from}'"
        )
    elif cutoff_to:
        where_clauses.append(
            f"FORMAT_DATE('%Y-%m', f.ORDER_DATE) <= '{cutoff_to}'"
        )

    where_sql = " AND ".join(where_clauses)

    query = f"""
        SELECT
            f.BU                                          AS DIVISION_NAME,
            FORMAT_DATE('%Y-%m', f.ORDER_DATE)            AS CUTOFF,
            SUM(f.PTS)                                    AS PTS,
            SUM(f.BONUS)                                  AS BONUS,
            SUM(f.FDN)                                    AS FDN,
            SUM(f.DISCOUNTS)                              AS DISCOUNTS,
            SUM(f.SCHEME_DISCOUNT)                        AS SCHEME_DISCOUNT,
            SUM(f.CASH_DISCOUNT)                          AS CASH_DISCOUNT,
            SUM(f.RETURN_VALUE_INR)                       AS RETURN_VALUE_INR,
            SUM(f.GROSS_SALES_VALUE_INR)                  AS GROSS_SALES_VALUE_INR,
            SUM(f.NET_SALES_VALUE_INR)                    AS NET_SALES_VALUE_INR
        FROM
            {fact_table} f
        WHERE
            {where_sql}
        GROUP BY
            f.BU, CUTOFF
        ORDER BY
            f.BU, CUTOFF
    """

    client = get_client()
    print(f"[{datetime.now().strftime('%H:%M:%S')}] Fetching division-level GTN data from BigQuery...")
    try:
        rows = client.query(query).result()
        data = [dict(row.items()) for row in rows]
        print(f"[OK] Loaded {len(data):,} division-month rows from BigQuery.")
        return data
    except GoogleAPIError as exc:
        print(f"\n[ERROR] BigQuery division query failed: {exc}\n")
        return []


def fetch_hq_data(
    cutoff_from: str | None = None,
    cutoff_to: str | None = None,
) -> list[dict]:
    """
    Fetch sales data aggregated by Division (BU) × HQ × CUTOFF month.
    Joins dim_hq table to include HQ_NAME, CITY, STATE, REGION.
    """
    fact_table = GCP_CONFIG["source_table"]
    hq_table = GCP_CONFIG["dim_hq_table"]
    bu_filter = GCP_CONFIG["default_bu_filter"]

    where_clauses = [bu_filter]

    if cutoff_from and cutoff_to:
        where_clauses.append(
            f"FORMAT_DATE('%Y-%m', f.ORDER_DATE) BETWEEN '{cutoff_from}' AND '{cutoff_to}'"
        )
    elif cutoff_from:
        where_clauses.append(
            f"FORMAT_DATE('%Y-%m', f.ORDER_DATE) >= '{cutoff_from}'"
        )
    elif cutoff_to:
        where_clauses.append(
            f"FORMAT_DATE('%Y-%m', f.ORDER_DATE) <= '{cutoff_to}'"
        )

    where_sql = " AND ".join(where_clauses)

    query = f"""
        SELECT
            f.BU                                          AS DIVISION_NAME,
            COALESCE(hq.string_field_1, f.HQ_CODE)       AS HQ_NAME,
            f.HQ_CODE,
            COALESCE(hq.string_field_2, 'N/A')            AS CITY,
            COALESCE(hq.string_field_3, 'N/A')            AS STATE,
            COALESCE(hq.string_field_4, 'N/A')            AS REGION,
            FORMAT_DATE('%Y-%m', f.ORDER_DATE)            AS CUTOFF,
            SUM(f.PTS)                                    AS PTS,
            SUM(f.BONUS)                                  AS BONUS,
            SUM(f.FDN)                                    AS FDN,
            SUM(f.DISCOUNTS)                              AS DISCOUNTS,
            SUM(f.SCHEME_DISCOUNT)                        AS SCHEME_DISCOUNT,
            SUM(f.CASH_DISCOUNT)                          AS CASH_DISCOUNT,
            SUM(f.RETURN_VALUE_INR)                       AS RETURN_VALUE_INR,
            SUM(f.GROSS_SALES_VALUE_INR)                  AS GROSS_SALES_VALUE_INR,
            SUM(f.NET_SALES_VALUE_INR)                    AS NET_SALES_VALUE_INR
        FROM
            {fact_table} f
        LEFT JOIN
            {hq_table} hq ON f.HQ_CODE = hq.string_field_0
        WHERE
            {where_sql}
        GROUP BY
            f.BU, HQ_NAME, f.HQ_CODE, CITY, STATE, REGION, CUTOFF
        ORDER BY
            f.BU, HQ_NAME, CUTOFF
    """

    client = get_client()
    print(f"[{datetime.now().strftime('%H:%M:%S')}] Fetching HQ-level GTN data from BigQuery...")
    try:
        rows = client.query(query).result()
        data = [dict(row.items()) for row in rows]
        print(f"[OK] Loaded {len(data):,} HQ-month rows from BigQuery.")
        return data
    except GoogleAPIError as exc:
        print(f"\n[ERROR] BigQuery HQ query failed: {exc}\n")
        return []


def fetch_stockist_data(
    division_name: str | None = None,
    hq_code: str | None = None,
    hq_name: str | None = None,
    cutoff_month: str | None = None,
) -> list[dict]:
    """
    Fetch sales data aggregated by Division × HQ × Channel Partner (Stockist) × CUTOFF month.
    Supports flexible matching by HQ code or HQ display name.
    """
    import re
    fact_table = GCP_CONFIG["source_table"]
    partner_table = GCP_CONFIG["dim_partner_table"]
    hq_table = GCP_CONFIG["dim_hq_table"]
    bu_filter = GCP_CONFIG["default_bu_filter"]

    where_clauses = [bu_filter]

    if division_name:
        safe_div = division_name.replace("'", "''")
        where_clauses.append(f"f.BU = '{safe_div}'")

    if hq_code or hq_name:
        hq_conds = []
        if hq_code:
            safe_hq = hq_code.replace("'", "''")
            hq_conds.append(f"f.HQ_CODE = '{safe_hq}'")
            digits = re.sub(r"\D", "", safe_hq)
            if digits:
                num = int(digits)
                hq_conds.append(f"f.HQ_CODE LIKE '%{num}'")
        if hq_name:
            safe_name = hq_name.replace("'", "''").strip()
            hq_conds.append(f"hq.string_field_1 = '{safe_name}'")
            hq_conds.append(f"hq.string_field_1 LIKE '%{safe_name}%'")
        where_clauses.append(f"({' OR '.join(hq_conds)})")

    if cutoff_month:
        safe_m = cutoff_month.replace("'", "''")
        where_clauses.append(f"FORMAT_DATE('%Y-%m', f.ORDER_DATE) = '{safe_m}'")

    where_sql = " AND ".join(where_clauses)

    query = f"""
        SELECT
            f.BU                                          AS DIVISION_NAME,
            COALESCE(hq.string_field_1, f.HQ_CODE)       AS HQ_NAME,
            f.HQ_CODE,
            COALESCE(cp.CHANNEL_PARTNER, f.PARTNER_ID)    AS STOCKIST_NAME,
            f.PARTNER_ID,
            FORMAT_DATE('%Y-%m', f.ORDER_DATE)            AS CUTOFF,
            SUM(f.PTS)                                    AS PTS,
            SUM(f.BONUS)                                  AS BONUS,
            SUM(f.FDN)                                    AS FDN,
            SUM(f.DISCOUNTS)                              AS DISCOUNTS,
            SUM(f.SCHEME_DISCOUNT)                        AS SCHEME_DISCOUNT,
            SUM(f.CASH_DISCOUNT)                          AS CASH_DISCOUNT,
            SUM(f.RETURN_VALUE_INR)                       AS RETURN_VALUE_INR,
            SUM(f.GROSS_SALES_VALUE_INR)                  AS GROSS_SALES_VALUE_INR,
            SUM(f.NET_SALES_VALUE_INR)                    AS NET_SALES_VALUE_INR
        FROM
            {fact_table} f
        LEFT JOIN
            {partner_table} cp ON f.PARTNER_ID = cp.PARTNER_ID
        LEFT JOIN
            {hq_table} hq ON f.HQ_CODE = hq.string_field_0
        WHERE
            {where_sql}
        GROUP BY
            f.BU, HQ_NAME, f.HQ_CODE, STOCKIST_NAME, f.PARTNER_ID, CUTOFF
        ORDER BY
            f.BU, HQ_NAME, STOCKIST_NAME, CUTOFF
    """

    client = get_client()
    print(f"[{datetime.now().strftime('%H:%M:%S')}] Fetching Stockist-level GTN data from BigQuery...")
    try:
        rows = client.query(query).result()
        data = [dict(row.items()) for row in rows]
        print(f"[OK] Loaded {len(data):,} Stockist rows from BigQuery.")
        return data
    except GoogleAPIError as exc:
        print(f"\n[ERROR] BigQuery Stockist query failed: {exc}\n")
        return []


def fetch_available_partners() -> list[str]:
    """Return sorted list of all CHANNEL_PARTNER names."""
    fact_table = GCP_CONFIG["source_table"]
    partner_table = GCP_CONFIG["dim_partner_table"]
    bu_filter = GCP_CONFIG["default_bu_filter"]
    query = f"""
        SELECT DISTINCT cp.CHANNEL_PARTNER
        FROM {fact_table} f
        LEFT JOIN {partner_table} cp ON f.PARTNER_ID = cp.PARTNER_ID
        WHERE {bu_filter} AND cp.CHANNEL_PARTNER IS NOT NULL
        ORDER BY cp.CHANNEL_PARTNER
    """
    client = get_client()
    try:
        rows = client.query(query).result()
        return [str(row["CHANNEL_PARTNER"]) for row in rows if row["CHANNEL_PARTNER"]]
    except GoogleAPIError as exc:
        print(f"[ERROR] Could not fetch partners: {exc}")
        return []


def fetch_brand_data(
    division_name: str | None = None,
    cutoff_month: str | None = None,
) -> list[dict]:
    """
    Fetch sales data aggregated by Division × Brand × CUTOFF month.
    """
    fact_table = GCP_CONFIG["source_table"]
    bu_filter = GCP_CONFIG["default_bu_filter"]

    where_clauses = [bu_filter]
    if division_name:
        safe_div = division_name.replace("'", "''")
        where_clauses.append(f"f.BU = '{safe_div}'")
    if cutoff_month:
        safe_m = cutoff_month.replace("'", "''")
        where_clauses.append(f"FORMAT_DATE('%Y-%m', f.ORDER_DATE) = '{safe_m}'")

    where_sql = " AND ".join(where_clauses)

    query = f"""
        SELECT
            f.BU                                          AS DIVISION_NAME,
            CAST(f.BRAND_ID AS STRING)                   AS DIMENSION_NAME,
            FORMAT_DATE('%Y-%m', f.ORDER_DATE)            AS CUTOFF,
            SUM(f.PTS)                                    AS PTS,
            SUM(f.BONUS)                                  AS BONUS,
            SUM(f.FDN)                                    AS FDN,
            SUM(f.DISCOUNTS)                              AS DISCOUNTS,
            SUM(f.SCHEME_DISCOUNT)                        AS SCHEME_DISCOUNT,
            SUM(f.CASH_DISCOUNT)                          AS CASH_DISCOUNT,
            SUM(f.RETURN_VALUE_INR)                       AS RETURN_VALUE_INR,
            SUM(f.GROSS_SALES_VALUE_INR)                  AS GROSS_SALES_VALUE_INR,
            SUM(f.NET_SALES_VALUE_INR)                    AS NET_SALES_VALUE_INR
        FROM
            {fact_table} f
        WHERE
            {where_sql}
        GROUP BY
            f.BU, DIMENSION_NAME, CUTOFF
        ORDER BY
            f.BU, DIMENSION_NAME, CUTOFF
    """
    client = get_client()
    try:
        rows = client.query(query).result()
        return [dict(row.items()) for row in rows]
    except Exception as exc:
        print(f"[ERROR] BigQuery brand query failed: {exc}")
        return []


def fetch_sku_data(
    division_name: str | None = None,
    cutoff_month: str | None = None,
) -> list[dict]:
    """
    Fetch sales data aggregated by Division × SKU × CUTOFF month.
    """
    fact_table = GCP_CONFIG["source_table"]
    bu_filter = GCP_CONFIG["default_bu_filter"]

    where_clauses = [bu_filter]
    if division_name:
        safe_div = division_name.replace("'", "''")
        where_clauses.append(f"f.BU = '{safe_div}'")
    if cutoff_month:
        safe_m = cutoff_month.replace("'", "''")
        where_clauses.append(f"FORMAT_DATE('%Y-%m', f.ORDER_DATE) = '{safe_m}'")

    where_sql = " AND ".join(where_clauses)

    query = f"""
        SELECT
            f.BU                                          AS DIVISION_NAME,
            CAST(f.SKU_ID AS STRING)                     AS DIMENSION_NAME,
            FORMAT_DATE('%Y-%m', f.ORDER_DATE)            AS CUTOFF,
            SUM(f.PTS)                                    AS PTS,
            SUM(f.BONUS)                                  AS BONUS,
            SUM(f.FDN)                                    AS FDN,
            SUM(f.DISCOUNTS)                              AS DISCOUNTS,
            SUM(f.SCHEME_DISCOUNT)                        AS SCHEME_DISCOUNT,
            SUM(f.CASH_DISCOUNT)                          AS CASH_DISCOUNT,
            SUM(f.RETURN_VALUE_INR)                       AS RETURN_VALUE_INR,
            SUM(f.GROSS_SALES_VALUE_INR)                  AS GROSS_SALES_VALUE_INR,
            SUM(f.NET_SALES_VALUE_INR)                    AS NET_SALES_VALUE_INR
        FROM
            {fact_table} f
        WHERE
            {where_sql}
        GROUP BY
            f.BU, DIMENSION_NAME, CUTOFF
        ORDER BY
            f.BU, DIMENSION_NAME, CUTOFF
    """
    client = get_client()
    try:
        rows = client.query(query).result()
        return [dict(row.items()) for row in rows]
    except Exception as exc:
        print(f"[ERROR] BigQuery SKU query failed: {exc}")
        return []


def fetch_channel_partner_data(
    division_name: str | None = None,
    cutoff_month: str | None = None,
) -> list[dict]:
    """
    Fetch sales data aggregated by Division × Channel Partner Type × CUTOFF month.
    """
    fact_table = GCP_CONFIG["source_table"]
    partner_table = GCP_CONFIG["dim_partner_table"]
    bu_filter = GCP_CONFIG["default_bu_filter"]

    where_clauses = [bu_filter]
    if division_name:
        safe_div = division_name.replace("'", "''")
        where_clauses.append(f"f.BU = '{safe_div}'")
    if cutoff_month:
        safe_m = cutoff_month.replace("'", "''")
        where_clauses.append(f"FORMAT_DATE('%Y-%m', f.ORDER_DATE) = '{safe_m}'")

    where_sql = " AND ".join(where_clauses)

    query = f"""
        SELECT
            f.BU                                          AS DIVISION_NAME,
            COALESCE(cp.CHANNEL_TYPE, cp.CHANNEL_PARTNER, f.PARTNER_ID, 'Channel') AS DIMENSION_NAME,
            FORMAT_DATE('%Y-%m', f.ORDER_DATE)            AS CUTOFF,
            SUM(f.PTS)                                    AS PTS,
            SUM(f.BONUS)                                  AS BONUS,
            SUM(f.FDN)                                    AS FDN,
            SUM(f.DISCOUNTS)                              AS DISCOUNTS,
            SUM(f.SCHEME_DISCOUNT)                        AS SCHEME_DISCOUNT,
            SUM(f.CASH_DISCOUNT)                          AS CASH_DISCOUNT,
            SUM(f.RETURN_VALUE_INR)                       AS RETURN_VALUE_INR,
            SUM(f.GROSS_SALES_VALUE_INR)                  AS GROSS_SALES_VALUE_INR,
            SUM(f.NET_SALES_VALUE_INR)                    AS NET_SALES_VALUE_INR
        FROM
            {fact_table} f
        LEFT JOIN
            {partner_table} cp ON f.PARTNER_ID = cp.PARTNER_ID
        WHERE
            {where_sql}
        GROUP BY
            f.BU, DIMENSION_NAME, CUTOFF
        ORDER BY
            f.BU, DIMENSION_NAME, CUTOFF
    """
    client = get_client()
    try:
        rows = client.query(query).result()
        return [dict(row.items()) for row in rows]
    except Exception as exc:
        print(f"[ERROR] BigQuery channel partner query failed: {exc}")
        return []


def fetch_channel_timeseries(division_name: str | None = None) -> list[dict]:
    """
    Fetch monthly timeseries data aggregated by Channel Type for Chart 3.
    """
    fact_table = GCP_CONFIG["source_table"]
    partner_table = GCP_CONFIG["dim_partner_table"]
    bu_filter = GCP_CONFIG["default_bu_filter"]

    where_clauses = [bu_filter]
    if division_name:
        safe_div = division_name.replace("'", "''")
        where_clauses.append(f"f.BU = '{safe_div}'")

    where_sql = " AND ".join(where_clauses)

    query = f"""
        SELECT
            COALESCE(cp.CHANNEL_TYPE, cp.CHANNEL_PARTNER, f.PARTNER_ID, 'General Trade') AS CHANNEL_NAME,
            FORMAT_DATE('%Y-%m', f.ORDER_DATE)                                          AS CUTOFF,
            SUM(f.GROSS_SALES_VALUE_INR)                                               AS GROSS_SALES_VALUE_INR,
            SUM(f.NET_SALES_VALUE_INR)                                                 AS NET_SALES_VALUE_INR,
            SUM(f.DISCOUNTS + f.SCHEME_DISCOUNT + f.CASH_DISCOUNT)                      AS TOTAL_DISCOUNTS,
            SUM(f.RETURN_VALUE_INR)                                                    AS RETURN_VALUE_INR
        FROM
            {fact_table} f
        LEFT JOIN
            {partner_table} cp ON f.PARTNER_ID = cp.PARTNER_ID
        WHERE
            {where_sql}
        GROUP BY
            CHANNEL_NAME, CUTOFF
        ORDER BY
            CHANNEL_NAME, CUTOFF
    """
    client = get_client()
    try:
        rows = client.query(query).result()
        return [dict(row.items()) for row in rows]
    except Exception as exc:
        print(f"[ERROR] BigQuery channel timeseries query failed: {exc}")
        return []
