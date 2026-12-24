import time

from repositories.sales_repository import SalesRepository
from models.schemas import ToolResult


class SalesTools:
    def __init__(self, repo: SalesRepository):
        self.repo = repo

    def get_top_products(self, limit: int = 5, start_date=None, end_date=None, region=None) -> ToolResult:
        started_at = time.perf_counter()
        try:
            data = self.repo.get_top_products(limit=limit, start_date=start_date, end_date=end_date, region=region)
            return ToolResult(
                tool_name="getTopProducts",
                success=True,
                data=data,
                rows_returned=len(data),
                elapsed_ms=round((time.perf_counter() - started_at) * 1000, 2),
                arguments_used={"limit": limit, "start_date": start_date, "end_date": end_date, "region": region},
            )
        except Exception as e:
            return ToolResult(tool_name="getTopProducts", success=False, error=str(e))

    def get_bottom_products(self, limit: int = 5, start_date=None, end_date=None, region=None) -> ToolResult:
        started_at = time.perf_counter()
        try:
            data = self.repo.get_bottom_products(limit=limit, start_date=start_date, end_date=end_date, region=region)
            return ToolResult(
                tool_name="getBottomProducts",
                success=True,
                data=data,
                rows_returned=len(data),
                elapsed_ms=round((time.perf_counter() - started_at) * 1000, 2),
                arguments_used={"limit": limit, "start_date": start_date, "end_date": end_date, "region": region},
            )
        except Exception as e:
            return ToolResult(tool_name="getBottomProducts", success=False, error=str(e))

    def get_declining_products(self, limit: int = 5, start_date=None, end_date=None) -> ToolResult:
        started_at = time.perf_counter()
        try:
            data = self.repo.get_declining_products(limit=limit, start_date=start_date, end_date=end_date)
            return ToolResult(
                tool_name="getDecliningProducts",
                success=True,
                data=data,
                rows_returned=len(data),
                elapsed_ms=round((time.perf_counter() - started_at) * 1000, 2),
                arguments_used={"limit": limit, "start_date": start_date, "end_date": end_date},
            )
        except Exception as e:
            return ToolResult(tool_name="getDecliningProducts", success=False, error=str(e))

    def get_region_performance(self, start_date=None, end_date=None, product_name=None, regions=None) -> ToolResult:
        started_at = time.perf_counter()
        try:
            data = self.repo.get_region_performance(
                start_date=start_date,
                end_date=end_date,
                product_name=product_name,
                regions=regions,
            )
            return ToolResult(
                tool_name="getRegionPerformance",
                success=True,
                data=data,
                rows_returned=len(data),
                elapsed_ms=round((time.perf_counter() - started_at) * 1000, 2),
                arguments_used={"start_date": start_date, "end_date": end_date, "product_name": product_name, "regions": regions},
            )
        except Exception as e:
            return ToolResult(tool_name="getRegionPerformance", success=False, error=str(e))

    def get_sales_summary(self) -> ToolResult:
        started_at = time.perf_counter()
        try:
            data = self.repo.get_sales_summary()
            return ToolResult(
                tool_name="getSalesSummary",
                success=True,
                data=data,
                rows_returned=1,
                elapsed_ms=round((time.perf_counter() - started_at) * 1000, 2),
            )
        except Exception as e:
            return ToolResult(tool_name="getSalesSummary", success=False, error=str(e))
