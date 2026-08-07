# Enterprise GTN BigQuery Data Warehouse - Integration Summary

This document summarizes the Gross-to-Net (GTN) BigQuery Data Warehouse built during **Sprint 1**. This summary serves as the authoritative database contract for integrating with **GTN Watchtower** (AI Agent / LLM Natural Language SQL Engine).

---

## 1. Live GCP BigQuery Environment

- **GCP Project ID**: `my-pharma-demo-4567`
- **Dataset ID**: `curated`
- **Fact Table**: `layer4_FT_VW_FACT_ORDER_DETAILS`
- **Deployment Status**: ✅ **100% Uploaded & Live on Google BigQuery**

---

## 2. Architecture & Table Specifications

The warehouse follows an enterprise **Star Schema**:

```text
                     dim_division (5 rows)
                           │
                           │ 1:N
                           ▼
                     dim_brand (40 rows)
                           │
                           │ 1:N
                           ▼
                     dim_sku (600 rows)
                           │
                           │ 1:N
                           ▼
dim_channel_partner ───── fact_sales ───── dim_customer (5,000 rows)
(10 rows)             (500,000 rows)         │
                           │                 │ 1:N
                           │                 ▼
                           └───────────> dim_hq (150 rows)
```

### Table Metadata & Exact Row Counts

| Table Name | Description | Key Columns | Live Row Count |
| :--- | :--- | :--- | ---: |
| `dim_division` | Top-level business divisions | `DIVISION_ID` (PK), `DIVISION_NAME` | **5** |
| `dim_channel_partner` | Retail, E-Commerce, Hospital & Distributors | `PARTNER_ID` (PK), `CHANNEL_PARTNER`, `CHANNEL_TYPE`, `ACTIVE_FLAG` | **10** |
| `dim_brand` | Commercial product brands | `BRAND_ID` (PK), `BRAND_NAME`, `DIVISION_ID` (FK) | **40** |
| `dim_sku` | Stock Keeping Units with packaging & MRP | `SKU_ID` (PK), `SKU_CODE`, `SKU_NAME`, `BRAND_ID` (FK), `PACK_SIZE`, `MRP` | **600** |
| `dim_hq` | Sales territory locations | `HQ_CODE` (PK), `HQ_NAME`, `CITY`, `STATE`, `REGION` | **150** |
| `dim_customer` | Pharmacy & institutional customer accounts | `CUSTOMER_ID` (PK), `CUSTOMER_NAME`, `HQ_CODE` (FK), `PARTNER_ID` (FK), `CUSTOMER_TYPE` | **5,000** |
| `layer4_FT_VW_FACT_ORDER_DETAILS` | Invoice line item fact table | `ORDER_ID`, `ORDER_DATE`, `PARTNER_ID`, `CUSTOMER_ID`, `HQ_CODE`, `DIVISION_ID`, `BRAND_ID`, `SKU_ID`, `GROSS_SALES_VALUE_INR`, `NET_SALES_VALUE_INR`, etc. | **500,000** |

---

## 3. Fact Table Schema Contract (`layer4_FT_VW_FACT_ORDER_DETAILS`)

| Category | Column Name | BigQuery Data Type | Description |
| :--- | :--- | :--- | :--- |
| **Identity** | `ORDER_ID` | `STRING` | Order Invoice ID (e.g. `'ORD202401-000001'`) |
| | `ORDER_LINE` | `INT64` | Line sequence within invoice (1 to 5) |
| | `ORDER_DATE` | `DATE` | Transaction Date (Partition Key) |
| | `MONTH` | `INT64` | Month integer (1-12) |
| | `YEAR` | `INT64` | Year (2024-2025) |
| | `SALES_MONTH_KEY` | `INT64` | YYYYMM partition filter key (e.g. `202501`) |
| | `LOAD_BATCH_ID` | `STRING` | ETL Batch UUID for incremental load tracking |
| **Entity FKs** | `BU` | `STRING` | Business Unit / Division Name |
| | `PARTNER_ID` | `STRING` | Foreign Key -> `dim_channel_partner` |
| | `CUSTOMER_ID` | `STRING` | Foreign Key -> `dim_customer` |
| | `HQ_CODE` | `STRING` | Foreign Key -> `dim_hq` |
| | `DIVISION_ID` | `STRING` | Foreign Key -> `dim_division` (Cluster Key) |
| | `BRAND_ID` | `STRING` | Foreign Key -> `dim_brand` (Cluster Key) |
| | `SKU_ID` | `STRING` | Foreign Key -> `dim_sku` |
| **Quantity** | `QUANTITY` | `INT64` | Billed units sold |
| | `FREE_QUANTITY` | `INT64` | Bonus / sample units |
| **Pricing** | `MRP` | `NUMERIC` | Maximum Retail Price |
| | `PTR` | `NUMERIC` | Price to Retailer |
| | `PTS` | `NUMERIC` | Price to Stockist ($\text{GROSS\_SALES} = \text{QUANTITY} \times \text{PTS}$) |
| **GTN Deductions**| `BONUS` | `NUMERIC` | Bonus goods value |
| | `FDN` | `NUMERIC` | Fixed Discount Notice |
| | `DISCOUNTS` | `NUMERIC` | Promotional discounts |
| | `SCHEME_DISCOUNT` | `NUMERIC` | Scheme discounts |
| | `CASH_DISCOUNT` | `NUMERIC` | Prompt payment discount |
| | `RETURN_VALUE_INR` | `NUMERIC` | Product returns and claims |
| **Sales Totals** | `GROSS_SALES_VALUE_INR` | `NUMERIC` | Gross Sales Amount |
| | `NET_SALES_VALUE_INR` | `NUMERIC` | Net Sales Value |
| **Ranking** | `MONTHLY_PARTNER_RANK` | `INT64` | Channel partner rank within month based on gross sales |
| | `MONTHLY_BRAND_RANK` | `INT64` | Brand rank within month based on gross sales |
| **Audit** | `CREATED_AT` | `TIMESTAMP` | Record creation timestamp |
| | `LAST_UPDATED` | `TIMESTAMP` | Record last updated timestamp |

---

## 4. Gross-to-Net (GTN) Business Calculation Identity

$$\text{GROSS\_SALES\_VALUE\_INR} = \text{QUANTITY} \times \text{PTS}$$

$$\text{TOTAL\_DEDUCTIONS} = \text{BONUS} + \text{FDN} + \text{DISCOUNTS} + \text{SCHEME\_DISCOUNT} + \text{CASH\_DISCOUNT} + \text{RETURN\_VALUE\_INR}$$

$$\text{NET\_SALES\_VALUE\_INR} = \text{GROSS\_SALES\_VALUE\_INR} - \text{TOTAL\_DEDUCTIONS}$$

*Verification Passed*: 100% mathematical identity match across all 500,000 records with 0 negative Net Sales values.

---

## 5. How GTN Watchtower Queries BigQuery

GTN Watchtower (or any AI Agent) can execute SQL queries against BigQuery using either Python or CLI:

### Option A: Python BigQuery SDK Integration
```python
from google.cloud import bigquery

client = bigquery.Client(project="my-pharma-demo-4567")

sql_query = """
SELECT 
    BU, 
    COUNT(*) AS total_orders, 
    ROUND(SUM(GROSS_SALES_VALUE_INR)/1000000, 2) AS gross_sales_m,
    ROUND(SUM(NET_SALES_VALUE_INR)/1000000, 2) AS net_sales_m
FROM `my-pharma-demo-4567.curated.layer4_FT_VW_FACT_ORDER_DETAILS`
GROUP BY BU
ORDER BY net_sales_m DESC
"""

df = client.query(sql_query).to_dataframe()
print(df)
```

### Option B: CLI Extraction
```bash
python cli/main.py query "SELECT BU, SUM(NET_SALES_VALUE_INR) FROM curated.layer4_FT_VW_FACT_ORDER_DETAILS GROUP BY BU" --project-id my-pharma-demo-4567
```

### Option C: Local Offline Mode (For testing without GCP charges)
```bash
python cli/main.py query "SELECT BU, SUM(NET_SALES_VALUE_INR) FROM layer4_FT_VW_FACT_ORDER_DETAILS GROUP BY BU" --mode local
```

---

## 6. Project Directory File Map

```text
gtn-demo/
│
├── generator/                 # Python synthetic data generation package
│   ├── config.py              # Pricing ranges & entity seeds
│   ├── master_generator.py    # Dimension table builder
│   ├── sales_generator.py     # 500k Fact order generation engine
│   └── update_month.py        # Monthly partner/brand rank shifts & ETL load batch IDs
├── csv/                       # Generated raw CSV datasets
│   ├── dim_division.csv
│   ├── dim_channel_partner.csv
│   ├── dim_brand.csv
│   ├── dim_sku.csv
│   ├── dim_hq.csv
│   ├── dim_customer.csv
│   └── layer4_FT_VW_FACT_ORDER_DETAILS.csv
├── sql/                       # BigQuery SQL DDL and schema docs
│   ├── schema.sql             # BigQuery CREATE TABLE DDLs
│   └── schema_design.md       # Frozen database design specification
├── cli/                       # Command-line interface utilities
│   ├── main.py                # Master CLI runner (query / upload / inspect)
│   ├── upload_to_bigquery.py  # Fast GZIP BigQuery dataset uploader
│   └── query_bigquery.py      # Dual-engine BigQuery + DuckDB SQL query execution
├── run_generator.py           # Single-entry script to regenerate CSVs
├── verify_csv.py              # Mathematical integrity validation suite
├── GTN_BIGQUERY_WAREHOUSE_SUMMARY.md # Master Integration Summary for GTN Watchtower
└── requirements.txt           # Python dependencies
```
