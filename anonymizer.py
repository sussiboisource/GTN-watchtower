"""
GTN Watchtower — Data Anonymizer & Masking Utility
===================================================
Sanitizes raw database primary keys, internal ID numbers, and confidential
warehouse codes before serving data to frontend dashboards or export tools.

Ensures sensitive company DB identifiers (e.g. ORDER_ID, internal sequence
numbers, raw partner/HQ primary key strings) are masked or stripped from
user-facing displays.
"""

import re


def mask_id(raw_id: str | None, prefix: str = "ID") -> str:
    """
    Mask raw database keys into clean public identifiers.
    Example: 'HQ00125' -> 'HQ-125', 'CP00010' -> 'Partner-10'
    """
    if not raw_id:
        return f"{prefix}-N/A"
    
    # Strip any leading raw zeros or database prefixes
    digits = re.sub(r"\D", "", str(raw_id))
    if digits:
        return f"{prefix}-{int(digits)}"
    
    return f"{prefix}-{str(raw_id)[:6]}"


def sanitize_hq_name(hq_name: str | None, hq_code: str | None) -> str:
    """
    Returns clean public HQ display name without raw database PK string.
    Example: 'Mumbai Central (HQ001)' -> 'Mumbai Central'
    """
    if not hq_name:
        return "Territory"
    
    # Remove raw PK patterns like (HQ001) or HQ001 from name string
    cleaned = re.sub(r"\s*\(?HQ\d+\)?", "", str(hq_name), flags=re.IGNORECASE).strip()
    return cleaned if cleaned else str(hq_name)


def sanitize_stockist_name(name: str | None) -> str:
    """
    Returns clean partner/stockist name without internal DB codes.
    """
    if not name:
        return "Channel Partner"
    cleaned = re.sub(r"\s*\(?CP\d+\)?", "", str(name), flags=re.IGNORECASE).strip()
    return cleaned if cleaned else str(name)


def sanitize_payload(obj: dict | list) -> dict | list:
    """
    Recursively sanitize dictionaries/lists to mask confidential internal keys.
    Strips raw fields like 'PARTNER_ID', 'CUSTOMER_ID', 'ORDER_ID', 'LOAD_BATCH_ID'.
    """
    sensitive_keys = {"PARTNER_ID", "CUSTOMER_ID", "ORDER_ID", "LOAD_BATCH_ID", "SKU_ID", "BRAND_ID"}
    
    if isinstance(obj, list):
        return [sanitize_payload(item) for item in obj]
    elif isinstance(obj, dict):
        cleaned_dict = {}
        for k, v in obj.items():
            if k in sensitive_keys:
                continue # Strip raw primary keys from user-facing payload
            elif k == "hq_code":
                cleaned_dict[k] = mask_id(v, "HQ")
            elif k == "hq_name":
                cleaned_dict[k] = sanitize_hq_name(v, obj.get("hq_code"))
            elif k in ("stockist_name", "partner"):
                cleaned_dict[k] = sanitize_stockist_name(v)
            else:
                cleaned_dict[k] = sanitize_payload(v)
        return cleaned_dict
    else:
        return obj
