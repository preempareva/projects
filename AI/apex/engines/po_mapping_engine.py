"""PO ↔ Stock Mapping Engine — pure business logic, no Flask dependencies."""
import logging
from dataclasses import dataclass, asdict
from typing import Optional
from integrations.sap_connector import SapConnector

logger = logging.getLogger("apex.autostock")


@dataclass
class MappingResult:
    po_number: str
    material: str
    plant: str
    description: str
    po_qty: float
    stock: float          # unrestricted (sellable) only
    transit_qty: float    # in-transit stock
    mapped_qty: float
    gap: float
    coverage: float       # 0.0 – 1.0
    status: str           # "COVERED" | "PARTIAL" | "CRITICAL"
    owner: str            # PM/BM name


class POMappingEngine:
    COVERED_THRESHOLD = 0.90
    CRITICAL_THRESHOLD = 0.20

    def __init__(self, sap: SapConnector):
        self.sap = sap

    def map_single(self, po_number: str) -> dict:
        try:
            po = self.sap.get_po_details(po_number)
            stock_data = self.sap.get_material_stock(po["material"], po["plant"])
            stock = float(stock_data.get("unrestricted", 0.0) or 0)
            transit = float(stock_data.get("transit", 0.0) or 0)
            po_qty = float(po.get("quantity", 0.0) or 0)
            total_available = stock + transit
            mapped = min(po_qty, total_available)
            gap = max(0.0, po_qty - total_available)
            coverage = (mapped / po_qty) if po_qty > 0 else 0.0
            if coverage >= self.COVERED_THRESHOLD:
                status = "COVERED"
            elif coverage >= self.CRITICAL_THRESHOLD:
                status = "PARTIAL"
            else:
                status = "CRITICAL"
            result = MappingResult(
                po_number=po_number,
                material=po["material"],
                plant=po["plant"],
                description=po.get("description", ""),
                po_qty=po_qty,
                stock=stock,
                transit_qty=transit,
                mapped_qty=mapped,
                gap=gap,
                coverage=round(coverage, 4),
                status=status,
                owner=po.get("owner", ""),
            )
            logger.info(f"Mapped PO {po_number}: {status} ({coverage:.0%})")
            return {"status": "success", "data": asdict(result)}
        except Exception as e:
            logger.error(f"map_single failed for {po_number}: {e}")
            return {"status": "error", "error": str(e)}

    def map_all(self, po_numbers: list) -> dict:
        results = [self.map_single(po) for po in po_numbers]
        successful = [r["data"] for r in results if r["status"] == "success"]
        summary = {
            "total": len(po_numbers),
            "covered": sum(1 for r in successful if r["status"] == "COVERED"),
            "partial": sum(1 for r in successful if r["status"] == "PARTIAL"),
            "critical": sum(1 for r in successful if r["status"] == "CRITICAL"),
        }
        return {"status": "success", "summary": summary, "data": successful}
