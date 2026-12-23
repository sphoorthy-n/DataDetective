import argparse
from datetime import date
from pathlib import Path
from typing import Literal

import numpy as np
import pandas as pd
from pydantic import BaseModel, ConfigDict

from config.settings import ROOT
from database.connection import connect_owner

DEFAULT_SCENARIO = ROOT / "data" / "scenarios" / "november_decline.json"

# Parents before children, so foreign keys hold while loading.
TABLES = ["products", "product_costs", "customers", "orders", "order_items", "shipments", "returns"]

# category: (price range, cost as a share of price, return probability, demand share)
CATEGORIES = {
    "Electronics": ((600, 2400), 0.68, 0.06, 0.22),
    "Home": ((300, 1600), 0.58, 0.04, 0.22),
    "Fashion": ((300, 1500), 0.50, 0.11, 0.24),
    "Beauty": ((150, 800), 0.48, 0.03, 0.18),
    "Sports": ((250, 1500), 0.57, 0.05, 0.14),
}
PRODUCT_NAMES = {
    "Electronics": ["Wireless Earbuds", "Power Bank", "Bluetooth Speaker", "Smart Band",
                    "USB-C Hub", "Webcam", "Wireless Mouse", "Keyboard", "Desk Lamp", "Fast Charger"],
    "Home": ["Bedsheet Set", "Cookware Pan", "Storage Rack", "Wall Clock", "Curtain Pair",
             "Dinner Set", "Table Runner", "Cushion Set", "Water Bottle", "Knife Set"],
    "Fashion": ["Denim Jacket", "Cotton Shirt", "Running Tee", "Kurta", "Leather Belt",
                "Sneakers", "Handbag", "Sunglasses", "Wool Scarf", "Chinos"],
    "Beauty": ["Face Serum", "Sunscreen", "Hair Oil", "Lipstick", "Body Lotion",
               "Shampoo", "Face Wash", "Perfume", "Beard Kit", "Clay Mask"],
    "Sports": ["Yoga Mat", "Dumbbell Pair", "Skipping Rope", "Cricket Bat", "Football",
               "Gym Bag", "Resistance Bands", "Badminton Racket", "Knee Support", "Cycling Gloves"],
}
# region: (share of orders, average shipping cost per order)
REGIONS = {"North": (0.30, 115), "South": (0.28, 105), "East": (0.20, 135), "West": (0.22, 110)}
NEW_CUSTOMER_SHARE = 0.4


class Event(BaseModel):
    model_config = ConfigDict(extra="forbid")

    effect: Literal[
        "order_volume", "category_demand", "unit_cost",
        "shipping_cost", "discount_rate", "return_rate",
    ]
    start: date
    end: date | None = None  # inclusive
    multiplier: float
    category: Literal["Electronics", "Home", "Fashion", "Beauty", "Sports"] | None = None
    region: Literal["North", "South", "East", "West"] | None = None


class Scenario(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    description: str
    seed: int
    start: date
    months: int
    orders: int
    events: list[Event]

    def multiplier(self, effect: str, day: date, category: str | None = None,
                   region: str | None = None) -> float:
        result = 1.0
        for e in self.events:
            if (
                e.effect == effect
                and e.start <= day
                and (e.end is None or day <= e.end)
                and e.category in (None, category)
                and e.region in (None, region)
            ):
                result *= e.multiplier
        return result


def load_scenario(path: Path = DEFAULT_SCENARIO) -> Scenario:
    return Scenario.model_validate_json(Path(path).read_text())


def _products(rng: np.random.Generator) -> pd.DataFrame:
    rows = []
    for category, names in PRODUCT_NAMES.items():
        (low, high), cost_share, _, demand = CATEGORIES[category]
        popularity = rng.uniform(0.5, 1.5, len(names))
        popularity *= demand / popularity.sum()
        for name, weight in zip(names, popularity):
            price = round(rng.uniform(low, high), -1) - 1  # e.g. 749
            cost = round(price * cost_share * rng.uniform(0.94, 1.06), 2)
            rows.append((len(rows) + 1, name, category, price, cost, weight))
    return pd.DataFrame(
        rows, columns=["product_id", "name", "category", "list_price", "base_cost", "weight"]
    )


def _product_costs(products: pd.DataFrame, scenario: Scenario) -> pd.DataFrame:
    changes = {scenario.start}
    for e in scenario.events:
        if e.effect == "unit_cost":
            changes.add(e.start)
            if e.end:
                changes.add((pd.Timestamp(e.end) + pd.Timedelta(days=1)).date())
    rows = []
    for p in products.itertuples():
        previous = None
        for day in sorted(changes):
            cost = round(p.base_cost * scenario.multiplier("unit_cost", day, p.category), 2)
            if cost != previous:
                rows.append((p.product_id, day, cost))
            previous = cost
    return pd.DataFrame(rows, columns=["product_id", "effective_from", "unit_cost"])


def _order_dates(rng: np.random.Generator, scenario: Scenario) -> list[date]:
    end = pd.Timestamp(scenario.start) + pd.DateOffset(months=scenario.months, days=-1)
    calendar = [d.date() for d in pd.date_range(scenario.start, end)]
    weights = np.array([
        (1.15 if d.weekday() >= 5 else 1.0) * scenario.multiplier("order_volume", d)
        for d in calendar
    ])
    counts = rng.multinomial(scenario.orders, weights / weights.sum())
    return [d for d, n in zip(calendar, counts) for _ in range(n)]


def generate(scenario: Scenario) -> dict[str, pd.DataFrame]:
    rng = np.random.default_rng(scenario.seed)
    products = _products(rng)
    costs = _product_costs(products, scenario)
    cost_history = {
        pid: list(zip(g.effective_from, g.unit_cost)) for pid, g in costs.groupby("product_id")
    }
    catalog = list(products.itertuples())
    region_names = list(REGIONS)
    region_shares = [share for share, _ in REGIONS.values()]

    customers, orders, items, shipments, returns = [], [], [], [], []
    past_buyers: dict[str, list[int]] = {name: [] for name in REGIONS}
    demand_cache: dict[date, np.ndarray] = {}

    for order_id, day in enumerate(_order_dates(rng, scenario), start=1):
        region = str(rng.choice(region_names, p=region_shares))

        buyers = past_buyers[region]
        if not buyers or rng.random() < NEW_CUSTOMER_SHARE:
            customer_id = len(customers) + 1
            customers.append((customer_id, day, region))
            buyers.append(customer_id)
        else:
            customer_id = buyers[rng.integers(len(buyers))]
        orders.append((order_id, f"ORD-{order_id:06d}", customer_id, day, region))

        if day not in demand_cache:
            w = np.array([
                p.weight * scenario.multiplier("category_demand", day, p.category)
                for p in catalog
            ])
            demand_cache[day] = w / w.sum()
        lines = rng.choice([1, 2, 3], p=[0.70, 0.22, 0.08])
        units = 0
        for i in rng.choice(len(catalog), size=lines, replace=False, p=demand_cache[day]):
            p = catalog[i]
            item_id = len(items) + 1
            quantity = int(rng.choice([1, 2, 3], p=[0.85, 0.12, 0.03]))
            units += quantity
            gross = quantity * p.list_price

            # Roughly 40% of lines are on promotion.
            rate = rng.uniform(0.05, 0.25) if rng.random() < 0.4 else 0.0
            rate *= scenario.multiplier("discount_rate", day, p.category, region)
            discount = round(gross * min(rate, 0.9), 2)

            unit_cost = [c for start, c in cost_history[p.product_id] if start <= day][-1]
            items.append((item_id, order_id, p.product_id, quantity, p.list_price,
                          discount, unit_cost))

            return_probability = CATEGORIES[p.category][2] * scenario.multiplier(
                "return_rate", day, p.category, region
            )
            if rng.random() < return_probability:
                returned_on = (pd.Timestamp(day) + pd.Timedelta(days=int(rng.integers(3, 21)))).date()
                returns.append((len(returns) + 1, item_id, returned_on, quantity,
                                round(gross - discount, 2), bool(rng.random() < 0.8)))

        shipping = (REGIONS[region][1] + 12 * (units - 1)) * rng.uniform(0.85, 1.15)
        shipping *= scenario.multiplier("shipping_cost", day, region=region)
        shipments.append((order_id, order_id, round(shipping, 2)))

    return {
        "products": products[["product_id", "name", "category", "list_price"]],
        "product_costs": costs,
        "customers": pd.DataFrame(
            customers, columns=["customer_id", "first_order_date", "region"]),
        "orders": pd.DataFrame(
            orders, columns=["order_id", "order_number", "customer_id", "order_date", "region"]),
        "order_items": pd.DataFrame(
            items, columns=["order_item_id", "order_id", "product_id", "quantity",
                            "unit_price", "discount_amount", "unit_cost"]),
        "shipments": pd.DataFrame(
            shipments, columns=["shipment_id", "order_id", "shipping_cost"]),
        "returns": pd.DataFrame(
            returns, columns=["return_id", "order_item_id", "return_date", "quantity",
                              "refund_amount", "restocked"]),
    }


def load(tables: dict[str, pd.DataFrame]) -> None:
    schema = (ROOT / "database" / "schema.sql").read_text()
    with connect_owner() as conn, conn.cursor() as cur:
        cur.execute(schema)
        cur.execute(f"TRUNCATE {', '.join(TABLES)}")
        for name in TABLES:
            frame = tables[name]
            with cur.copy(f"COPY {name} ({', '.join(frame.columns)}) FROM STDIN") as copy:
                for row in frame.astype(object).itertuples(index=False):
                    copy.write_row([None if pd.isna(v) else v for v in row])


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("scenario", nargs="?", type=Path, default=DEFAULT_SCENARIO)
    scenario = load_scenario(parser.parse_args().scenario)
    tables = generate(scenario)
    load(tables)
    print(f"Loaded scenario '{scenario.name}':")
    for name in TABLES:
        print(f"  {name:<14}{len(tables[name]):>7,}")


if __name__ == "__main__":
    main()
