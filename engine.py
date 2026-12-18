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
PLAYER_DIE = 6  # player adds 1d6 to every hit
BRACE_FACTOR = 0.5  # bracing halves the enemy's next hit
BLOCK_COUNTER_FACTOR = 0.5  # a counter from behind a block lands at half damage
CHECK_DIE = 20  # success/fail checks (evasion, perception) roll a d20, TTRPG-style
EVADE_TARGET = 10  # evading needs 1d20 >= this to dodge the hit completely (55%)
BACK_OFF_TARGET = 10  # backing off to Far range needs 1d20 >= this
INSPECT_TARGET = 10  # perception roll: 1d20 >= this reveals a weak point (55%)
WEAK_POINT_MULTIPLIER = 1.5  # the next attack after a weak point is found does 1.5x damage
REPAIR_ON_ADVANCE = 22  # field repairs between locations (capped at MAX_HP)

# --- Improvised actions: the AI is the DM, this table is the rulebook -------
# For creative moves ("I throw sand in its eyes") Gemini may only pick an effect
# and a difficulty from these tables. The code rolls the d20 and applies it.
DIFFICULTY_CLASSES = {"easy": 8, "normal": 12, "hard": 16}  # d20 target
IMPROVISE_EFFECTS = {
    # name: (what it does, minimum difficulty so strong effects can't be cheap)
    "blind": ("the enemy misses this attack and its next one", "normal"),
    "stagger": ("the enemy misses this attack, then quickly recovers", "easy"),
    "weak_point": (f"{WEAK_POINT_MULTIPLIER}x damage on your next attack", "easy"),
    "disarm": ("the enemy hits for half damage this turn and the next 4", "normal"),
    "hazard": ("the surroundings crash down on the enemy for 25 damage", "normal"),
}
HAZARD_DAMAGE = 25

# --- Telegraphed enemy moves ----------------------------------------------
# Before your turn the enemy shows what it's about to do. Answering it with the
# right move pays off: advantage on that move's d20 check, or (brace vs grab)
# shrugging it off completely. name: (telegraph, damage factor, answers, weight)
ENEMY_INTENTS = {
    "strike": ("readies a plain strike", 1.0, (), 4),
    "heavy_blow": ("winds up a heavy blow (1.5x damage)", 1.5, ("evade", "back_off"), 2),
    "leg_sweep": ("crouches for a leg sweep", 1.0, ("evade", "improvise"), 2),
    "grab": ("reaches out to grab you", 1.0, ("brace",), 2),
}
# How many enemy attacks each status effect covers, starting with this turn's.
EFFECT_TURNS = {"blind": 2, "stagger": 1, "disarm": 5}

# Loadout slots: 2 arms, 2 shoulders. A weapon fits slots of its kind.
SLOTS = ("left_arm", "right_arm", "left_shoulder", "right_shoulder")
FISTS = "fists"  # the always-available attack, used like a fifth slot name


@dataclass
class Weapon:
    """A salvageable weapon that bolts onto an arm or shoulder slot."""
    name: str
    damage: int
    cooldown: int  # turns it can't fire after being used (0 = every turn)
    kind: str  # "arm", "shoulder" or "fists"
    ranged: bool = False  # ranged weapons can hit from Far; melee ones need Near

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
    ambush: bool = False  # the enemy springs from hiding: the fight starts Near, it strikes first


FIST_ATTACK = Weapon("Stone Fists", 8, 0, "fists")


def build_world() -> list[Location]:
    """A fresh, linear run of 4 locations. The last enemy is the boss."""
    return [
        Location(
            "Ashen Watchpost",
            "A burned border fort where the faction's patrols gather.",
            Enemy("Faction Sentry Golem", 30, Weapon("Rusted Halberd", 14, 1, "arm")),
        ),
        Location(
            "Drowned Mill Town",
            "A flooded town whose waterwheels now power faction forges.",
            Enemy("Forge Warden", 45, Weapon("Bolt-Thrower", 22, 2, "shoulder", ranged=True)),
        ),
        Location(
            "Cathedral of Chains",
            "A captured cathedral used as the faction's prison.",
            Enemy("Iron Inquisitor", 60, Weapon("Flail of Penance", 18, 1, "arm")),
            ambush=True,  # it drops from the rafters
        ),
        Location(
            "The Sunken Throne",
            "The faction's seat of power, where something older stirs.",
            Enemy("The High Regent", 90, Weapon("Corrupted Crown-Cannon", 32, 3, "shoulder", ranged=True)),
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
    # Turns left before each slot can fire again (0 = ready).
    cooldowns: dict[str, int] = field(default_factory=lambda: {slot: 0 for slot in SLOTS})
    weak_point: bool = False  # set by a successful inspect, used by the next attack
    advantage: bool = False  # after a failed d20 check, the next one rolls 2d20, keeps the higher
    free_inspect: bool = True  # the first inspect each fight is a free action
    far: bool = True  # range: every fight starts Far; the enemy must close in to strike
    intent: str = "strike"  # the enemy's telegraphed next move (see ENEMY_INTENTS)
    # Status effects on the enemy from improvised actions: name -> attacks left.
    enemy_effects: dict[str, int] = field(default_factory=dict)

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
    def level_bonus(self) -> int:
        """Extra damage on every attack from levelling up."""
        return (self.level - 1) * DAMAGE_PER_LEVEL

    def weapon_in(self, slot: str) -> Weapon | None:
        """The weapon in a slot, or the fists for the FISTS pseudo-slot."""
        return FIST_ATTACK if slot == FISTS else self.loadout.get(slot)

    def is_ready(self, slot: str) -> bool:
        """True if that slot holds a weapon that is off cooldown."""
        return self.weapon_in(slot) is not None and self.cooldowns.get(slot, 0) == 0

    def ready_attacks(self) -> list[str]:
        """Every slot that can attack this turn, strongest first (at Far, ranged first)."""
        slots = [s for s in (*SLOTS, FISTS) if self.is_ready(s)]
        return sorted(slots, key=lambda s: (self.far and self.weapon_in(s).ranged,
                                            self.weapon_in(s).damage), reverse=True)

    def can_reach(self, slot: str) -> bool:
        """True if the weapon in this slot can hit the enemy at the current range."""
        return not self.far or self.weapon_in(slot).ranged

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
    def attack(self, slot: str = "best", counter: bool = False, factor: float = 1) -> dict:
        """Fire one weapon (or the fists), let the enemy answer, return the facts.

        counter=True is the follow-up in a combo: the turn already passed (and the
        enemy already struck) during the setup move, so time doesn't move again.
        factor scales the hit (a counter from behind a block is a quick jab).
        """
        self._require_combat()
        if slot == "best":
            slot = self.ready_attacks()[0]  # fists are always ready
        weapon = self.weapon_in(slot)
        if weapon is None:
            raise ValueError(f"There is no weapon on your {slot.replace('_', ' ')}.")
        if not self.is_ready(slot):
            turns = self.cooldowns[slot]
            raise ValueError(f"The {weapon.name} is still recharging ({turns} more turn{'s' if turns > 1 else ''}).")
        if not self.can_reach(slot):
            # A melee swing from Far becomes a charge: you close the distance
            # instead of striking (the enemy meets you halfway, no hits).
            return self.close_in(weapon.name)

        roll = random.randint(1, PLAYER_DIE)
        normal = weapon.damage + self.level_bonus + roll
        # Weak point: 1.5x the whole hit, rounded half up (11 -> 17, not 16).
        dealt = int(normal * WEAK_POINT_MULTIPLIER + 0.5) if self.weak_point else normal
        bonus = dealt - normal  # the extra damage the weak point added
        if factor != 1:
            dealt = max(1, round(dealt * factor))
        self.weak_point = False
        self.enemy_hp = max(0, self.enemy_hp - dealt)
        facts = {
            "action": "attack",
            "weapon": weapon.name,
            "enemy": self.enemy.name,
            "player_roll": roll,
            "weak_point_bonus": bonus,
            "damage_dealt": dealt,
            "enemy_hp_left": self.enemy_hp,
        }
        if counter:
            facts["counter"] = True
        if factor != 1:
            facts["damage_factor"] = factor
        else:
            self._tick_cooldowns()
        if slot != FISTS:
            self.cooldowns[slot] = weapon.cooldown  # set AFTER the tick

        if self._check_kill(facts):
            return facts
        if not counter:
            facts.update(self._enemy_hits())
        return facts

    def reaction_combo(self, setup: str, slot: str = "best") -> dict:
        """Evade, inspect or brace, then counter-attack at once.

        A successful dodge opens the enemy up, and a spotted weak point can be hit
        straight away; a failed roll loses the attack. Bracing has no roll, so its
        counter always happens but only at half damage (you take half, deal half).
        """
        if setup not in ("evade", "inspect", "brace"):
            raise ValueError("Only evading, inspecting or bracing can set up a counter-attack.")
        if setup == "inspect" and self.free_inspect:
            # A free inspect doesn't use the turn, so the attack is a normal one
            # (the enemy answers it), whatever the perception roll showed.
            first = self.inspect()
            try:
                second = self.attack(slot)
            except ValueError as exc:
                second = {"action": "blocked", "reason": str(exc)}
            return {"action": "combo", "steps": [first, second]}
        first = {"evade": self.evade, "inspect": self.inspect, "brace": self.brace}[setup]()
        worked = setup == "brace" or first.get("dodged") or first.get("weak_point_found")
        factor = BLOCK_COUNTER_FACTOR if setup == "brace" else 1
        if self.is_dead:
            second = {"action": "counter_missed", "reason": "Your golem has fallen."}
        elif not worked:
            what = "dodge failed" if setup == "evade" else "no weak point was found"
            second = {"action": "counter_missed", "reason": f"The {what}, so there was no opening."}
        else:
            try:
                second = self.attack(slot, counter=True, factor=factor)
            except ValueError as exc:  # e.g. that weapon is still recharging
                second = {"action": "counter_missed", "reason": str(exc)}
        return {"action": "combo", "steps": [first, second]}

    def brace(self) -> dict:
        """Raise your guard: no attack, but the enemy's hit is halved."""
        self._require_combat()
        self._tick_cooldowns()
        facts = {"action": "brace", "enemy": self.enemy.name}
        if self.answers_intent("brace"):  # a braced golem can't be grabbed
            facts["answered_enemy_move"] = self.intent
            facts.update(self._enemy_hits(factor=0))
        else:
            facts.update(self._enemy_hits(factor=BRACE_FACTOR))
        return facts

    def evade(self) -> dict:
        """Dive for cover: roll 1d20, and on EVADE_TARGET or more dodge the hit."""
        self._require_combat()
        self._tick_cooldowns()
        check = self._check(EVADE_TARGET, self.answers_intent("evade"))
        dodged = check["success"]
        facts = {"action": "evade", "enemy": self.enemy.name, "evade_roll": check["roll"],
                 "dice": check["rolls"], "needed": EVADE_TARGET, "dodged": dodged,
                 "answered_enemy_move": self.intent if check["answered"] else None}
        facts.update(self._enemy_hits(factor=0 if dodged else 1))
        return facts

    def inspect(self) -> dict:
        """Perception roll (1d20): on INSPECT_TARGET or more, the next attack hits a weak point.

        The first inspect of each fight is a free action (a quick size-up): it
        doesn't use the turn, so the enemy doesn't attack and cooldowns don't tick.
        """
        self._require_combat()
        free = self.free_inspect
        self.free_inspect = False
        if not free:
            self._tick_cooldowns()
        check = self._check(INSPECT_TARGET)
        roll, found = check["roll"], check["success"]
        self.weak_point = self.weak_point or found
        facts = {"action": "inspect", "enemy": self.enemy.name, "perception_roll": roll, "dice": check["rolls"],
                 "needed": INSPECT_TARGET, "weak_point_found": found,
                 "next_attack_multiplier": WEAK_POINT_MULTIPLIER if found else 1}
        if free:
            facts["free_action"] = True  # no enemy attack: the turn isn't over
        else:
            facts.update(self._enemy_hits())
        return facts

    def improvise(self, effect: str, difficulty: str = "normal") -> dict:
        """A creative action: roll 1d20 against the difficulty, apply the effect on success.

        Gemini proposes the effect and difficulty, but only from the tables above,
        and the difficulty is raised to the effect's minimum if it asked for less.
        """
        self._require_combat()
        if effect not in IMPROVISE_EFFECTS:
            raise ValueError("That trick has no clear effect in battle.")
        what, minimum = IMPROVISE_EFFECTS[effect]
        if DIFFICULTY_CLASSES.get(difficulty, 0) < DIFFICULTY_CLASSES[minimum]:
            difficulty = minimum  # unknown or too-easy difficulty gets clamped up
        dc = DIFFICULTY_CLASSES[difficulty]
        self._tick_cooldowns()
        check = self._check(dc, self.answers_intent("improvise"))
        roll, success = check["roll"], check["success"]
        facts = {"action": "improvise", "enemy": self.enemy.name, "effect": effect,
                 "effect_description": what, "difficulty": difficulty, "needed": dc,
                 "check_roll": roll, "dice": check["rolls"], "success": success,
                 "answered_enemy_move": self.intent if check["answered"] else None}
        if success and effect == "hazard":
            self.enemy_hp = max(0, self.enemy_hp - HAZARD_DAMAGE)
            facts.update(damage_dealt=HAZARD_DAMAGE, enemy_hp_left=self.enemy_hp)
            if self._check_kill(facts):
                return facts
        if success and effect == "weak_point":
            self.weak_point = True
        elif success and effect in EFFECT_TURNS:
            self.enemy_effects[effect] = EFFECT_TURNS[effect]  # covers this turn's hit too
        facts.update(self._enemy_hits())
        return facts

    def close_in(self, weapon: str | None = None) -> dict:
        """Charge from Far to Near. Uses your turn; the enemy closes too, so no hits."""
        self._require_combat()
        if not self.far:
            raise ValueError("You're already toe to toe with it.")
        self._tick_cooldowns()
        self.far = False
        facts = {"action": "close_in", "enemy": self.enemy.name, "range": "near", "damage_taken": 0,
                 **self._next_intent()}
        if weapon:
            facts["wanted_to_swing"] = weapon  # the melee attack that needed the charge
        return facts

    def back_off(self) -> dict:
        """d20 check to break away to Far. On a success its strike misses you."""
        self._require_combat()
        if self.far:
            raise ValueError("You're already out of its reach.")
        self._tick_cooldowns()
        check = self._check(BACK_OFF_TARGET, self.answers_intent("back_off"))
        facts = {"action": "back_off", "enemy": self.enemy.name, "back_off_roll": check["roll"],
                 "dice": check["rolls"], "needed": BACK_OFF_TARGET, "escaped": check["success"],
                 "answered_enemy_move": self.intent if check["answered"] else None}
        if check["success"]:
            self.far = True
            facts.update(range="far", damage_taken=0, player_hp_left=self.hp, player_dead=False)
        else:
            facts.update(range="near")
            facts.update(self._enemy_hits())
        return facts

    def answers_intent(self, move: str) -> bool:
        """True if this move is the right answer to the enemy's telegraphed move."""
        return not self.far and move in ENEMY_INTENTS[self.intent][2]

    def _next_intent(self) -> dict:
        """Pick (and announce) the enemy's next move."""
        names = list(ENEMY_INTENTS)
        self.intent = random.choices(names, weights=[ENEMY_INTENTS[n][3] for n in names])[0]
        return {"enemy_next": f"The {self.enemy.name} {ENEMY_INTENTS[self.intent][0]}"}

    def _check(self, target: int, answered: bool = False) -> dict:
        """Roll a d20 check, D&D style: with advantage (2d20, keep the higher) after a failure.

        Advantage is used up by the next check and never stacks; failing that
        check earns it again for the one after.
        """
        rolls = [random.randint(1, CHECK_DIE) for _ in range(2 if self.advantage or answered else 1)]
        roll = max(rolls)
        success = roll >= target
        self.advantage = not success
        return {"roll": roll, "rolls": rolls, "success": success, "answered": answered}

    def _check_kill(self, facts: dict) -> bool:
        """If the enemy just hit 0 HP, award EXP, drop salvage, add the facts."""
        if self.enemy_hp > 0:
            return False
        level_before = self.level
        self.exp += EXP_PER_KILL
        self.pending_salvage = self.enemy.weapon
        self.enemy_effects = {}
        facts.update(
            enemy_destroyed=True,
            exp_gained=EXP_PER_KILL,
            leveled_up=self.level > level_before,
            salvage=self.enemy.weapon.name,
            final_boss=self.is_boss,
        )
        return True

    def _enemy_hits(self, factor: float = 1) -> dict:
        """The enemy's counter-attack, scaled by factor and its status effects.

        At Far range the enemy can't reach you: it spends its turn closing in.
        """
        if self.far:
            self.far = False
            return {"enemy_advanced": True, "range": "near", "damage_taken": 0,
                    "player_hp_left": self.hp, "player_dead": False, **self._next_intent()}
        factor *= ENEMY_INTENTS[self.intent][1]  # e.g. a heavy blow hits 1.5x
        facts = {"enemy_move": self.intent}
        for miss_effect in ("stagger", "blind"):
            if self.enemy_effects.get(miss_effect, 0) > 0:
                self._use_effect(miss_effect)
                factor = 0
                facts["enemy_missed_because"] = miss_effect
                break
        if factor and self.enemy_effects.get("disarm", 0) > 0:
            self._use_effect("disarm")
            factor *= 0.5
            facts["enemy_weakened_because"] = "disarm"
        enemy_roll = random.randint(ENEMY_HIT_MIN, ENEMY_HIT_MAX)
        taken = round(enemy_roll * factor)
        self.hp = max(0, self.hp - taken)
        facts.update(enemy_roll=enemy_roll, damage_taken=taken, player_hp_left=self.hp, player_dead=self.is_dead)
        if not self.is_dead:
            facts.update(self._next_intent())
        return facts

    def _use_effect(self, name: str) -> None:
        """Count down one use of an enemy status effect, removing it at zero."""
        self.enemy_effects[name] -= 1
        if self.enemy_effects[name] <= 0:
            del self.enemy_effects[name]

    def _tick_cooldowns(self) -> None:
        """One combat turn passes: every recharging weapon gets 1 turn closer."""
        for slot in SLOTS:
            self.cooldowns[slot] = max(0, self.cooldowns[slot] - 1)

    def _require_combat(self) -> None:
        """Raise unless there is a living enemy to fight."""
        if not self.in_combat:
            raise ValueError("There is no enemy to fight right now.")

    def equip_salvage(self, slot: str) -> dict:
        """Mount the pending salvage on a slot and return the facts."""
        weapon = self._require_salvage()
        if slot not in SLOTS:
            raise ValueError(f"Unknown slot: {slot}")
        if not weapon.fits(slot):
            raise ValueError(f"{weapon.name} only fits a {weapon.kind} slot.")
        replaced = self.loadout[slot]
        self.loadout[slot] = weapon
        self.cooldowns[slot] = 0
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
        self.cooldowns = {slot: 0 for slot in SLOTS}  # everything recharges on the road
        self.weak_point = False
        self.enemy_effects = {}
        self.free_inspect = True  # a new enemy to size up
        self.far = not self.location.ambush  # normal fights start at range
        hp_before = self.hp
        self.hp = min(MAX_HP, self.hp + REPAIR_ON_ADVANCE)
        repaired = self.hp - hp_before
        ambush = {}
        if self.location.ambush:  # it strikes first, before you can act
            self.intent = "strike"
            ambush = {"ambush": True, **self._enemy_hits()}
        return {**ambush,
            "action": "advance",
            "hp_repaired": repaired,
            "range": "far" if self.far else "near",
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
            arms = ", ".join(
                f"{s}: {w.name} ({'ranged' if w.ranged else 'melee'}, "
                f"{'ready' if self.is_ready(s) else 'recharging'})"
                for s in (*SLOTS, FISTS) if (w := self.weapon_in(s))
            )
            effects = ", ".join(self.enemy_effects) or "none"
            return (f"At {self.location.name}, fighting the {self.enemy.name} "
                    f"(enemy HP {self.enemy_hp}, player HP {self.hp}). Range: "
                    f"{'FAR (only ranged weapons reach)' if self.far else 'NEAR (melee range)'}. "
                    f"Weapons: {arms}. Enemy conditions: {effects}."
                    + ("" if self.far else f" The enemy's NEXT move: it {ENEMY_INTENTS[self.intent][0]}."))
        if self.pending_salvage:
            w = self.pending_salvage
            return (f"The enemy is destroyed. Salvage on the ground: {w.name} "
                    f"({w.damage} damage, {w.cooldown}-turn cooldown, fits a {w.kind} slot). "
                    "Equip it or scrap it.")
        return f"{self.location.name} is clear. The road onward is open."

    def pick_slot(self, wanted: str = "any") -> str:
        """Choose the slot for the pending salvage: the named side, else a free one."""
        weapon = self._require_salvage()
        options = [s for s in SLOTS if weapon.fits(s)]
        side = wanted.split("_")[0]  # accepts "left", "right" or "left_arm" etc.
        if side in ("left", "right"):
            return f"{side}_{weapon.kind}"
        free = [s for s in options if self.loadout[s] is None]
        return (free or options)[0]

    def find_slot(self, text: str) -> str:
        """Guess which weapon a sentence means ("fire the bolt-thrower"), else "best"."""
        text = text.lower()
        if any(word in text for word in ("fist", "punch")):
            return FISTS
        for slot in SLOTS:  # a weapon named by any long word of its name
            weapon = self.loadout[slot]
            if weapon and any(len(w) > 3 and w in text for w in weapon.name.lower().split()):
                return slot
        sides = [side for side in ("left", "right") if side in text]
        kinds = [kind for kind in ("arm", "shoulder") if kind in text]
        candidates = [s for s in SLOTS if self.loadout[s]
                      and (not sides or s.startswith(sides[0]))
                      and (not kinds or s.endswith(kinds[0]))]
        if (sides or kinds) and candidates:
            return candidates[0]
        return "best"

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
