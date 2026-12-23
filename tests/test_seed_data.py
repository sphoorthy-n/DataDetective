import pandas as pd
import pytest
from pydantic import ValidationError

from database.seed_data import Event, generate, load_scenario


@pytest.fixture(scope="module")
def tables():
    return generate(load_scenario())


def test_same_seed_gives_same_data(tables):
    again = generate(load_scenario())
    for name, frame in tables.items():
        pd.testing.assert_frame_equal(frame, again[name])


def test_dataset_size(tables):
    assert len(tables["orders"]) == 10_000
    assert len(tables["products"]) == 50
    assert tables["products"]["category"].nunique() == 5
    assert tables["orders"]["region"].nunique() == 4
    assert pd.to_datetime(tables["orders"]["order_date"]).dt.to_period("M").nunique() == 12


def test_customers_match_their_orders(tables):
    orders = tables["orders"]
    customers = tables["customers"].set_index("customer_id")
    first_orders = orders.groupby("customer_id")["order_date"].min()
    assert (first_orders == customers["first_order_date"]).all()
    assert (orders["region"] == orders["customer_id"].map(customers["region"])).all()


def test_repeat_buyers_are_realistic(tables):
    orders_per_customer = tables["orders"].groupby("customer_id").size()
    assert 0.4 < (orders_per_customer > 1).mean() < 0.8
    assert orders_per_customer.max() < 30


def test_cost_event_only_changes_its_category(tables):
    costs = tables["product_costs"].merge(tables["products"], on="product_id")
    changed = costs[costs["effective_from"] > load_scenario().start]
    assert set(changed["category"]) == {"Electronics", "Home"}


def test_misspelled_effect_is_rejected():
    with pytest.raises(ValidationError):
        Event(effect="unit_csot", start="2026-11-01", multiplier=1.2)
