"""TTRPG-style dice roll animation for the Streamlit UI.

The engine has ALREADY rolled the die; this file only shows that result
with a short "tumbling" animation, like rolling a real die at the table (d6 for damage, d20 for checks).
"""

from __future__ import annotations

import streamlit.components.v1 as components

from engine import CHECK_DIE, PLAYER_DIE, WEAK_POINT_MULTIPLIER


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
        return {"label": f"Evasion roll (need {facts['needed']}+)", "value": facts["evade_roll"], "sides": CHECK_DIE,
                "result": "Dodged!" if facts["dodged"] else f"Hit for {facts['damage_taken']}",
                "colour": "#4caf50" if facts["dodged"] else "#e53935"}
    if action == "improvise":
        return {"label": f"{facts['difficulty'].title()} check (need {facts['needed']}+)",
                "value": facts["check_roll"], "sides": CHECK_DIE,
                "result": facts["effect_description"].capitalize() + "!" if facts["success"] else "It fails",
                "colour": "#4caf50" if facts["success"] else "#9e9e9e"}
    if action == "inspect":
        return {"label": f"Perception roll (need {facts['needed']}+)", "value": facts["perception_roll"], "sides": CHECK_DIE,
                "result": "Weak point found!" if facts["weak_point_found"] else "No opening",
                "colour": "#4caf50" if facts["weak_point_found"] else "#9e9e9e"}
    return None


def show_dice(roll: dict, key, animate: bool = True, delay_ms: int = 0) -> None:
    """Draw a die that tumbles for a moment (if animate), then lands on the engine's roll.

    delay_ms lets a combo's second die start rolling after the first one lands.
    """
    sides = roll.get("sides", PLAYER_DIE)
    colour = roll["colour"]  # orange = damage dealt, red = damage taken, green = success
    html = f"""
    <div id="card-{key}" style="font-family: sans-serif; display: flex; align-items: center;
         gap: 16px; padding: 10px 14px; border-radius: 12px; background: #1f2430; color: #f2f2f2;">
      <div id="die-{key}" style="width: 56px; height: 56px; border-radius: 10px; background: #f2f2f2;
           color: #1f2430; font-size: 30px; font-weight: bold; display: flex; align-items: center;
           justify-content: center; transition: transform 0.08s;">?</div>
      <div>
        <div style="font-size: 13px; opacity: 0.75;">{roll['label']} · d{sides}</div>
        <div id="res-{key}" style="font-size: 18px; font-weight: bold; color: {colour};
             opacity: 0; transition: opacity 0.4s;">{roll['result']}</div>
      </div>
    </div>
    <script>
      const die = document.getElementById("die-{key}");
      const res = document.getElementById("res-{key}");
      let ticks = 0;
      let spin;
      setTimeout(() => {{ spin = setInterval(() => {{
        die.textContent = 1 + Math.floor(Math.random() * {sides});
        die.style.transform = "rotate(" + (Math.random() * 40 - 20) + "deg)";
        if (++ticks >= {12 if animate else 1}) {{
          clearInterval(spin);
          die.textContent = "{roll['value']}";
          die.style.transform = "scale(1.2)";
          setTimeout(() => {{ die.style.transform = "scale(1)"; res.style.opacity = 1; }}, 150);
        }}
      }}, {70 if animate else 1}); }}, {delay_ms if animate else 0});
    </script>
    """
    components.html(html, height=90)
