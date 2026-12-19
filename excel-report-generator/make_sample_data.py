#!/usr/bin/env python3
"""Create a reproducible fake sales dataset for trying out the report generator."""
import random
from datetime import date, timedelta
from pathlib import Path

import pandas as pd

random.seed(42)

REGIONS = ["North", "South", "East", "West"]
PRODUCTS = {"Laptop": 55000, "Phone": 22000, "Tablet": 18000, "Headphones": 3500, "Monitor": 12000}
PEOPLE = ["Asha", "Ravi", "Meera", "Karthik", "Sneha", "Arjun"]


def main(rows: int = 300, out: str = "sample_data/sales.csv"):
    start = date(2026, 1, 1)
    records = []
    for _ in range(rows):
        product = random.choice(list(PRODUCTS))
        units = random.randint(1, 9)
        price = PRODUCTS[product] * random.uniform(0.92, 1.08)
        records.append(
            {
                "Date": start + timedelta(days=random.randint(0, 333)),
                "Region": random.choice(REGIONS),
                "Product": product,
                "Salesperson": random.choice(PEOPLE),
                "Units": units,
                "Revenue": round(units * price, 2),
            }
        )
    df = pd.DataFrame(records).sort_values("Date")
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(out, index=False)
    print(f"Wrote {len(df)} rows to {out}")


if __name__ == "__main__":
    main()
