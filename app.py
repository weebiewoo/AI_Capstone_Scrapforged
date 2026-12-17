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


def act(player_line: str, action, *args) -> None:
    """Run an engine action safely and narrate the result."""
    try:
        facts = action(*args)
    except ValueError as exc:  # an illegal move; the engine refuses it
        st.session_state.warning = str(exc)
        return
    tell(player_line, facts)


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
    st.warning(f"Narrator offline, using plain text. ({st.session_state.warning})")

# --- Choices: only the moves the engine allows right now -----------------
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
elif game.in_combat:
    if st.button(f"Attack the {game.enemy.name}", type="primary"):
        act("I attack!", game.attack)
        st.rerun()
elif game.pending_salvage:
    weapon = game.pending_salvage
    st.info(f"Salvage: **{weapon.name}** (+{weapon.damage} damage, {weapon.kind} slot)")
    slots = [s for s in SLOTS if weapon.fits(s)]
    slot = st.selectbox("Mount it on", slots, format_func=lambda s: s.replace("_", " ").title())
    col1, col2 = st.columns(2)
    if col1.button("Equip", type="primary"):
        act(f"I mount the {weapon.name}.", game.equip_salvage, slot)
        st.rerun()
    if col2.button("Scrap for EXP"):
        act(f"I scrap the {weapon.name}.", game.scrap_salvage)
        st.rerun()
else:
    if st.button("March to the next location", type="primary"):
        act("Onward.", game.advance)
        st.rerun()
