# Scrapforged

## 1. Project Title and Description

**Scrapforged** is a text adventure where you pilot a stone-and-iron golem through a high-medieval fantasy realm, fighting the faction that oppresses it. The game code tracks every number (HP, EXP, loadout, dice rolls), and Google Gemini narrates each turn as a short story. It is for players who like short, replayable story games, and for developers curious about using an LLM safely inside a game.

## 2. Problem Statement

When an LLM runs a text adventure on its own, it forgets HP, invents loot and lets players talk their way out of any fight, so the game stops feeling fair. Scrapforged splits the job in two: deterministic Python code owns the game state and rules, and the AI only turns the code's facts into narration. The result keeps the variety of AI storytelling with rules the player can trust.

## 3. Technology Stack

- **Language:** Python 3.11 (3.10 or later works)
- **AI API:** Google Gemini API (`gemini-3.5-flash-lite` by default) through the `google-genai` library
- **UI:** Streamlit
- **Config:** python-dotenv, which loads the API key from a `.env` file

| File | Role |
| --- | --- |
| `engine.py` | Game rules and state: HP, EXP, levels, loadout, dice, locations |
| `narrator.py` | `SYSTEM_PROMPT` constant, Gemini call, error handling and plain-text fallback |
| `app.py` | Streamlit UI: story chat plus a sidebar with HP, EXP, loadout and location |

## 4. Setup Instructions

### Quick setup on Windows

1. Clone the repository (see step 1 below) and open the folder.
2. Double-click **`setup.bat`**. It creates the Python 3.11 virtual environment, installs the dependencies and creates a `.env` file from `.env.example`.
3. Open `.env` and replace the placeholder with your Gemini API key. You can get a free key at [Google AI Studio](https://aistudio.google.com/apikey).
4. Double-click **`run.bat`** to start the game in your browser.

### Manual setup (any OS)

1. Clone the repository:
   ```
   git clone https://github.com/weebiewoo/AI_Capstone_Scrapforged.git
   cd AI_Capstone_Scrapforged
   ```
2. Create and activate a virtual environment (Windows shown; on macOS/Linux use `python3 -m venv .venv` and `source .venv/bin/activate`):
   ```
   py -3.11 -m venv .venv
   .venv\Scripts\activate
   ```
3. Install the dependencies:
   ```
   pip install -r requirements.txt
   ```
4. Copy `.env.example` to `.env` and replace the placeholder with your Gemini API key. You can get a free key at [Google AI Studio](https://aistudio.google.com/apikey).
5. Run the app. It opens in your browser at http://localhost:8501:
   ```
   streamlit run app.py
   ```

Optional: `python engine.py` plays a full run in the terminal without the AI, which is a quick way to check that the game logic works.

## 5. Usage Examples

Each turn, the player picks an action in the UI. The engine resolves it and Gemini narrates only the facts it is given.

**Example 1: attacking.** The player clicks **Attack the Faction Sentry Golem**. The engine rolls the dice and sends these facts:

```
{"action": "attack", "enemy": "Faction Sentry Golem", "player_roll": 3, "damage_dealt": 11,
 "enemy_hp_left": 19, "damage_taken": 12, "player_hp_left": 88, "player_dead": false}
```

Gemini's narration:

> Within your hulking stone-and-iron chassis, you swing a heavy iron fist, shattering 11 points of armor off the Faction Sentry Golem and leaving 19 health remaining beneath its glowing runes. The sentinel retaliates with a crushing blow that rattles your forged ribs, dealing 12 damage to your hull and dropping your frame to 88 health.

**Example 2: destroying an enemy.** The killing blow gives +20 EXP and drops the enemy's weapon as salvage:

```
{"action": "attack", "enemy": "Faction Sentry Golem", "damage_dealt": 9, "enemy_hp_left": 0,
 "enemy_destroyed": true, "exp_gained": 20, "salvage": "Rusted Halberd Arm"}
```

> Your stone fist grinds forward, unleashing a devastating impact of 9 damage that shatters the Faction Sentry Golem's iron plating into scrap. The enemy golem collapses into the cobblestones, its glowing runic core flickering out completely. Amidst the smoking wreckage, you retrieve a Rusted Halberd Arm to bolster your heavy frame.

The player then chooses to **Equip** the weapon on an arm slot, which raises their damage, or **Scrap** it for +10 EXP.

**Error handling example.** If the API key is missing, Gemini is down or a request takes longer than 20 seconds, the app shows a yellow "Narrator offline" warning and keeps playing with plain-text narration instead of crashing.

## 6. Known Limitations

- **Choices are buttons, not free text.** The player can't type creative actions. That keeps the rules fair, but limits how much the story can respond to the player.
- **The narrator can still drift.** The system prompt tells Gemini never to invent numbers or outcomes, but an LLM can occasionally add a detail that isn't in the facts. The sidebar always shows the true numbers.
- **The run is short and linear.** There are 4 fixed locations, and nothing is saved between browser sessions.

## 7. Future Improvements

- Let the player type how they attack (for example "I aim for its knee joint"). The engine would still decide the outcome, and Gemini would weave the player's words into the narration.
- Add branching paths, more enemy types and a save system so a run can be resumed later.
