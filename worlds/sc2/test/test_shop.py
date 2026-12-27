import unittest
from collections import Counter

from .test_base import Sc2SetupTestBase
from .. import options
from ..apclient.shop import CREDITS_ID, OfferStatus, Shop
from ..item import item_groups, item_icons, item_names, item_tables, shop_prices
from ..slot_data_config import count_items_in_multiworld
from ..tables import ShopCategories


def get_id(item_name: str) -> int:
    return item_tables.item_table[item_name].code


def make_shop(
    stock: dict[str, int],
    stock_type: int = options.ShopStock.option_in_multiworld,
    filler: tuple[str, ...] = (),
    slots: int = 5,
    category_weights: dict[str, int] | None = None,
    received: tuple[str, ...] = (),
    missions_beaten: int = 0,
) -> Shop:
    return Shop(
        slot_data={
            "slots": slots,
            "stock_type": stock_type,
            "category_weights": category_weights or dict(options.ShopCategoryWeights.default),
            "credits_per_mission": 100,
            "credits_per_item": 50,
            "stock": {str(get_id(name)): amount for name, amount in stock.items()},
            "filler": [get_id(name) for name in filler],
        },
        seed="test",
        received=Counter(get_id(name) for name in received),
        missions_beaten=missions_beaten,
    )


def buy(shop: Shop, item_name: str, price: int = 0) -> None:
    shop.purchases[f"test:{len(shop.purchases)}"] = (get_id(item_name), price)


class TestShopRules(unittest.TestCase):
    def test_credits_come_from_missions_and_items_minus_purchases(self) -> None:
        shop = make_shop({item_names.MARINE: 1}, received=(item_names.CREDITS,) * 3, missions_beaten=4)
        self.assertEqual(shop.credits(), 4 * 100 + 3 * 50)
        buy(shop, item_names.MARINE, 500)
        self.assertEqual(shop.credits(), 50)

    def test_bought_item_turns_into_credits_when_found(self) -> None:
        shop = make_shop({item_names.MARINE: 1})
        buy(shop, item_names.MARINE)
        self.assertEqual(shop.extra_items(), Counter([get_id(item_names.MARINE)]))
        self.assertEqual(shop.credits(), 0)
        shop.received[get_id(item_names.MARINE)] += 1
        self.assertEqual(shop.extra_items(), Counter())
        self.assertEqual(shop.credits(), 50)

    def test_only_last_copy_of_progressive_item_turns_into_credits(self) -> None:
        item_name = item_names.PROGRESSIVE_TERRAN_INFANTRY_WEAPON
        item_id = get_id(item_name)
        shop = make_shop({item_name: 3})
        buy(shop, item_name)
        for received, expected_owned, expected_credits in ((0, 1, 0), (1, 2, 0), (2, 3, 0), (3, 3, 50)):
            with self.subTest(received=received):
                shop.received[item_id] = received
                self.assertEqual((shop.received + shop.extra_items())[item_id], expected_owned)
                self.assertEqual(shop.credits(), expected_credits)

    def test_left_out_items_never_turn_into_credits(self) -> None:
        item_name = item_names.PROGRESSIVE_TERRAN_INFANTRY_WEAPON
        shop = make_shop({item_name: 1}, options.ShopStock.option_left_out, received=(item_name,) * 2)
        self.assertEqual(shop.amount_left(get_id(item_name)), 1)
        buy(shop, item_name)
        self.assertEqual(shop.extra_items()[get_id(item_name)], 1)
        self.assertEqual(shop.credits(), 0)
        self.assertEqual(shop.amount_left(get_id(item_name)), 0)

    def test_bought_filler_never_turns_into_credits(self) -> None:
        shop = make_shop({}, filler=(item_names.STARTING_MINERALS,), received=(item_names.STARTING_MINERALS,) * 5)
        buy(shop, item_names.STARTING_MINERALS)
        buy(shop, item_names.STARTING_MINERALS)
        self.assertEqual(shop.extra_items()[get_id(item_names.STARTING_MINERALS)], 2)
        self.assertEqual(shop.credits(), 0)
        self.assertIn(ShopCategories.FILLER, shop.get_sellable_items())

    def test_unit_upgrades_need_received_or_bought_unit(self) -> None:
        shop = make_shop({item_names.MARINE: 1, item_names.MARINE_COMBAT_SHIELD: 1})
        self.assertNotIn(ShopCategories.UNIT_UPGRADES, shop.get_sellable_items())
        shop.received[get_id(item_names.MARINE)] = 1
        self.assertIn(ShopCategories.UNIT_UPGRADES, shop.get_sellable_items())
        shop.received.clear()
        buy(shop, item_names.MARINE)
        self.assertIn(ShopCategories.UNIT_UPGRADES, shop.get_sellable_items())

    def test_disabled_categories_are_not_sold(self) -> None:
        shop = make_shop(
            {item_names.MARINE: 1},
            filler=(item_names.STARTING_MINERALS,),
            category_weights={ShopCategories.UNITS: 0, ShopCategories.FILLER: 1},
        )
        self.assertEqual(shop.create_offers()["items"], [get_id(item_names.STARTING_MINERALS)])

    def test_offers_are_repeatable_and_change_with_missions_beaten(self) -> None:
        stock = {name: 1 for name in item_groups.terran_units}
        shop = make_shop(stock)
        first_offers = shop.create_offers()
        self.assertEqual(len(first_offers["items"]), 5)
        self.assertEqual(len(set(first_offers["items"])), 5)
        self.assertEqual(first_offers, make_shop(stock).create_offers())
        shop.load_offers(first_offers)
        self.assertFalse(shop.needs_new_offers())
        shop.missions_beaten = 1
        self.assertTrue(shop.needs_new_offers())
        self.assertNotEqual(first_offers["items"], shop.create_offers()["items"])

    def test_offer_status(self) -> None:
        shop = make_shop({item_names.MARINE: 1})
        shop.load_offers(shop.create_offers())
        price = shop_prices.get_shop_price(item_names.MARINE)
        self.assertEqual(shop.get_status(0), OfferStatus.TOO_EXPENSIVE)
        shop.missions_beaten = price // 100
        self.assertEqual(shop.get_status(0), OfferStatus.AVAILABLE)
        shop.load_purchases([shop.create_purchase(0)])
        self.assertEqual(shop.get_status(0), OfferStatus.SOLD)
        self.assertEqual(shop.credits(), 0)
        shop.load_purchases([])
        shop.received[get_id(item_names.MARINE)] = 1
        self.assertEqual(shop.get_status(0), OfferStatus.ALREADY_OWNED)


class TestShopTables(unittest.TestCase):
    def test_simultaneous_purchases_only_count_the_first(self) -> None:
        shop = make_shop({item_names.MARINE: 1, item_names.ZEALOT: 1}, missions_beaten=5)
        shop.load_offers(shop.create_offers())
        first, second = shop.create_purchase(0), shop.create_purchase(1)
        self.assertEqual(first[0], second[0])

        shop.load_purchases([first, second])
        self.assertEqual(list(shop.purchases), [first[1]])
        self.assertEqual(shop.credits(), 0)
        self.assertEqual(shop.get_status(1), OfferStatus.TOO_EXPENSIVE)

        # The ignored purchase doesn't get in the way of buying the item later
        shop.missions_beaten = 10
        retry = shop.create_purchase(1)
        shop.load_purchases([first, second, retry])
        self.assertEqual(list(shop.purchases), [first[1], second[1]])
        self.assertEqual(shop.credits(), 0)

    def test_all_categories_have_prices(self) -> None:
        self.assertEqual(set(shop_prices.CATEGORY_PRICES), set(ShopCategories.ALL_CATEGORIES))

    def test_all_item_classes_have_a_category_or_are_unsold(self) -> None:
        unsold = {item_tables.USER_TRAP, item_tables.USER_KEY}
        for item_name, item_data in item_tables.item_table.items():
            if item_data.user_class not in unsold:
                self.assertIn(item_data.user_class, shop_prices.CLASS_TO_CATEGORY, item_name)

    def test_price_overrides_are_for_sold_items(self) -> None:
        for item_name in shop_prices.ITEM_PRICES:
            self.assertIsNotNone(shop_prices.get_shop_category(item_name), item_name)

    def test_icons_are_for_existing_items(self) -> None:
        for item_name in item_icons.ITEM_ICONS:
            self.assertIn(item_name, item_tables.item_table)

    def test_icon_falls_back_to_parent(self) -> None:
        self.assertNotIn(item_names.MARINE_MEDPACK, item_icons.ITEM_ICONS)
        self.assertEqual(
            item_icons.get_item_icon(item_names.MARINE_MEDPACK), item_icons.get_item_icon(item_names.MARINE)
        )


class TestShopGeneration(Sc2SetupTestBase):
    def test_disabled_shop_adds_nothing(self) -> None:
        self.generate_world({'filler_percentage': 70})
        self.fill_after_generation()
        self.assertNotIn(item_names.CREDITS, [item.name for item in self.multiworld.itempool])
        self.assertNotIn('shop', self.world.fill_slot_data())

    def test_multiworld_stock_matches_placed_items(self) -> None:
        self.generate_world({
            'enable_shop': True,
            'filler_percentage': 30,
            'filler_items_distribution': {item_names.CREDITS: 1, item_names.STARTING_MINERALS: 1},
            'start_inventory': {item_names.MARINE: 1},
        })
        self.fill_after_generation()
        items = count_items_in_multiworld(self.world)
        self.assertGreater(items[item_names.CREDITS], 0)
        self.assertEqual(items[item_names.MARINE], 1)
        shop_data = self.world.fill_slot_data()['shop']
        for item_id, amount in shop_data['stock'].items():
            self.assertEqual(items[item_tables.lookup_id_to_name[int(item_id)]], amount)
        self.assertNotIn(str(CREDITS_ID), shop_data['stock'])
        self.assertEqual(shop_data['filler'], [get_id(item_names.STARTING_MINERALS)])

    def test_left_out_stock_respects_item_limits_and_exclusions(self) -> None:
        self.generate_world({
            'enable_shop': True,
            'shop_stock': 'left_out',
            'mission_order': 'mini_campaign',
            'excluded_items': {item_names.MARINE: 1},
        })
        self.fill_after_generation()
        items = count_items_in_multiworld(self.world)
        stock = self.world.fill_slot_data()['shop']['stock']
        self.assertTrue(stock)
        self.assertNotIn(str(get_id(item_names.MARINE)), stock)
        for item_id, amount in stock.items():
            item_name = item_tables.lookup_id_to_name[int(item_id)]
            quantity = item_tables.item_table[item_name].quantity
            if quantity:
                self.assertLessEqual(items[item_name] + amount, quantity, item_name)
