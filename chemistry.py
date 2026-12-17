"""Chemistry data, reaction engine, and mission generator for Chem-Lab Chaos."""

from dataclasses import dataclass
import random
from typing import Dict, List, Optional, Tuple


Color = Tuple[int, int, int]


@dataclass(frozen=True)
class Recipe:
    product: str
    yield_amount: int
    ingredients: Dict[str, int]
    min_temp: Optional[float] = None  # Kelvin; None means any temperature


# Base reagents available directly in the dispenser sidebar
BASE_CHEMICALS: Dict[str, Dict[str, object]] = {
    "Aluminium": {"color": (192, 198, 206), "type": "Metallic"},
    "Carbon": {"color": (42, 46, 54), "type": "Crystalline"},
    "Chlorine": {"color": (198, 238, 40), "type": "Gaseous"},
    "Copper": {"color": (198, 122, 58), "type": "Metallic"},
    "Fluorine": {"color": (245, 240, 130), "type": "Gaseous"},
    "Gold": {"color": (250, 208, 44), "type": "Metallic"},
    "Hydrogen": {"color": (195, 218, 255), "type": "Gaseous"},
    "Iodine": {"color": (118, 56, 24), "type": "Crystalline"},
    "Iron": {"color": (156, 152, 146), "type": "Metallic"},
    "Lithium": {"color": (212, 218, 224), "type": "Alkali"},
    "Mercury": {"color": (166, 174, 184), "type": "Liquid Metal"},
    "Phosphorus": {"color": (242, 96, 86), "type": "Powdery"},
    "Potassium": {"color": (176, 170, 196), "type": "Alkali"},
    "Radium": {"color": (52, 245, 118), "type": "Radioactive"},
    "Silicon": {"color": (108, 124, 142), "type": "Crystalline"},
    "Silver": {"color": (228, 232, 238), "type": "Metallic"},
    "Sodium": {"color": (216, 222, 230), "type": "Alkali"},
    "Sulfur": {"color": (244, 224, 48), "type": "Powdery"},
    "Uranium": {"color": (92, 148, 86), "type": "Radioactive"},
    "Zinc": {"color": (144, 160, 170), "type": "Metallic"},
    "Oxygen": {"color": (136, 204, 255), "type": "Gaseous"},
    "Nitrogen": {"color": (174, 198, 222), "type": "Gaseous"},
    "Water": {"color": (46, 148, 255), "type": "Liquid"},
    "Sugar": {"color": (244, 242, 236), "type": "Crystalline"},
    "Ethanol": {"color": (196, 226, 236), "type": "Liquid"},
    "Plasma": {"color": (214, 72, 238), "type": "Exotic Gas"},
    # Reagents needed for Epinephrine, Space Lube, and Napalm recipes
    "Phenol": {"color": (232, 186, 196), "type": "Organic"},
    "Acetone": {"color": (182, 224, 230), "type": "Solvent"},
    "Hydroxide": {"color": (168, 232, 212), "type": "Basic"},
    "Fersilicite": {"color": (118, 218, 204), "type": "Mineral"},
    "Oil": {"color": (72, 62, 46), "type": "Organic"},
    "Welding Fuel": {"color": (112, 82, 54), "type": "Flammable"},
}

# Synthesized compounds created through reactions
SYNTHETIC_CHEMICALS: Dict[str, Dict[str, object]] = {
    "Sodium Chloride": {"color": (242, 246, 252), "type": "Salt"},
    "Hydrochloric Acid": {"color": (146, 196, 84), "type": "Acidic"},
    "Hydrofluoric Acid": {"color": (214, 242, 226), "type": "Acidic"},
    "Sulfuric Acid": {"color": (222, 114, 72), "type": "Acidic"},
    "Kelotane": {"color": (250, 216, 48), "type": "Medicinal"},
    "Flash Powder": {"color": (224, 220, 206), "type": "Explosive"},
    "Unstable Mutagen": {"color": (44, 242, 92), "type": "Mutagen"},
    "Calomel": {"color": (236, 238, 244), "type": "Purgative"},
    "Ammonia": {"color": (176, 242, 196), "type": "Basic"},
    "Hydrogen Peroxide": {"color": (186, 220, 255), "type": "Oxidizer"},
    "Space Lube": {"color": (38, 232, 244), "type": "Lubricant"},
    "Thermite": {"color": (152, 72, 32), "type": "Exothermic"},
    "Nitrous Oxide": {"color": (182, 206, 255), "type": "Anesthetic"},
    "Lye": {"color": (216, 224, 232), "type": "Basic"},
    "Fluorosurfactant": {"color": (246, 176, 186), "type": "Foaming Base"},
    "Silver Sulfadiazine": {"color": (236, 240, 255), "type": "Medicinal"},
    "Inaprovaline": {"color": (42, 196, 248), "type": "Medicinal"},
    "Bicaridine": {"color": (236, 56, 68), "type": "Medicinal"},
    "Dermaline": {"color": (252, 148, 36), "type": "Medicinal"},
    "Dylovene": {"color": (56, 226, 98), "type": "Medicinal"},
    "Dexalin": {"color": (52, 112, 252), "type": "Medicinal"},
    "Dexalin Plus": {"color": (38, 72, 216), "type": "Medicinal"},
    "Tricordrazine": {"color": (166, 76, 252), "type": "Medicinal"},
    "Epinephrine": {"color": (236, 202, 244), "type": "Medicinal"},
    "Spaceacillin": {"color": (198, 232, 218), "type": "Medicinal"},
    "Morphine": {"color": (146, 58, 168), "type": "Painkiller"},
    "Chlorine Trifluoride": {"color": (255, 76, 28), "type": "Pyrotechnic"},
    "Phlogiston": {"color": (255, 118, 28), "type": "Pyrotechnic"},
    "Napalm": {"color": (244, 82, 34), "type": "Pyrotechnic"},
    "Smoke": {"color": (154, 164, 176), "type": "Gaseous"},
    "Foam": {"color": (216, 232, 244), "type": "Physical"},
    "Cyanide": {"color": (36, 224, 212), "type": "Toxin"},
}

CHEMICAL_DATA: Dict[str, Dict[str, object]] = {
    **BASE_CHEMICALS,
    **SYNTHETIC_CHEMICALS,
}

BASE_CHEMICAL_NAMES: List[str] = list(BASE_CHEMICALS.keys())

RECIPES: List[Recipe] = [
    # Temperature-catalyzed reactions
    Recipe("Sodium Chloride", 2, {"Sodium": 1, "Chlorine": 1}, min_temp=370),
    Recipe("Hydrochloric Acid", 2, {"Hydrogen": 1, "Chlorine": 1}, min_temp=300),
    Recipe("Hydrofluoric Acid", 2, {"Hydrogen": 1, "Fluorine": 1}, min_temp=300),
    Recipe("Chlorine Trifluoride", 4, {"Chlorine": 1, "Fluorine": 3}, min_temp=370),
    # Basic syntheses
    Recipe("Sulfuric Acid", 2, {"Sulfur": 1, "Oxygen": 1, "Hydrogen": 2}),
    Recipe("Kelotane", 2, {"Silicon": 1, "Carbon": 1}),
    Recipe("Inaprovaline", 3, {"Carbon": 1, "Oxygen": 1, "Sugar": 1}),
    Recipe("Dylovene", 3, {"Silicon": 1, "Nitrogen": 1, "Potassium": 1}),
    Recipe("Dexalin", 3, {"Oxygen": 2, "Plasma": 1}),
    Recipe("Ammonia", 4, {"Hydrogen": 3, "Nitrogen": 1}),
    Recipe("Thermite", 3, {"Aluminium": 1, "Iron": 1, "Oxygen": 1}),
    Recipe("Unstable Mutagen", 3, {"Radium": 1, "Phosphorus": 1, "Chlorine": 1}),
    Recipe("Flash Powder", 1, {"Potassium": 6, "Sulfur": 2, "Carbon": 2}),
    Recipe("Space Lube", 5, {"Water": 1, "Fersilicite": 1, "Oxygen": 1}),
    Recipe("Epinephrine", 4, {"Phenol": 1, "Acetone": 1, "Chlorine": 1, "Hydroxide": 1}),
    Recipe("Napalm", 3, {"Oil": 1, "Welding Fuel": 1, "Ethanol": 1}),
    Recipe("Smoke", 2, {"Phosphorus": 1, "Potassium": 1, "Sugar": 1}),
    # Multi-step syntheses
    Recipe("Bicaridine", 2, {"Inaprovaline": 1, "Carbon": 1}),
    Recipe("Dermaline", 3, {"Kelotane": 1, "Oxygen": 1, "Phosphorus": 1}),
    Recipe("Dexalin Plus", 3, {"Dexalin": 1, "Carbon": 1, "Iron": 1}),
    Recipe("Tricordrazine", 2, {"Inaprovaline": 1, "Dylovene": 1}),
    Recipe("Fluorosurfactant", 5, {"Carbon": 2, "Fluorine": 2, "Sulfuric Acid": 1}),
    Recipe("Phlogiston", 3, {"Phosphorus": 1, "Sulfuric Acid": 1, "Plasma": 1}),
    Recipe("Foam", 2, {"Water": 1, "Fluorosurfactant": 1}),
]

RECIPE_BY_PRODUCT: Dict[str, Recipe] = {r.product: r for r in RECIPES}

# Mission reward per unit (all verified craftable from BASE_CHEMICALS)
MISSION_CHEMICALS: Dict[str, int] = {
    "Sodium Chloride": 15,
    "Hydrochloric Acid": 15,
    "Hydrofluoric Acid": 18,
    "Kelotane": 14,
    "Sulfuric Acid": 25,
    "Thermite": 30,
    "Inaprovaline": 24,
    "Dylovene": 26,
    "Ammonia": 18,
    "Unstable Mutagen": 32,
    "Epinephrine": 35,
    "Bicaridine": 36,
    "Tricordrazine": 48,
    "Phlogiston": 55,
    "Dermaline": 60,
    "Chlorine Trifluoride": 45,
    "Dexalin Plus": 85,
    "Fluorosurfactant": 45,
    "Space Lube": 28,
    "Napalm": 32,
    "Smoke": 24,
    "Foam": 50,
}


def get_chemical_color(name: str) -> Color:
    entry = CHEMICAL_DATA.get(name)
    if entry:
        return entry["color"]  # type: ignore[return-value]
    return (180, 190, 200)


def get_chemical_type(name: str) -> str:
    entry = CHEMICAL_DATA.get(name)
    if entry:
        return str(entry["type"])
    return "Reagent"


def get_mixture_color(contents: Dict[str, int]) -> Optional[Color]:
    """Compute a volume-weighted RGB color for the reagents in a beaker."""
    total = 0
    r_sum = g_sum = b_sum = 0
    for name, amount in contents.items():
        if amount <= 0:
            continue
        r, g, b = get_chemical_color(name)
        r_sum += r * amount
        g_sum += g * amount
        b_sum += b * amount
        total += amount
    if total <= 0:
        return None
    return (r_sum // total, g_sum // total, b_sum // total)


def react(contents: Dict[str, int], temperature: float) -> List[Tuple[str, int]]:
    """Run all eligible chemical reactions in-place until stable.

    Returns a list of (product_name, total_units_produced) tuples for any reactions
    that occurred so callers can trigger visual effects or notifications.
    """
    produced_totals: Dict[str, int] = {}

    for _ in range(32):  # safety bound against accidental cycles
        any_fired = False
        for recipe in RECIPES:
            if recipe.min_temp is not None and temperature < recipe.min_temp:
                continue
            if all(contents.get(ing, 0) >= qty for ing, qty in recipe.ingredients.items()):
                # Calculate how many batches can run at once
                batches = min(
                    contents[ing] // qty for ing, qty in recipe.ingredients.items()
                )
                if batches <= 0:
                    continue
                for ing, qty in recipe.ingredients.items():
                    contents[ing] -= qty * batches
                    if contents[ing] <= 0:
                        del contents[ing]
                gained = recipe.yield_amount * batches
                contents[recipe.product] = contents.get(recipe.product, 0) + gained
                produced_totals[recipe.product] = produced_totals.get(recipe.product, 0) + gained
                any_fired = True
        if not any_fired:
            break

    # Strip any zero or negative leftover keys
    for key in [k for k, v in contents.items() if v <= 0]:
        del contents[key]

    return list(produced_totals.items())


def get_dependency_tree(product: str) -> List[Recipe]:
    """Return ordered list of recipes needed to synthesize a product (sub-steps first)."""
    visited = set()
    ordered: List[Recipe] = []

    def visit(chem: str) -> None:
        if chem in visited or chem not in RECIPE_BY_PRODUCT:
            return
        visited.add(chem)
        recipe = RECIPE_BY_PRODUCT[chem]
        for ing in recipe.ingredients:
            visit(ing)
        ordered.append(recipe)

    visit(product)
    return ordered


def get_mission(previous: Optional[str] = None) -> Tuple[str, int, int]:
    """Generate a new random order: (chemical_name, required_units, total_payout)."""
    choices = [c for c in MISSION_CHEMICALS if c != previous] or list(MISSION_CHEMICALS)
    chemical = random.choice(choices)
    unit_price = MISSION_CHEMICALS[chemical]
    amount = random.randint(6, 20)
    multiplier = random.choice([1, 1, 2, 2, 3])
    payout = unit_price * amount * multiplier
    return chemical, amount, payout
