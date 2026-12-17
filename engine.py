"""Scrapforged game engine.

The CODE owns every number in the game (HP, EXP, loadout, dice).
The AI narrator never changes state; it only describes the facts this
module hands it. Think of this file as the "model" in model/view.

C++ reader's notes:
- `@dataclass` auto-generates the constructor, like a C++ aggregate struct.
- `Weapon | None` is like std::optional<Weapon>.
- `self` is the explicit version of C++'s implicit `this`.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field

# --- Tunable constants (placeholders, easy to rebalance) -----------------
MAX_HP = 100
ENEMY_HIT_MIN = 10
ENEMY_HIT_MAX = 20
EXP_PER_KILL = 20
EXP_PER_SCRAP = 10
EXP_PER_LEVEL = 50
DAMAGE_PER_LEVEL = 5
BASE_DAMAGE = 8  # the golem's bare fists
PLAYER_DIE = 6  # player adds 1d6 to every hit
REPAIR_ON_ADVANCE = 15  # field repairs between locations (capped at MAX_HP)

# Loadout slots: 2 arms, 2 shoulders. A weapon fits slots of its kind.
SLOTS = ("left_arm", "right_arm", "left_shoulder", "right_shoulder")


@dataclass
class Weapon:
    """A salvageable weapon that bolts onto an arm or shoulder slot."""
    name: str
    damage: int
    kind: str  # "arm" or "shoulder"

    def fits(self, slot: str) -> bool:
        """Return True if this weapon can mount on the given slot."""
        return slot.endswith(self.kind)


@dataclass
class Enemy:
    """A hostile golem guarding a location."""
    name: str
    hp: int
    weapon: Weapon  # dropped as salvage when the enemy is destroyed


@dataclass
class Location:
    """One stop on the linear run, with its guardian enemy."""
    name: str
    description: str
    enemy: Enemy


def build_world() -> list[Location]:
    """A fresh, linear run of 4 locations. The last enemy is the boss."""
    return [
        Location(
            "Ashen Watchpost",
            "A burned border fort where the faction's patrols gather.",
            Enemy("Faction Sentry Golem", 30, Weapon("Rusted Halberd Arm", 6, "arm")),
        ),
        Location(
            "Drowned Mill Town",
            "A flooded town whose waterwheels now power faction forges.",
            Enemy("Forge Warden", 45, Weapon("Bolt-Thrower Mount", 8, "shoulder")),
        ),
        Location(
            "Cathedral of Chains",
            "A captured cathedral used as the faction's prison.",
            Enemy("Iron Inquisitor", 60, Weapon("Flail of Penance", 10, "arm")),
        ),
        Location(
            "The Sunken Throne",
            "The faction's seat of power, where something older stirs.",
            Enemy("The High Regent", 90, Weapon("Corrupted Crown-Cannon", 14, "shoulder")),
        ),
    ]


@dataclass
class GameState:
    """The single source of truth for one run: every number lives here."""
    hp: int = MAX_HP
    exp: int = 0
    loadout: dict[str, Weapon | None] = field(
        default_factory=lambda: {slot: None for slot in SLOTS}
    )
    world: list[Location] = field(default_factory=build_world)
    location_index: int = 0
    enemy_hp: int = 0
    pending_salvage: Weapon | None = None  # set after a kill, until resolved

    def __post_init__(self) -> None:
        """Set the first enemy's HP once the world is built."""
        # Runs after the generated constructor, like extra ctor body code.
        self.enemy_hp = self.location.enemy.hp

    # --- Derived values (like const getter methods) ----------------------
    @property
    def level(self) -> int:
        """Current level, derived from total EXP."""
        return 1 + self.exp // EXP_PER_LEVEL

    @property
    def location(self) -> Location:
        """The location the player is at now."""
        return self.world[self.location_index]

    @property
    def enemy(self) -> Enemy:
        """The enemy guarding the current location."""
        return self.location.enemy

    @property
    def damage(self) -> int:
        """Damage per hit before the dice roll: fists + weapons + level bonus."""
        weapons = sum(w.damage for w in self.loadout.values() if w)
        return BASE_DAMAGE + weapons + (self.level - 1) * DAMAGE_PER_LEVEL

    @property
    def is_dead(self) -> bool:
        """True once the golem's HP reaches zero."""
        return self.hp <= 0

    @property
    def is_boss(self) -> bool:
        """True at the final location."""
        return self.location_index == len(self.world) - 1

    @property
    def in_combat(self) -> bool:
        """True while the current enemy is alive and so is the player."""
        return self.enemy_hp > 0 and not self.is_dead

    @property
    def victory(self) -> bool:
        """True once the boss is destroyed and its salvage handled."""
        return self.is_boss and self.enemy_hp <= 0 and self.pending_salvage is None

    # --- Actions. Each returns a dict of FACTS for the narrator. ---------
    def attack(self) -> dict:
        """Trade one round of blows with the enemy and return the facts."""
        if not self.in_combat:
            raise ValueError("There is no enemy to attack.")

        roll = random.randint(1, PLAYER_DIE)
        dealt = self.damage + roll
        self.enemy_hp = max(0, self.enemy_hp - dealt)
        facts = {
            "action": "attack",
            "enemy": self.enemy.name,
            "player_roll": roll,
            "damage_dealt": dealt,
            "enemy_hp_left": self.enemy_hp,
        }

        if self.enemy_hp == 0:
            level_before = self.level
            self.exp += EXP_PER_KILL
            self.pending_salvage = self.enemy.weapon
            facts.update(
                enemy_destroyed=True,
                exp_gained=EXP_PER_KILL,
                leveled_up=self.level > level_before,
                salvage=self.enemy.weapon.name,
            )
            return facts

        taken = random.randint(ENEMY_HIT_MIN, ENEMY_HIT_MAX)
        self.hp = max(0, self.hp - taken)
        facts.update(damage_taken=taken, player_hp_left=self.hp, player_dead=self.is_dead)
        return facts

    def equip_salvage(self, slot: str) -> dict:
        """Mount the pending salvage on a slot and return the facts."""
        weapon = self._require_salvage()
        if slot not in SLOTS:
            raise ValueError(f"Unknown slot: {slot}")
        if not weapon.fits(slot):
            raise ValueError(f"{weapon.name} only fits a {weapon.kind} slot.")
        replaced = self.loadout[slot]
        self.loadout[slot] = weapon
        self.pending_salvage = None
        return {
            "action": "equip",
            "weapon": weapon.name,
            "slot": slot,
            "replaced": replaced.name if replaced else None,
        }

    def scrap_salvage(self) -> dict:
        """Break the pending salvage down for EXP and return the facts."""
        weapon = self._require_salvage()
        level_before = self.level
        self.exp += EXP_PER_SCRAP
        self.pending_salvage = None
        return {
            "action": "scrap",
            "weapon": weapon.name,
            "exp_gained": EXP_PER_SCRAP,
            "leveled_up": self.level > level_before,
        }

    def advance(self) -> dict:
        """Move to the next location, repair a little and return the facts."""
        if self.in_combat or self.pending_salvage:
            raise ValueError("Finish the fight and the salvage first.")
        if self.is_boss:
            raise ValueError("The run is already over.")
        self.location_index += 1
        self.enemy_hp = self.enemy.hp
        hp_before = self.hp
        self.hp = min(MAX_HP, self.hp + REPAIR_ON_ADVANCE)
        return {
            "action": "advance",
            "hp_repaired": self.hp - hp_before,
            "location": self.location.name,
            "description": self.location.description,
            "enemy": self.enemy.name,
            "is_boss": self.is_boss,
        }

    def situation(self) -> str:
        """One-line summary of the current moment, for the AI to read."""
        if self.is_dead:
            return "The player's golem has been destroyed."
        if self.victory:
            return "The boss is destroyed and the realm is free."
        if self.in_combat:
            return (f"At {self.location.name}, fighting the {self.enemy.name} "
                    f"(enemy HP {self.enemy_hp}, player HP {self.hp}).")
        if self.pending_salvage:
            w = self.pending_salvage
            return (f"The enemy is destroyed. Salvage on the ground: {w.name} "
                    f"(+{w.damage} damage, fits a {w.kind} slot). Equip it or scrap it.")
        return f"{self.location.name} is clear. The road onward is open."

    def pick_slot(self, side: str = "any") -> str:
        """Choose the slot for the pending salvage: the named side, else a free one."""
        weapon = self._require_salvage()
        options = [s for s in SLOTS if weapon.fits(s)]
        if side in ("left", "right"):
            return f"{side}_{weapon.kind}"
        free = [s for s in options if self.loadout[s] is None]
        return (free or options)[0]

    def _require_salvage(self) -> Weapon:
        """Return the pending salvage, or raise if there is none."""
        if self.pending_salvage is None:
            raise ValueError("There is no salvage to deal with.")
        return self.pending_salvage


if __name__ == "__main__":
    # Quick terminal playtest: python engine.py
    game = GameState()
    print(f"Arriving at {game.location.name}. Enemy: {game.enemy.name}")
    while not game.is_dead and not game.victory:
        if game.in_combat:
            print(game.attack())
        elif game.pending_salvage:
            free = [s for s in SLOTS if game.pending_salvage.fits(s) and not game.loadout[s]]
            print(game.equip_salvage(free[0]) if free else game.scrap_salvage())
        else:
            print(game.advance())
    print("VICTORY" if game.victory else "DESTROYED", f"| HP {game.hp} | Level {game.level}")
