"""A quiet market: nobody shops by themselves and nothing goes wrong unless a test says so."""

import pytest

from commerce_world import DAY, HOUR, Config, create_world, inventory, orders
from commerce_world.config import Anomalies, Customers


def quiet_config(**anomalies) -> Config:
    off = {name: 0.0 for name in Anomalies.model_fields}
    return Config(customer_count=12,
                  customers=Customers(daily_shopping_probability=0.0, life_change_probability=0.0),
                  synthetic_anomalies=Anomalies(**(off | anomalies)))


class Market:
    def __init__(self, world):
        self.world, self.s = world, world.s
        self.merchant = self.s.merchants["M-1"]
        self.customer = self.s.customers["C-0001"]
        self.customer.balance = 10_000_000
        self.customer.profile = "normal"
        self.skus = list(self.merchant.listings)

    def order(self, *items, customer=None):
        customer = customer or self.customer
        return orders.place_order(self.world, customer.id, self.merchant.id, list(items) or [(self.skus[0], 1)])

    def run(self, days=0, hours=0):
        self.world.advance(int(days * DAY + hours * HOUR))

    def deliver(self, *items):
        order = self.order(*items)
        self.world.run_until(lambda w: all(f.status == "delivered" for f in orders.fulfillments(w, order)),
                             self.world.now + 15 * DAY)
        return order

    def fulfillments(self, order):
        return orders.fulfillments(self.world, order)

    def stock(self, sku):
        return inventory.available(self.world, self.merchant.id, sku)

    def physical(self):
        return len(self.s.units)


@pytest.fixture
def market_factory():
    def build(**anomalies):
        return Market(create_world(quiet_config(**anomalies), seed=7))
    return build


@pytest.fixture
def market(market_factory):
    return market_factory()
