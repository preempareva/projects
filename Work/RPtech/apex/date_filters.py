from datetime import date
import re

def get_financial_year_dates(fy_year: int):
    """Returns start and end date of FY YYYY-YYYY+1."""
    start = date(fy_year, 4, 1)
    end = date(fy_year + 1, 3, 31)
    return start, end

def get_quarter_dates(fy_year: int, quarter: int):
    """Returns start and end dates for a quarter within a financial year."""
    if quarter == 1:
        return date(fy_year, 4, 1), date(fy_year, 6, 30)
    elif quarter == 2:
        return date(fy_year, 7, 1), date(fy_year, 9, 30)
    elif quarter == 3:
        return date(fy_year, 10, 1), date(fy_year, 12, 31)
    elif quarter == 4:
        return date(fy_year + 1, 1, 1), date(fy_year + 1, 3, 31)
    else:
        raise ValueError("Quarter must be 1-4")

def get_financial_year_from_input(user_input: str):
    """
    Detects FY or Quarter mentions in user input and returns start and end dates.
    Returns (None, None) if no match.
    """
    q_match = re.search(r'Q([1-4]) of FY\s*(\d{4})', user_input, re.IGNORECASE)
    fy_match = re.search(r'FY\s*(\d{4})', user_input, re.IGNORECASE)
    if not fy_match:
        fy_match = re.search(r'financial year (\d{4})', user_input, re.IGNORECASE)

    if q_match:
        q_num = int(q_match.group(1))
        fy_year = int(q_match.group(2))
        return get_quarter_dates(fy_year, q_num)
    elif fy_match:
        fy_year = int(fy_match.group(1))
        return get_financial_year_dates(fy_year)
    else:
        return None, None
