"""TTRPG-style dice roll animation for the Streamlit UI.

The engine has ALREADY rolled the die; this file only shows that result
with a short "tumbling" animation, like rolling a real die at the table (d6 for damage, d20 for checks).
"""

from __future__ import annotations

import streamlit.components.v1 as components

from engine import CHECK_DIE, ENEMY_HIT_MAX, ENEMY_HIT_MIN, PLAYER_DIE, WEAK_POINT_MULTIPLIER


def check_roll(facts: dict, key: str, label: str, result: str, success: bool, fail_colour: str) -> dict:
    """Describe a d20 check for show_dice, including both dice when it had advantage."""
    dice = facts.get("dice", [facts[key]])
    if len(dice) > 1:
        why = "you read its move" if facts.get("answered_enemy_move") else "after a failure"
        label += f" · advantage ({why}), keep the higher"
    return {"label": label, "value": facts[key], "values": dice, "sides": CHECK_DIE,
            "result": result, "colour": "#4caf50" if success else fail_colour}


def roll_from_facts(facts: dict) -> dict | None:
    """Pick out the dice roll in an engine result, if there is one."""
    action = facts.get("action")
    if action == "attack":
        roll = facts["player_roll"]
        bonus = facts.get("weak_point_bonus", 0)
        factor = facts.get("damage_factor", 1)
        if factor != 1:  # a half-damage counter from behind a block
            return {"label": "Counter roll (half damage)", "value": roll, "sides": PLAYER_DIE,
                    "result": f"{facts['damage_dealt']} damage", "colour": "#ff9800"}
        base = facts["damage_dealt"] - roll - bonus
        detail = f"({base} + {roll}) × {WEAK_POINT_MULTIPLIER} weak point" if bonus else f"{base} + {roll}"
        return {"label": "Damage roll", "value": roll, "sides": PLAYER_DIE,
                "result": f"{detail} = {facts['damage_dealt']} damage", "colour": "#ff9800"}
    if action == "evade":
        return check_roll(facts, "evade_roll", f"Evasion roll (need {facts['needed']}+)",
                          "Dodged!" if facts["dodged"] else f"Hit for {facts['damage_taken']}",
                          facts["dodged"], "#e53935")
    if action == "improvise":
        return check_roll(facts, "check_roll", f"{facts['difficulty'].title()} check (need {facts['needed']}+)",
                          facts["effect_description"].capitalize() + "!" if facts["success"] else "It fails",
                          facts["success"], "#9e9e9e")
    if action == "back_off":
        return check_roll(facts, "back_off_roll", f"Back-off roll (need {facts['needed']}+)",
                          "Broke away to Far!" if facts["escaped"] else f"Caught! Hit for {facts['damage_taken']}",
                          facts["escaped"], "#e53935")
    if action == "inspect":
        return check_roll(facts, "perception_roll", f"Perception roll (need {facts['needed']}+)",
                          "Weak point found!" if facts["weak_point_found"] else "No opening",
                          facts["weak_point_found"], "#9e9e9e")
    return None


def enemy_roll_from_facts(facts: dict) -> dict | None:
    """The enemy's strike as a die (ENEMY_HIT_MIN to ENEMY_HIT_MAX), if it attacked.

    Evade already shows the hit on its own die, so it gets no second one.
    """
    if "enemy_roll" not in facts or facts.get("action") in ("evade", "back_off"):
        return None
    taken = facts["damage_taken"]
    if facts.get("enemy_missed_because"):
        result = f"Misses! ({facts['enemy_missed_because']})"
    elif facts.get("answered_enemy_move") == "grab":
        result = "Grab shrugged off! No damage"
    elif taken != facts["enemy_roll"]:  # changed by a heavy blow, a brace or a disarm
        result = f"{facts['enemy_roll']} → hits you for {taken}"
    else:
        result = f"Hits you for {taken}"
    move = facts.get("enemy_move", "strike").replace("_", " ")
    return {"label": f"Enemy {move}", "value": facts["enemy_roll"], "low": ENEMY_HIT_MIN,
            "sides": ENEMY_HIT_MAX, "result": result, "colour": "#9e9e9e" if taken == 0 else "#e53935"}


def show_dice(roll: dict, key, animate: bool = True, delay_ms: int = 0) -> None:
    """Draw the dice tumbling for a moment (if animate), then landing on the engine's roll.

    An advantage roll shows two dice; the lower one fades out, the kept one is ringed.
    delay_ms lets a combo's second roll start after the first one lands.
    """
    sides = roll.get("sides", PLAYER_DIE)
    low = roll.get("low", 1)  # the enemy's strike rolls 10-20, not 1-20
    die_name = f"d{sides}" if low == 1 else f"{low}–{sides}"
    colour = roll["colour"]  # orange = damage dealt, red = damage taken, green = success
    values = roll.get("values", [roll["value"]])
    kept = values.index(roll["value"])
    dice_html = "".join(
        f"""<div id="die-{key}-{i}" style="width: 56px; height: 56px; border-radius: 10px; background: #f2f2f2;
             color: #1f2430; font-size: 30px; font-weight: bold; display: flex; align-items: center;
             justify-content: center; transition: transform 0.08s, opacity 0.4s, box-shadow 0.4s;">?</div>"""
        for i in range(len(values)))
    html = f"""
    <div style="font-family: sans-serif; display: flex; align-items: center;
         gap: 16px; padding: 10px 14px; border-radius: 12px; background: #1f2430; color: #f2f2f2;">
      <div style="display: flex; gap: 8px;">{dice_html}</div>
      <div>
        <div style="font-size: 13px; opacity: 0.75;">{roll['label']} · {die_name}</div>
        <div id="res-{key}" style="font-size: 18px; font-weight: bold; color: {colour};
             opacity: 0; transition: opacity 0.4s;">{roll['result']}</div>
      </div>
    </div>
    <script>
      const values = {values};
      const kept = {kept};
      const dice = values.map((_, i) => document.getElementById("die-{key}-" + i));
      const res = document.getElementById("res-{key}");
      let ticks = 0;
      let spin;
      setTimeout(() => {{ spin = setInterval(() => {{
        dice.forEach(die => {{
          die.textContent = {low} + Math.floor(Math.random() * {sides - low + 1});
          die.style.transform = "rotate(" + (Math.random() * 40 - 20) + "deg)";
        }});
        if (++ticks >= {12 if animate else 1}) {{
          clearInterval(spin);
          dice.forEach((die, i) => {{ die.textContent = values[i]; die.style.transform = "scale(1.2)"; }});
          setTimeout(() => {{
            dice.forEach((die, i) => {{
              die.style.transform = "scale(1)";
              if (dice.length > 1 && i !== kept) die.style.opacity = 0.3;  // the dropped die
              if (dice.length > 1 && i === kept) die.style.boxShadow = "0 0 0 3px {colour}";
            }});
            res.style.opacity = 1;
          }}, 150);
        }}
      }}, {70 if animate else 1}); }}, {delay_ms if animate else 0});
    </script>
    """
    components.html(html, height=90)
