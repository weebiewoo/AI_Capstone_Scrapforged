"""Scrapforged Streamlit UI. Run with:  streamlit run app.py

How Streamlit works (C++ reader's note): this whole file re-runs top to
bottom on every button click, like a game loop that redraws each frame.
`st.session_state` is the one place that survives between runs, so the
GameState and the story log live there.
"""

import re

import streamlit as st

import dice
import narrator
from engine import (PLAYER_DIE, CHECK_DIE, BACK_OFF_TARGET, ENEMY_HIT_MAX, ENEMY_HIT_MIN, EVADE_TARGET, EXP_PER_LEVEL, INSPECT_TARGET, FISTS, MAX_HP, SLOTS,
                    WEAK_POINT_MULTIPLIER, IMPROVISE_EFFECTS, ENEMY_INTENTS, GameState)

st.set_page_config(page_title="Scrapforged", page_icon="⚙️", layout="wide")


# Which fact numbers to colour in the story, and how (Streamlit colour names).
NUMBER_COLOURS = {"damage_dealt": "orange", "damage_taken": "red", "hp_repaired": "green"}


def number_marks(facts: dict) -> list[tuple[str, str]]:
    """List each damage or heal number in the facts (and combo steps) with its colour."""
    steps = facts.get("steps", [facts])
    return [(str(step[k]), colour) for step in steps
            for k, colour in NUMBER_COLOURS.items() if step.get(k)]


def highlight(text: str, marks) -> str:
    """Colour each marked number once, in order, e.g. 17 -> bold orange 17."""
    if isinstance(marks, dict):  # stories saved before this change
        marks = list(marks.items())
    for number, colour in marks:
        # First plain occurrence only; skip numbers already wrapped as :colour[..].
        pattern = rf"(?<![\[\d]){re.escape(number)}(?![\]\d])"
        text = re.sub(pattern, f"**:{colour}[{number}]**", text, count=1)
    return text


def tell(player_line: str | None, facts: dict) -> None:
    """Record the player's action and its dice now; narrate on the next redraw.

    Splitting it lets the dice animate on screen first, while Gemini writes.
    """
    story = st.session_state.story
    if player_line:
        story.append(("user", player_line, {}))
    steps = facts.get("steps", [facts])  # a combo turn can roll more than once
    rolls = []
    for step in steps:  # the player's die, then the enemy's strike, step by step
        rolls += [dice.roll_from_facts(step), dice.enemy_roll_from_facts(step)]
    st.session_state.last_rolls = [r for r in rolls if r]
    st.session_state.roll_id = st.session_state.get("roll_id", 0) + 1
    st.session_state.rolls_at = len(story)  # the dice sit just above this turn's narration
    st.session_state.pending = ("The chronicle takes shape...", lambda: narrate_into_story(facts))


def narrate_into_story(facts: dict) -> None:
    """Ask Gemini to narrate the facts (or use the fallback) and add it to the story."""
    story = st.session_state.story
    try:
        text = narrator.narrate(facts, [entry[1] for entry in story])
    except narrator.NarratorError as exc:
        st.session_state.warning = str(exc)
        text = narrator.fallback(facts)
    story.append(("assistant", text, number_marks(facts)))


def new_game() -> None:
    """Start a fresh run and narrate the opening scene."""
    game = GameState()
    st.session_state.game = game
    st.session_state.story = []
    st.session_state.warning = None
    tell(None, {
        "action": "start",
        "location": game.location.name,
        "description": game.location.description,
        "enemy": game.enemy.name,
        "range": "far",
    })


def act(player_line: str, action, *args, player_said: str | None = None) -> None:
    """Run an engine move; if the engine refuses it, narrate the refusal instead."""
    try:
        facts = action(*args)
    except ValueError as exc:  # an illegal move; the engine has the final say
        facts = {"action": "blocked", "reason": str(exc)}
    except Exception:  # a bug should never crash the game: show it as a fumble
        st.session_state.note = "Something went wrong with that move, so nothing happened. Try again."
        facts = {"action": "free_action", "situation": st.session_state.game.situation()}
    if player_said:
        facts["player_said"] = player_said
    tell(player_line, facts)


def run_move(game: GameState, move: dict, text: str) -> dict:
    """Run ONE interpreted move in the engine and return its facts (raises if illegal)."""
    action = move["action"]
    slot = move.get("slot", "any")
    if action == "advance" and game.in_combat:
        action = "close_in"  # "advance on it" mid-fight means move toward it
    if action == "close_in" and not game.far:
        action = "attack"  # already close: charging in is just an attack
    if action == "close_in":
        return game.close_in()
    if action == "back_off":
        return game.back_off()
    if action == "attack":
        if slot == "any":  # Gemini didn't name one, or keywords were used
            slot = game.find_slot(text)
        return game.attack("best" if slot == "any" else slot)
    if action == "inspect":
        return game.inspect()
    if action == "brace":
        return game.brace()
    if action == "improvise":  # the engine validates and clamps effect + difficulty
        return game.improvise(move.get("effect", ""), move.get("difficulty", "normal"))
    if action == "evade":
        return game.evade()
    if action == "equip":
        if game.pending_salvage is None:
            return game.equip_salvage("left_arm")  # the engine refuses with a reason
        if slot == "any":  # use a side word from the text, e.g. "my right arm"
            slot = next((side for side in ("left", "right") if side in text.lower()), "any")
        return game.equip_salvage(game.pick_slot(slot))
    if action == "scrap":
        return game.scrap_salvage()
    if action == "advance":
        return game.advance()
    if action == "off_topic":
        return {"action": "off_topic"}
    return {"action": "free_action", "situation": game.situation()}  # flavour only


def safe_move(game: GameState, move: dict, text: str) -> dict:
    """run_move, but an illegal move becomes "blocked" facts instead of an error."""
    try:
        return run_move(game, move, text)
    except ValueError as exc:  # the engine has the final say
        return {"action": "blocked", "reason": str(exc)}


NON_COMBAT = ("equip", "scrap", "advance")


def run_turn(game: GameState, moves: list[dict], text: str) -> dict:
    """Resolve one turn of 1 or 2 moves, following the combo rules."""
    first = moves[0]
    if len(moves) == 1:
        return safe_move(game, first, text)
    second = moves[1]
    # The first inspect of a fight is free, so any move can follow it this turn.
    if first["action"] == "inspect" and game.free_inspect and game.in_combat:
        return {"action": "combo", "steps": [safe_move(game, first, text), safe_move(game, second, text)]}
    # Combat combo: evade or inspect, then a counter-attack if the roll succeeds.
    if first["action"] in ("evade", "inspect", "brace") and second["action"] == "attack" and game.in_combat:
        slot = second.get("slot", "any")
        slot = game.find_slot(text) if slot == "any" else slot
        try:
            return game.reaction_combo(first["action"], "best" if slot == "any" else slot)
        except ValueError as exc:
            return {"action": "blocked", "reason": str(exc)}
    # Two non-combat moves ("scrap it and march on") simply happen in order.
    if first["action"] in NON_COMBAT and second["action"] in NON_COMBAT:
        return {"action": "combo", "steps": [safe_move(game, first, text), safe_move(game, second, text)]}
    # Anything else: only the first move happens this turn.
    facts = safe_move(game, first, text)
    reason = ("Closing the distance took the whole turn; the strike has to wait until next turn."
              if facts.get("action") == "close_in"
              else "There was no opening for a second move this turn.")  # vague on purpose: combos are for players to discover
    facts["skipped_move"] = {
        "move": second["action"],
        "reason": reason,
    }
    return facts


def handle_typed(text: str) -> None:
    """Turn the player's typed message into 1 or 2 moves, then let the engine run them."""
    game: GameState = st.session_state.game
    text = narrator.clean_input(text)
    if not text:
        return
    # Cheap first: short plain commands ("dodge", "scrap it", "dodge and counter")
    # need no AI. Anything longer or mixed costs one extra Gemini call.
    moves = narrator.match_keywords(text)
    if moves is None:
        try:
            moves = narrator.interpret(text, game.situation())
        except narrator.NarratorError as exc:
            # Gemini is down or rate-limited: fall back to best-effort keywords,
            # so typed moves still work. Only truly unclear text becomes flavour.
            # Only the "understand the input" call failed; narration may still work.
            st.session_state.note = f"Couldn't ask Gemini what you meant, so simple keyword matching read your move. ({exc})"
            moves = narrator.match_keywords(text, strict=False) or [{"action": "free_action"}]

    try:
        facts = run_turn(game, moves, text)
    except Exception:  # a bug should never crash the game: show it as a fumble
        st.session_state.note = "Something went wrong with that move, so nothing happened. Try again."
        facts = {"action": "free_action", "situation": game.situation()}
    facts["player_said"] = text
    tell(None, facts)  # the player's line is already in the story (see queue_turn)


def queue_turn(player_line: str, work) -> None:
    """Show the player's line right away; run the (slow) turn on the next redraw.

    Streamlit only draws after the script finishes, so a turn that waits on Gemini
    would hide the player's message until the end. Instead we store the work and
    rerun: the next run draws the message, then runs the work under a spinner.
    """
    st.session_state.story.append(("user", player_line, {}))
    st.session_state.warning = None  # messages describe this new turn only
    st.session_state.note = None
    st.session_state.pending = ("The runes flicker as your golem's will takes shape...", work)
    st.rerun()


def hp_bar(label: str, current: int, maximum: int, colour: str) -> None:
    """Draw a coloured health bar (st.progress can't change colour)."""
    pct = max(0, min(100, round(100 * current / maximum)))
    st.markdown(
        f"""<div style="font-size: 14px; margin-bottom: 4px;">{label} {current} / {maximum}</div>
        <div style="background: rgba(128,128,128,0.25); border-radius: 6px; height: 14px; overflow: hidden;">
          <div style="width: {pct}%; height: 100%; background: {colour}; transition: width 0.4s;"></div>
        </div>""",
        unsafe_allow_html=True,
    )


PANEL_WIDTH = "min(300px, 26vw)"


PANEL_STRIP = "3rem"  # how much of a collapsed panel stays on screen (its arrow)
SLIDE = "transform 0.35s ease, padding 0.35s ease"


def add_side_panel_css(left: bool, right: bool) -> None:
    """Pin the panels to the screen edges; a collapsed panel slides out, leaving its arrow."""
    dark = st.context.theme.type != "light"
    panel_bg = "rgb(33, 32, 29)" if dark else "rgb(240, 242, 246)"
    pad_left = f"calc({PANEL_WIDTH} + 2rem)" if left else f"calc({PANEL_STRIP} + 2rem)"
    pad_right = f"calc({PANEL_WIDTH} + 2rem)" if right else f"calc({PANEL_STRIP} + 2rem)"
    # Slide almost all the way off screen; the strip with the arrow stays visible.
    left_shift = "none" if left else f"translateX(calc(-100% + {PANEL_STRIP}))"
    right_shift = "none" if right else f"translateX(calc(100% - {PANEL_STRIP}))"
    st.markdown(
        f"""<style>
        .st-key-player_panel, .st-key-enemy_panel {{
            position: fixed; top: 0; bottom: 0; width: {PANEL_WIDTH};
            padding: 4.5rem 1.25rem 1.5rem; overflow-y: auto; overflow-x: hidden;
            background: {panel_bg}; z-index: 999989;  /* just under the top menu bar */
            transition: {SLIDE};
        }}
        /* Keep the inner edge free for the arrow, so a collapsed strip shows only it. */
        .st-key-player_panel {{ left: 0; padding-right: {PANEL_STRIP}; transform: {left_shift} !important; }}
        .st-key-enemy_panel {{ right: 0; padding-left: {PANEL_STRIP}; transform: {right_shift} !important; }}
        .st-key-toggle_player, .st-key-toggle_enemy {{
            position: absolute; top: 4.6rem; width: auto !important; z-index: 1;
        }}
        .st-key-toggle_player {{ right: 0.4rem; }}
        .st-key-toggle_enemy {{ left: 0.4rem; }}
        [data-testid="stMainBlockContainer"], [data-testid="stBottomBlockContainer"] {{
            padding-left: {pad_left}; padding-right: {pad_right}; max-width: none;
            transition: {SLIDE};
        }}
        </style>""",
        unsafe_allow_html=True,
    )


if "game" not in st.session_state:
    new_game()
elif not isinstance(st.session_state.game, GameState):
    # The code was updated while this tab was open: the saved game was built from
    # the OLD classes (old rules, old weapons), so start a fresh run with the new ones.
    new_game()
    st.session_state.note = "The game's rules were updated, so a new run has started."
game: GameState = st.session_state.game

def sample_card(text: str) -> None:
    """A small bordered example box for the How to play guide."""
    with st.container(border=True):
        st.markdown(text)


@st.dialog("How to play", width="medium")
def how_to_play() -> None:
    """Pop-up guide with tabs and real UI pieces as examples."""
    basics, dice_tab, fight, gear = st.tabs(["✍️ Basics", "🎲 Dice", "⚔️ Fighting", "🛠️ Gear"])
    with basics:
        st.markdown(
            "- **Type what you do**, in your own words.\n"
            "- Or click a **quick action** under the story.\n"
            "- Beat all **4 guardians** to win. If your golem falls, the run ends."
        )
        sample_card("🗿 *fire the bolt-thrower at its legs*  \n🗿 *I duck behind the burned wall*  \n"
                    "🗿 *scrap it and march on*")
        hp_bar("Your HP", 72, MAX_HP, "#43a047")
        st.info("💡 **We encourage you to be creative in how you fight.** Use the terrain, "
                "trick the enemy, try something bold. The world may reward a clever idea.")
    with dice_tab:
        st.markdown(f"- **Attacks:** weapon damage **+ 1d{PLAYER_DIE}**\n"
                    f"- **Risky moves** (dodge, inspect, back off, stunts): **d20, need {EVADE_TARGET}+**")
        dice.show_dice({"label": "Damage roll", "value": 4, "sides": PLAYER_DIE,
                        "result": "14 + 4 = 18 damage", "colour": "#ff9800"}, "help-dmg", animate=False)
        st.markdown("- **Failed a check?** The next one has **advantage**: two d20s, keep the higher.")
        dice.show_dice({"label": f"Evasion roll (need {EVADE_TARGET}+) · advantage", "value": 15,
                        "values": [6, 15], "sides": CHECK_DIE, "result": "Dodged!",
                        "colour": "#4caf50"}, "help-adv", animate=False)
    with fight:
        st.markdown("- **🏹 Far:** only ranged weapons reach. The enemy must close in first.\n"
                    "- **⚔️ Near:** melee range. **↩️ Back off** (d20) to get distance again.\n"
                    "- ⚠️ Some fights are **ambushes**: the enemy strikes first.")
        sample_card("**Range:** ⚔️ Near, melee range  \n**Next move:** it crouches for a leg sweep")
        st.markdown("- **Read the next move** and answer it well for a bonus "
                    "(dodge a sweep, brace a grab).\n"
                    "- 🛡️ **Brace** halves the next hit. 💨 **Evade** dodges it on a good roll.")
        st.caption("💡 Plain attacks work, but creative ideas often work better.")
    with gear:
        st.markdown("- Each **slot** holds its own weapon with its own **cooldown**.\n"
                    "- ✊ Your **fists** are always ready.")
        sample_card("**Left Arm:** Rusted Halberd  \n14 dmg, cooldown 1, melee · *ready*  \n"
                    "**Right Shoulder:** Bolt-Thrower  \n22 dmg, cooldown 2, ranged · *recharging, 1 turn(s)*")
        st.markdown(f"- Beaten enemies drop their weapon: **equip** it or **scrap** it for EXP.\n"
                    f"- Every **{EXP_PER_LEVEL} EXP** is a level: more damage on every hit.\n"
                    f"- 🔍 **Inspect** finds a weak point: **{WEAK_POINT_MULTIPLIER}x** damage next hit. "
                    "Your first inspect each fight is **free**.")


# --- Intro card: shown once, before the first run starts -------------------
if not st.session_state.get("started"):
    st.title("Scrapforged")
    st.markdown(
        "*The faction rules the realm with iron golems. You pilot a patched-together "
        "one, built from scrap and old runes.*\n\n"
        "*March through four strongholds, tear the weapons off every guardian you "
        "beat, and break whatever waits on the Sunken Throne.*"
    )
    with st.container(horizontal=True):
        if st.button("Begin", type="primary"):
            st.session_state.started = True
            st.rerun()
        if st.button("📖 How to play", key="intro_help"):
            how_to_play()
    st.stop()  # nothing else is drawn until the player begins

# --- Header with panel toggles --------------------------------------------
title_col, toggle_col = st.columns([3, 2], vertical_alignment="bottom")
title_col.title("Scrapforged")
with toggle_col, st.container(horizontal=True, horizontal_alignment="right"):
    if st.button("📖 How to play", key="header_help"):
        how_to_play()
    show_quick = st.toggle("Quick actions", value=True, key="show_quick")
    if not st.session_state.get("player_open", True) and st.button("Restart run", key="restart_header"):
        new_game()
        st.rerun()

# Streamlit only has a LEFT sidebar, so both side panels are ordinary
# containers pinned to the screen edges with a little CSS. That keeps them
# symmetrical. Each panel's arrow button slides it in or out.
show_player = st.session_state.setdefault("player_open", True)
show_enemy = st.session_state.setdefault("enemy_open", True)
add_side_panel_css(show_player, show_enemy)


def flip_panel(key: str) -> None:
    """Arrow button callback: open a collapsed panel, or collapse an open one."""
    st.session_state[key] = not st.session_state[key]


# --- Left panel: the player's golem ----------------------------------------
# Both panels are always drawn: collapsing only slides them off screen (CSS),
# which is what lets the slide animate.
with st.container(key="player_panel"):
    st.button("«" if show_player else "»", key="toggle_player", on_click=flip_panel,
              args=("player_open",), help="Hide this panel" if show_player else "Show the golem panel")
    st.subheader("Golem status")
    hp_bar("HP", game.hp, MAX_HP, "#43a047")
    exp_into_level = game.exp % EXP_PER_LEVEL
    st.progress(exp_into_level / EXP_PER_LEVEL,
                text=f"Level {game.level}  ·  EXP {exp_into_level} / {EXP_PER_LEVEL}")
    if game.in_combat:
        st.caption("🔍 Free inspect: **ready** (once per fight)" if game.free_inspect
                   else "🔍 ~~Free inspect~~ used this fight")
    if game.advantage:
        st.caption("🎲🎲 **Advantage ready:** your next d20 check rolls twice and keeps the higher")
    if game.weak_point:
        st.caption(f"Weak point spotted: {WEAK_POINT_MULTIPLIER}x damage on your next attack")
    if game.level_bonus:
        st.caption(f"Level bonus: +{game.level_bonus} damage on every attack")

    st.markdown("**Loadout**")
    for slot in (*SLOTS, FISTS):
        weapon = game.weapon_in(slot)
        label = slot.replace("_", " ").title()
        if weapon is None:
            st.write(f"**{label}:** empty")
            continue
        if game.is_ready(slot):
            status = "ready"
        else:
            status = f"recharging, {game.cooldowns[slot]} turn(s)"
        cd = f", cooldown {weapon.cooldown}" if weapon.cooldown else ""
        reach = "ranged" if weapon.ranged else "melee"
        st.write(f"**{label}:** {weapon.name}  \n{weapon.damage} dmg{cd}, {reach} · *{status}*")

    st.markdown("**Location**")
    st.write(f"{game.location.name}  ({game.location_index + 1}/{len(game.world)})")
    st.divider()
    if st.button("Restart run"):
        new_game()
        st.rerun()

# --- Right panel: the enemy, mirroring the player's panel ------------------
with st.container(key="enemy_panel"):
    st.button("»" if show_enemy else "«", key="toggle_enemy", on_click=flip_panel,
              args=("enemy_open",), help="Hide this panel" if show_enemy else "Show the enemy panel")
    st.subheader("Enemy status")
    enemy = game.enemy
    if game.in_combat or game.pending_salvage is not None:
        st.markdown(f"**{enemy.name}**" + ("  · *Boss*" if game.is_boss else "")
                    + ("  · *Ambush!*" if game.location.ambush else ""))
        hp_bar("HP", game.enemy_hp, enemy.hp, "#e53935")
        if game.in_combat:
            st.markdown("**Range:** 🏹 Far, only ranged weapons reach" if game.far
                        else "**Range:** ⚔️ Near, melee range")
            if not game.far:  # the telegraph: what it's about to do
                tell_text, factor, answers, _ = ENEMY_INTENTS[game.intent]
                st.markdown(f"**Next move:** it {tell_text}")
                if answers:
                    st.caption("Answer it with the right move for a bonus.")
        if game.enemy_hp == 0:
            st.caption("Destroyed")
        if game.enemy_effects:
            st.markdown("**Conditions**")
            for name, left in game.enemy_effects.items():
                st.write(f"{name.title()}: {IMPROVISE_EFFECTS[name][0]} ({left} left)")
        st.markdown("**Armament**")
        st.write(f"{enemy.weapon.name}  \nHits for {ENEMY_HIT_MIN}–{ENEMY_HIT_MAX} each turn")
        st.markdown("**Salvage**")
        st.write(f"Drops the {enemy.weapon.name}  \n{enemy.weapon.damage} dmg, cooldown "
                 f"{enemy.weapon.cooldown}, {enemy.weapon.kind} slot")
    else:
        st.write("No enemy in sight.")
    st.markdown("**Location**")
    st.write(game.location.name)
    st.caption(game.location.description)

# --- Main area: the story ---------------------------------------------------
def draw_last_rolls() -> None:
    """Show the latest turn's dice; they only tumble the first time they're drawn."""
    new_roll = st.session_state.roll_id != st.session_state.get("shown_roll_id")
    st.session_state.shown_roll_id = st.session_state.roll_id
    for i, roll in enumerate(st.session_state.last_rolls):  # combos roll one die per step
        dice.show_dice(roll, f"{st.session_state.roll_id}-{i}", animate=new_roll, delay_ms=i * 1100)


story = st.session_state.story
rolls_at = st.session_state.get("rolls_at", -1) if st.session_state.get("last_rolls") else -1
for index, (role, text, *extra) in enumerate(story):  # extra = number colours, if any
    if index == rolls_at:
        draw_last_rolls()
    marks = extra[0] if extra else {}
    with st.chat_message(role, avatar="🗿" if role == "user" else "📜"):
        st.markdown(highlight(text, marks))
if rolls_at == len(story):  # the narration for these dice is still being written
    draw_last_rolls()
# A turn happens in steps over several redraws: understand + resolve the move,
# then (with the dice already on screen) narrate it. Each step runs here.
pending = st.session_state.pop("pending", None)
if pending is not None:
    label, work = pending if isinstance(pending, tuple) else ("Thinking...", pending)
    with st.chat_message("assistant", avatar="📜"):
        with st.spinner(label):
            work()
    st.rerun()
if st.session_state.warning:  # set only when the narration itself fell back
    st.warning(f"AI narration offline, using the simple fallback. ({st.session_state.warning})")
if st.session_state.get("note"):
    st.caption(f"ℹ️ {st.session_state.note}")

# --- Input: type what you want to do (the main way to play) --------------
game_over = game.is_dead or game.victory
typed = st.chat_input(
    "The run is over. Start a new one below." if game_over
    else "What do you do? e.g. 'fire the bolt-thrower at its legs' or 'I duck behind the wall'",
    disabled=game_over,
)
if typed and narrator.clean_input(typed):
    queue_turn(narrator.clean_input(typed), lambda: handle_typed(typed))

# --- Quick actions: buttons for the moves the engine allows right now ----
if game.is_dead:
    st.error("Your golem falls. The run is over.")
    if st.button("Try again", type="primary"):
        new_game()
        st.rerun()
elif game.victory:
    st.success("The Corruption is broken. The realm is free!")
    if st.button("Play again", type="primary"):
        new_game()
        st.rerun()
elif show_quick:
    st.caption("Quick actions")
    if game.in_combat:
        with st.container(horizontal=True):
            if game.far:
                if st.button("🏃 Close in", help="Charge to melee range. The enemy is closing in too, so nobody gets hit"):
                    queue_turn("I charge in!", lambda: act(None, game.close_in))
            else:
                if st.button("↩️ Back off", help=f"d20 check: on {BACK_OFF_TARGET}+, break away to Far range and its strike misses"):
                    queue_turn("I back off!", lambda: act(None, game.back_off))
            for slot in game.ready_attacks():
                weapon = game.weapon_in(slot)
                if not game.can_reach(slot):
                    continue  # melee weapons can't reach from Far
                if st.button(f"⚔️ {weapon.name}", key=f"atk_{slot}", help=f"{weapon.damage} damage + 1d{PLAYER_DIE}"):
                    queue_turn(f"I attack with my {weapon.name}!", lambda s=slot: act(None, game.attack, s))
            free = " Free action: your first inspect each fight doesn't use your turn." if game.free_inspect else ""
            if st.button("🔍 Inspect (free)" if game.free_inspect else "🔍 Inspect",
                         help=f"Perception roll: on {INSPECT_TARGET}+, {WEAK_POINT_MULTIPLIER}x damage on the next attack.{free}"):
                queue_turn("I look for a weak point.", lambda: act(None, game.inspect))
            if st.button("🛡️ Brace", help="Take half damage this turn"):
                queue_turn("I brace myself.", lambda: act(None, game.brace))
            if st.button("💨 Evade", help=f"Evasion roll: on {EVADE_TARGET}+, dodge the hit completely"):
                queue_turn("I dive for cover.", lambda: act(None, game.evade))
    elif game.pending_salvage:
        weapon = game.pending_salvage
        st.info(f"Salvage: **{weapon.name}** ({weapon.damage} damage, cooldown {weapon.cooldown}, {weapon.kind} slot)")
        slots = [s for s in SLOTS if weapon.fits(s)]
        slot = st.selectbox("Mount it on", slots, format_func=lambda s: s.replace("_", " ").title())
        with st.container(horizontal=True):
            if st.button("Equip"):
                queue_turn(f"I mount the {weapon.name}.", lambda s=slot: act(None, game.equip_salvage, s))
            if st.button("Scrap for EXP"):
                queue_turn(f"I scrap the {weapon.name}.", lambda: act(None, game.scrap_salvage))
    else:
        if st.button("March to the next location"):
            queue_turn("Onward.", lambda: act(None, game.advance))
