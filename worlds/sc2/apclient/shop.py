"""
Rules of the client's shop. This file doesn't communicate with the server or the game;
see `SC2Context` in client.py for that.

The shop's state is split into two data storage entries on the server:
* Offers: `{"roll": <missions beaten when the offers were made>, "items": [<item ID>, ...]}`
* Purchases: `[[<purchase number>, "<roll>:<slot>", <item ID>, <price paid>], ...]`

Clients only ever append to the purchases. If several clients of the same slot buy something at the same time,
their purchases have the same number. Every client then counts the first one and ignores the others,
so credits can't be spent twice.

Credits are never stored. They're calculated from beaten missions, received items, and purchases.
"""
from collections import Counter
from typing import TYPE_CHECKING, Any, Iterable, Mapping
from dataclasses import dataclass, field
import enum
import random

from ..item import item_names, item_parents, item_tables
from ..item.shop_prices import get_shop_category, get_shop_price
from ..options import ShopStock

if TYPE_CHECKING:
    from ..slot_data_config import ShopSlotData


CREDITS_ID = item_tables.item_table[item_names.CREDITS].code


class OfferStatus(enum.Enum):
    AVAILABLE = enum.auto()
    TOO_EXPENSIVE = enum.auto()
    SOLD = enum.auto()
    ALREADY_OWNED = enum.auto()
    """All copies of the item were found or bought after it was offered"""


@dataclass
class _ParentRuleOptions:
    """Stands in for the world options used by item parent rules, which aren't available in the client"""
    @dataclass
    class Value:
        value: int
    enable_morphling: Value


@dataclass
class Shop:
    slot_data: 'ShopSlotData'
    seed: str
    """Must be the same for every client connected to the same slot"""
    enable_morphling: int = 0
    received: Counter[int] = field(default_factory=Counter)
    missions_beaten: int = 0
    offers: dict[str, Any] | None = None
    purchases: dict[str, tuple[int, int]] = field(default_factory=dict)
    """Counted purchases in order. Purchase key -> item ID and price paid"""

    def __post_init__(self) -> None:
        self.stock: dict[int, int] = {int(item_id): amount for item_id, amount in self.slot_data["stock"].items()}
        self.filler: set[int] = set(self.slot_data["filler"]).difference(self.stock)

    # Credits and owned items

    def bought(self) -> Counter[int]:
        return Counter(item_id for item_id, _ in self.purchases.values())

    def extra_items(self) -> Counter[int]:
        """Bought items the player should have in addition to the received ones"""
        bought = self.bought()
        if self.slot_data["stock_type"] == ShopStock.option_in_multiworld:
            for item_id, amount in bought.items():
                if item_id in self.stock:
                    # Copies found after all others were found or bought are replaced by credits
                    bought[item_id] = max(0, min(amount, self.stock[item_id] - self.received[item_id]))
        return +bought

    def replaced_items(self) -> Counter[int]:
        """Received items that turned into credits because they were bought before"""
        return self.bought() - self.extra_items()

    def credits(self) -> int:
        credit_items = self.received[CREDITS_ID] + self.replaced_items().total()
        return (
            self.missions_beaten * self.slot_data["credits_per_mission"]
            + credit_items * self.slot_data["credits_per_item"]
            - sum(price for _, price in self.purchases.values())
        )

    # Offers

    def amount_left(self, item_id: int) -> int:
        """How many more copies of a stocked item can be sold"""
        amount = self.stock[item_id] - self.bought()[item_id]
        if self.slot_data["stock_type"] == ShopStock.option_in_multiworld:
            amount -= self.received[item_id]
        return amount

    def get_sellable_items(self) -> dict[str, list[int]]:
        """Items that can be offered right now, by category"""
        owned = self.received + self.extra_items()
        owned_names = {
            item_tables.lookup_id_to_name[item_id] for item_id in owned if item_id in item_tables.lookup_id_to_name
        }
        rule_options = _ParentRuleOptions(_ParentRuleOptions.Value(self.enable_morphling))
        result: dict[str, list[int]] = {}
        for item_id in sorted(self.stock.keys() | self.filler):
            item_name = item_tables.lookup_id_to_name.get(item_id)
            if item_name is None:
                continue
            category = get_shop_category(item_name)
            if category is None or self.slot_data["category_weights"].get(category, 0) <= 0:
                continue
            if item_id in self.stock and self.amount_left(item_id) <= 0:
                continue
            parent = item_tables.item_table[item_name].parent
            if (parent is not None
                and not item_parents.parent_present[parent](owned_names, rule_options)  # type: ignore[arg-type]
            ):
                continue
            result.setdefault(category, []).append(item_id)
        return result

    def needs_new_offers(self) -> bool:
        return self.offers is None or self.offers["roll"] < self.missions_beaten

    def create_offers(self) -> dict[str, Any]:
        """Picks a category for each slot, then an item from that category. Never offers the same item twice."""
        rng = random.Random(f"{self.seed}:{self.missions_beaten}")
        sellable = self.get_sellable_items()
        items: list[int] = []
        while sellable and len(items) < self.slot_data["slots"]:
            categories = list(sellable)
            weights = [self.slot_data["category_weights"][category] for category in categories]
            category = rng.choices(categories, weights)[0]
            items.append(sellable[category].pop(rng.randrange(len(sellable[category]))))
            if not sellable[category]:
                del sellable[category]
        return {"roll": self.missions_beaten, "items": items}

    def purchase_key(self, slot: int) -> str:
        assert self.offers is not None
        return f"{self.offers['roll']}:{slot}"

    def get_item(self, slot: int) -> int:
        """The item offered in a slot, or the item that was bought from it"""
        assert self.offers is not None
        purchase = self.purchases.get(self.purchase_key(slot))
        if purchase is not None:
            return purchase[0]
        return self.offers["items"][slot]

    def get_price(self, slot: int) -> int:
        """The price of the item in a slot, or the price that was paid for it"""
        assert self.offers is not None
        purchase = self.purchases.get(self.purchase_key(slot))
        if purchase is not None:
            return purchase[1]
        return get_shop_price(item_tables.lookup_id_to_name[self.offers["items"][slot]])

    def get_status(self, slot: int) -> OfferStatus:
        assert self.offers is not None
        item_id: int = self.offers["items"][slot]
        if self.purchase_key(slot) in self.purchases:
            return OfferStatus.SOLD
        if item_id in self.stock and self.amount_left(item_id) <= 0:
            return OfferStatus.ALREADY_OWNED
        if self.get_price(slot) > self.credits():
            return OfferStatus.TOO_EXPENSIVE
        return OfferStatus.AVAILABLE

    def create_purchase(self, slot: int) -> list[Any]:
        """The entry to append to the purchases in data storage"""
        assert self.offers is not None
        return [len(self.purchases), self.purchase_key(slot), self.offers["items"][slot], self.get_price(slot)]

    def load_offers(self, value: Mapping[str, Any] | None) -> None:
        self.offers = dict(value) if value else None

    def load_purchases(self, value: Iterable[list[Any]] | None) -> None:
        self.purchases = {}
        for number, purchase_key, item_id, price in value or ():
            # Any other number means that the buyer didn't know about an earlier purchase yet
            if number == len(self.purchases) and purchase_key not in self.purchases:
                self.purchases[purchase_key] = (item_id, price)
