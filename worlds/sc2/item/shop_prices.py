"""
Prices of items in the client's shop.
Edit ITEM_PRICES to make a single item cheaper or more expensive than the rest of its category.
Prices are read by the client, so changes apply to existing worlds after restarting the client.
Items that were already bought keep the price that was paid for them.
"""
from . import item_names, item_tables
from ..tables import ShopCategories


CATEGORY_PRICES: dict[str, int] = {
    ShopCategories.UNITS: 500,
    ShopCategories.UNIT_UPGRADES: 200,
    ShopCategories.HERO_UPGRADES: 350,
    ShopCategories.GLOBAL_UPGRADES: 300,
    ShopCategories.WEAPON_ARMOR: 250,
    ShopCategories.SPEAR_OF_ADUN: 350,
    ShopCategories.FILLER: 50,
}

ITEM_PRICES: dict[str, int] = {
    # Overrides the category price, for example:
    # item_names.PREDATOR: 100,
    # item_names.PROGRESSIVE_ZERG_FLYER_ATTACK: 300,
}

CLASS_TO_CATEGORY: dict[str, str] = {
    item_tables.TERRAN_UNIT: ShopCategories.UNITS,
    item_tables.ZERG_UNIT: ShopCategories.UNITS,
    item_tables.PROTOSS_UNIT: ShopCategories.UNITS,
    item_tables.TERRAN_BUILDING: ShopCategories.UNITS,
    item_tables.ZERG_BUILDING: ShopCategories.UNITS,
    item_tables.PROTOSS_BUILDING: ShopCategories.UNITS,
    item_tables.TERRAN_MERCENARY: ShopCategories.UNITS,
    item_tables.ZERG_MERCENARY: ShopCategories.UNITS,
    item_tables.TERRAN_TECHNOLOGY: ShopCategories.UNIT_UPGRADES,
    item_tables.ZERG_TECHNOLOGY: ShopCategories.UNIT_UPGRADES,
    item_tables.PROTOSS_TECHNOLOGY: ShopCategories.UNIT_UPGRADES,
    item_tables.TERRAN_WA_UPGRADE: ShopCategories.WEAPON_ARMOR,
    item_tables.ZERG_WA_UPGRADE: ShopCategories.WEAPON_ARMOR,
    item_tables.PROTOSS_WA_UPGRADE: ShopCategories.WEAPON_ARMOR,
    item_tables.TERRAN_GLOBAL: ShopCategories.GLOBAL_UPGRADES,
    item_tables.ZERG_GLOBAL: ShopCategories.GLOBAL_UPGRADES,
    item_tables.PROTOSS_GLOBAL: ShopCategories.GLOBAL_UPGRADES,
    item_tables.SPEAR_OF_ADUN: ShopCategories.SPEAR_OF_ADUN,
    item_tables.KERRIGAN_UPGRADE: ShopCategories.HERO_UPGRADES,
    item_tables.NOVA_UPGRADE: ShopCategories.HERO_UPGRADES,
    item_tables.ARTANIS_UPGRADE: ShopCategories.HERO_UPGRADES,
    item_tables.USER_FILLER: ShopCategories.FILLER,
}


def get_shop_category(item_name: str) -> str | None:
    """Returns None if the item can never be sold"""
    if item_name == item_names.CREDITS:
        return None
    item_data = item_tables.item_table[item_name]
    category = CLASS_TO_CATEGORY.get(item_data.user_class)
    if category == ShopCategories.UNIT_UPGRADES and item_data.parent is None:
        # Upgrades that don't belong to an unlockable unit, such as SCV upgrades
        return ShopCategories.GLOBAL_UPGRADES
    return category


def get_shop_price(item_name: str) -> int:
    if item_name in ITEM_PRICES:
        return ITEM_PRICES[item_name]
    category = get_shop_category(item_name)
    assert category is not None, f"{item_name} cannot be sold"
    return CATEGORY_PRICES[category]
