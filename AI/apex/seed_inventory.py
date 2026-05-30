"""Seed initial LiveStock MIS data into the Redis-backed StockMonitor.

Run from the apex/ directory:
    python seed_inventory.py
"""
import sys
import os

sys.path.insert(0, os.path.dirname(__file__))

from engines.stock_monitor import StockMonitor

SEED_STOCK = [
    {"brand": "Alpha", "model": "A1",  "category": "Tractor",    "qty": 0,  "threshold": 20},
    {"brand": "Alpha", "model": "A3",  "category": "Tractor",    "qty": 45, "threshold": 25},
    {"brand": "Alpha", "model": "A7",  "category": "Harvester",  "qty": 8,  "threshold": 15},
    {"brand": "Bravo", "model": "B2",  "category": "Cultivator", "qty": 60, "threshold": 10},
    {"brand": "Bravo", "model": "B3",  "category": "Cultivator", "qty": 8,  "threshold": 15},
    {"brand": "Bravo", "model": "B7",  "category": "Tiller",     "qty": 30, "threshold": 10},
    {"brand": "Delta", "model": "D2",  "category": "Sprayer",    "qty": 0,  "threshold": 10},
    {"brand": "Delta", "model": "D4",  "category": "Sprayer",    "qty": 22, "threshold": 10},
    {"brand": "Delta", "model": "D5",  "category": "Harvester",  "qty": 0,  "threshold": 15},
    {"brand": "Omega", "model": "O4",  "category": "Tractor",    "qty": 5,  "threshold": 20},
    {"brand": "Omega", "model": "O9",  "category": "Plough",     "qty": 18, "threshold": 10},
    {"brand": "Omega", "model": "O12", "category": "Plough",     "qty": 74, "threshold": 15},
]

if __name__ == "__main__":
    monitor = StockMonitor()  # in-memory if Redis not available
    for row in SEED_STOCK:
        result = monitor.upsert_stock(**row)
        print(f"Seeded {row['brand']}-{row['model']}: {result['status']}")
    print(f"\nSeeded {len(SEED_STOCK)} stock items.")
