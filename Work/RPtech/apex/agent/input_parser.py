import re
from calendar import monthrange
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Optional
from zoneinfo import ZoneInfo

_IST = ZoneInfo("Asia/Kolkata")


def _today_ist() -> date:
    return datetime.now(tz=_IST).date()


REGION_TOKENS = (
    "north east",
    "north west",
    "south east",
    "south west",
    "north",
    "south",
    "east",
    "west",
    "central",
)


def shift_months(anchor: date, months: int) -> date:
    month_index = (anchor.month - 1) + months
    year = anchor.year + month_index // 12
    month = (month_index % 12) + 1
    day = min(anchor.day, monthrange(year, month)[1])
    return date(year, month, day)


def month_bounds(anchor: date) -> tuple[date, date]:
    start = anchor.replace(day=1)
    end = anchor.replace(day=monthrange(anchor.year, anchor.month)[1])
    return start, end


@dataclass
class ParsedInputContext:
    limit: Optional[int] = None
    start_date: Optional[str] = None
    end_date: Optional[str] = None
    period_label: Optional[str] = None
    region: Optional[str] = None
    comparison_regions: list[str] = field(default_factory=list)
    product: Optional[str] = None
    intent_hint: Optional[str] = None

    def to_tool_arguments(self, tool_name: str) -> dict:
        arguments: dict = {}

        if self.limit is not None and tool_name in {"getTopProducts", "getDecliningProducts"}:
            arguments["limit"] = self.limit

        if self.start_date:
            arguments["start_date"] = self.start_date

        if self.end_date:
            arguments["end_date"] = self.end_date

        if tool_name == "getTopProducts" and self.region:
            arguments["region"] = self.region

        if tool_name == "getRegionPerformance":
            if self.product:
                arguments["product_name"] = self.product
            if self.comparison_regions:
                arguments["regions"] = self.comparison_regions

        return arguments

    def to_dict(self) -> dict:
        return {
            "limit": self.limit,
            "start_date": self.start_date,
            "end_date": self.end_date,
            "period_label": self.period_label,
            "region": self.region,
            "comparison_regions": self.comparison_regions,
            "product": self.product,
            "intent_hint": self.intent_hint,
        }


class InputParser:
    def __init__(self, today: Optional[date] = None):
        self.today = today or _today_ist()

    def parse(self, user_input: str) -> ParsedInputContext:
        lowered = re.sub(r"\s+", " ", user_input.lower()).strip()
        context = ParsedInputContext()

        context.limit = self._parse_limit(lowered)
        context.start_date, context.end_date, context.period_label = self._parse_dates(lowered)
        context.region, context.comparison_regions = self._parse_regions(lowered)
        context.product = self._parse_product(lowered)
        context.intent_hint = self._infer_intent(lowered, context)

        return context

    def _parse_limit(self, lowered: str) -> Optional[int]:
        patterns = (
            r"\b(?:top|best|show|list)\s+(\d{1,2})\b",
            r"\b(\d{1,2})\s+(?:products|items|regions)\b",
        )

        for pattern in patterns:
            match = re.search(pattern, lowered)
            if match:
                return min(max(int(match.group(1)), 1), 25)

        return None

    def _parse_dates(self, lowered: str) -> tuple[Optional[str], Optional[str], Optional[str]]:
        today = self.today

        if "today" in lowered:
            iso = today.isoformat()
            return iso, iso, "today"

        if "yesterday" in lowered:
            previous = (today - timedelta(days=1)).isoformat()
            return previous, previous, "yesterday"

        if "this month" in lowered or "current month" in lowered:
            start, _ = month_bounds(today)
            return start.isoformat(), today.isoformat(), "this month"

        if "last month" in lowered or "previous month" in lowered:
            previous_month = shift_months(today.replace(day=1), -1)
            start, end = month_bounds(previous_month)
            return start.isoformat(), end.isoformat(), "last month"

        if "this year" in lowered or "current year" in lowered:
            start = today.replace(month=1, day=1)
            return start.isoformat(), today.isoformat(), "this year"

        if "last year" in lowered or "previous year" in lowered:
            start = today.replace(year=today.year - 1, month=1, day=1)
            end = today.replace(year=today.year - 1, month=12, day=31)
            return start.isoformat(), end.isoformat(), "last year"

        months_match = re.search(r"\blast\s+(\d{1,2})\s+months?\b", lowered)
        if months_match:
            months = min(max(int(months_match.group(1)), 1), 12)
            start = shift_months(today.replace(day=1), -(months - 1))
            return start.isoformat(), today.isoformat(), f"last {months} months"

        return None, None, None

    def _parse_regions(self, lowered: str) -> tuple[Optional[str], list[str]]:
        matches: list[str] = []
        for token in REGION_TOKENS:
            if re.search(rf"\b{re.escape(token)}\b", lowered):
                if token not in matches:
                    matches.append(token)

        comparison_requested = any(keyword in lowered for keyword in (" vs ", " versus ", "compare "))
        comparison_regions = matches[:2] if comparison_requested and len(matches) >= 2 else []
        primary_region = matches[0] if matches else None

        return primary_region, comparison_regions

    def _parse_product(self, lowered: str) -> Optional[str]:
        match = re.search(r"\bfor product\s+([a-z0-9][a-z0-9\s\-_&]+)", lowered)
        if not match:
            return None
        return match.group(1).strip()

    def _infer_intent(self, lowered: str, context: ParsedInputContext) -> Optional[str]:
        if any(keyword in lowered for keyword in ("summary", "overview", "snapshot", "health")):
            return "getSalesSummary"

        if any(keyword in lowered for keyword in ("declining", "falling", "drop", "downward", "losing momentum")):
            return "getDecliningProducts"

        if context.comparison_regions or any(keyword in lowered for keyword in ("region", "regional", "area", "zone", "state")):
            return "getRegionPerformance"

        if any(keyword in lowered for keyword in ("top", "best", "highest revenue", "best-selling", "top selling")):
            return "getTopProducts"

        return None
