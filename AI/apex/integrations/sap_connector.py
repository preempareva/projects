"""SAP RFC Connector — simulates BAPI calls when real SAP is unavailable.
When REAL_SAP=true in env, attempts REST report execution first, falling back to simulation.
"""
import os
import logging
import random
from datetime import datetime
from zoneinfo import ZoneInfo

_IST = ZoneInfo("Asia/Kolkata")

import extensions as ext

logger = logging.getLogger("apex.sap_connector")

SIMULATE = os.getenv("REAL_SAP", "false").lower() != "true"

# Simulated master data — replace with real RFC calls when SAP access is provisioned
_SIM_STOCK = {
    "MAT-0042": {"unrestricted": 0,    "blocked": 0,   "quality": 0},
    "MAT-0088": {"unrestricted": 8,    "blocked": 5,   "quality": 2},
    "MAT-0033": {"unrestricted": 82,   "blocked": 10,  "quality": 5},
    "MAT-0076": {"unrestricted": 310,  "blocked": 20,  "quality": 0},
    "MAT-0021": {"unrestricted": 210,  "blocked": 0,   "quality": 15},
    "MAT-0055": {"unrestricted": 95,   "blocked": 5,   "quality": 0},
    "MAT-0067": {"unrestricted": 620,  "blocked": 30,  "quality": 10},
    "MAT-0014": {"unrestricted": 25,   "blocked": 0,   "quality": 0},
    "MAT-0029": {"unrestricted": 75,   "blocked": 5,   "quality": 0},
    "MAT-0038": {"unrestricted": 140,  "blocked": 0,   "quality": 0},
}

_SIM_PO = {
    "PO-2024-1189": {"material": "MAT-0042", "plant": "1000", "quantity": 200,  "description": "Servo Motor 3kW",        "owner": "PM: Rajesh Kumar"},
    "PO-2024-1201": {"material": "MAT-0088", "plant": "1000", "quantity": 50,   "description": "Control Panel Unit",     "owner": "PM: Anita Sharma"},
    "PO-2024-1198": {"material": "MAT-0033", "plant": "1000", "quantity": 500,  "description": "Hydraulic Seal Kit",     "owner": "BM: Suresh Pillai"},
    "PO-2024-1175": {"material": "MAT-0076", "plant": "1000", "quantity": 1200, "description": "Bearing 6205-ZZ",        "owner": "PM: Vikram Nair"},
    "PO-2024-1144": {"material": "MAT-0021", "plant": "1000", "quantity": 300,  "description": "Gasket Set",             "owner": "BM: Divya Menon"},
    "PO-2024-1153": {"material": "MAT-0055", "plant": "1000", "quantity": 150,  "description": "Cable Tray 3m",          "owner": "PM: Kiran Joshi"},
    "PO-2024-1160": {"material": "MAT-0067", "plant": "1000", "quantity": 800,  "description": "Filter Cartridge",       "owner": "BM: Arjun Das"},
    "PO-2024-1112": {"material": "MAT-0014", "plant": "1000", "quantity": 25,   "description": "Electrical Panel Board", "owner": "PM: Priya Iyer"},
    "PO-2024-1120": {"material": "MAT-0029", "plant": "1000", "quantity": 60,   "description": "Safety Relay Module",    "owner": "BM: Ravi Nath"},
    "PO-2024-1131": {"material": "MAT-0038", "plant": "1000", "quantity": 100,  "description": "Lubrication Oil 5L",     "owner": "PM: Meera Rao"},
}


class SapConnector:
    """
    Wraps SAP calls. Supports Simulation and REST Reports.
    To enable real SAP: set REAL_SAP=true.
    """

    def __init__(self):
        self.api = ext.sap_api_service

    def get_material_stock(self, material: str, plant: str) -> dict:
        """Returns unrestricted (sellable) stock + transit + blocked + QI for a material/plant."""
        if SIMULATE:
            base = _SIM_STOCK.get(material, {
                "unrestricted": random.randint(0, 500),
                "blocked": 0, "quality": 0,
            })
            return {**base, "transit": random.randint(0, 100), "material": material, "plant": plant, "timestamp": datetime.now(tz=_IST).isoformat()}
        
        # Try REST API
        if self.api:
            try:
                # Fetch stock report
                stock_report = self.api.execute_report("stock", {"material": f"[{material}]"})
                rows = stock_report.get("rows", [])
                unrestricted = float(rows[0].get("Quantity", 0)) if rows else 0.0
                
                # Fetch transit report
                transit_report = self.api.execute_report("transit", {"material": f"[{material}]"})
                t_rows = transit_report.get("rows", [])
                transit = float(t_rows[0].get("Quantity", 0)) if t_rows else 0.0
                
                return {
                    "unrestricted": unrestricted,
                    "transit": transit,
                    "blocked": 0,
                    "quality": 0,
                    "material": material,
                    "plant": plant,
                    "timestamp": datetime.now(tz=_IST).isoformat()
                }
            except Exception as e:
                logger.warning(f"REST stock lookup failed for {material}: {e}")

        return {
            "unrestricted": 0.0,
            "transit": 0.0,
            "blocked": 0, "quality": 0,
            "material": material, "plant": plant,
            "timestamp": datetime.now(tz=_IST).isoformat()
        }

    def get_po_details(self, po_number: str) -> dict:
        """Returns PO header + line item details."""
        if SIMULATE:
            data = _SIM_PO.get(po_number, {
                "material": "MAT-UNKNOWN", "plant": "1000",
                "quantity": 0, "description": "Unknown", "owner": "",
            })
            return {**data, "po_number": po_number}
        
        if self.api:
            try:
                report = self.api.execute_report("zme3l")
                rows = report.get("rows", [])
                for row in rows:
                    if str(row.get("Purchase Order", "")) == po_number:
                        return {
                            "po_number": po_number,
                            "material": row.get("Material", ""),
                            "plant": row.get("Plant", ""),
                            "quantity": float(row.get("Quantity", 0)),
                            "description": row.get("Material Name", ""),
                            "owner": row.get("Owner", "")
                        }
            except Exception as e:
                logger.warning(f"REST PO lookup failed for {po_number}: {e}")

        return {
            "po_number": po_number,
            "material": "MAT-UNKNOWN", "plant": "1000",
            "quantity": 0, "description": "Unknown", "owner": "",
        }

    def list_open_pos(self) -> list:
        """Returns list of all open PO numbers to process."""
        if SIMULATE:
            return list(_SIM_PO.keys())
        
        if self.api:
            try:
                report = self.api.execute_report("zme3l")
                return [str(row.get("Purchase Order")) for row in report.get("rows", []) if row.get("Purchase Order")]
            except Exception as e:
                logger.error(f"REST PO list failed: {e}")
        
        return []

