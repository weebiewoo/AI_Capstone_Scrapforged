"""Scrapforged Streamlit UI. Run with:  streamlit run app.py

How Streamlit works (C++ reader's note): this whole file re-runs top to
bottom on every button click, like a game loop that redraws each frame.
`st.session_state` is the one place that survives between runs, so the
GameState and the story log live there.
"""

import streamlit as st

import narrator
from engine import EXP_PER_LEVEL, MAX_HP, SLOTS, GameState

st.set_page_config(page_title="Scrapforged", page_icon="⚙️", layout="wide")


def tell(player_line: str | None, facts: dict) -> None:
    """Record the player's action, then the narration of its facts."""
    story = st.session_state.story
    if player_line:
        story.append(("user", player_line))
    try:
        text = narrator.narrate(facts, [t for _, t in story])
    except narrator.NarratorError as exc:
        st.session_state.warning = str(exc)
        text = narrator.fallback(facts)
    story.append(("assistant", text))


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
    })


def act(player_line: str, action, *args, player_said: str | None = None) -> None:
    """Run an engine move; if the engine refuses it, narrate the refusal instead."""
    try:
        facts = action(*args)
    except ValueError as exc:  # an illegal move; the engine has the final say
        facts = {"action": "blocked", "reason": str(exc)}
    if player_said:
        facts["player_said"] = player_said
    tell(player_line, facts)


def handle_typed(text: str) -> None:
    """Turn the player's typed message into a move, then let the engine run it."""
    game: GameState = st.session_state.game
    text = narrator.clean_input(text)
    if not text:
        return
    # Cheap first: plain keywords ("attack", "scrap", "march"...) need no AI.
    # Only unclear text costs an extra Gemini call, to save free-tier quota.
    move = narrator.match_keywords(text)
    if move is None:
        try:
            move = narrator.interpret(text, game.situation())
        except narrator.NarratorError as exc:
            st.session_state.warning = str(exc)
            move = {"action": "free_action"}

    action = move["action"]
    if action == "attack":
        act(text, game.attack, player_said=text)
    elif action == "equip":
        if game.pending_salvage is None:
            act(text, game.equip_salvage, "left_arm", player_said=text)  # engine refuses
        else:
            act(text, game.equip_salvage, game.pick_slot(move.get("slot", "any")), player_said=text)
    elif action == "scrap":
        act(text, game.scrap_salvage, player_said=text)
    elif action == "advance":
        act(text, game.advance, player_said=text)
    elif action == "off_topic":
        tell(text, {"action": "off_topic", "player_said": text})
    else:  # free_action: flavour only, no change to the game state
        tell(text, {"action": "free_action", "player_said": text, "situation": game.situation()})


if "game" not in st.session_state:
    new_game()
game: GameState = st.session_state.game

# --- Sidebar: the numbers, straight from the engine ----------------------
with st.sidebar:
    st.header("Golem status")
    st.progress(game.hp / MAX_HP, text=f"HP {game.hp} / {MAX_HP}")
    exp_into_level = game.exp % EXP_PER_LEVEL
    st.progress(exp_into_level / EXP_PER_LEVEL,
                text=f"Level {game.level}  ·  EXP {exp_into_level} / {EXP_PER_LEVEL}")
    st.metric("Damage per hit", f"{game.damage} + 1d6")

    st.subheader("Loadout")
    for slot in SLOTS:
        weapon = game.loadout[slot]
        label = slot.replace("_", " ").title()
        st.write(f"**{label}:** {f'{weapon.name} (+{weapon.damage})' if weapon else 'empty'}")

    st.subheader("Location")
    st.write(f"{game.location.name}  ({game.location_index + 1}/{len(game.world)})")
    if game.in_combat:
        st.write(f"Enemy: {game.enemy.name}, HP {game.enemy_hp} / {game.enemy.hp}")

    st.divider()
    if st.button("Restart run"):
        new_game()
        st.rerun()

# --- Main area: the story ------------------------------------------------
st.title("Scrapforged")
for role, text in st.session_state.story:
    with st.chat_message(role, avatar="🗿" if role == "user" else "📜"):
        st.write(text)

if st.session_state.warning:
    st.warning(f"AI offline, using the simple fallback. ({st.session_state.warning})")

# --- Input: type what you want to do (the main way to play) --------------
game_over = game.is_dead or game.victory
typed = st.chat_input(
    "The run is over. Start a new one below." if game_over
    else "What do you do? e.g. 'I smash its knee joint' or 'mount it on my right arm'",
    disabled=game_over,
)
if typed:
    st.session_state.warning = None
    handle_typed(typed)
    st.rerun()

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
else:
    st.caption("Quick actions")
    if game.in_combat:
        if st.button(f"Attack the {game.enemy.name}"):
            act("I attack!", game.attack)
            st.rerun()
    elif game.pending_salvage:
        weapon = game.pending_salvage
        st.info(f"Salvage: **{weapon.name}** (+{weapon.damage} damage, {weapon.kind} slot)")
        slots = [s for s in SLOTS if weapon.fits(s)]
        slot = st.selectbox("Mount it on", slots, format_func=lambda s: s.replace("_", " ").title())
        col1, col2 = st.columns(2)
        if col1.button("Equip"):
            act(f"I mount the {weapon.name}.", game.equip_salvage, slot)
            st.rerun()
        if col2.button("Scrap for EXP"):
            act(f"I scrap the {weapon.name}.", game.scrap_salvage)
            st.rerun()
    else:
        if st.button("March to the next location"):
            act("Onward.", game.advance)
            st.rerun()
