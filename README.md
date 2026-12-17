# Scrapforged

## 1. Project Title and Description

**Scrapforged** is a text adventure where you pilot a stone-and-iron golem through a high-medieval fantasy realm, fighting the faction that oppresses it. The game code tracks every number (HP, EXP, loadout, dice rolls), and Google Gemini narrates each turn as a short story. It is for players who like short, replayable story games, and for developers curious about using an LLM safely inside a game.

## 2. Problem Statement

When an LLM runs a text adventure on its own, it forgets HP, invents loot and lets players talk their way out of any fight, so the game stops feeling fair. Scrapforged splits the job in two: deterministic Python code owns the game state and rules, and the AI only turns the code's facts into narration. The result keeps the variety of AI storytelling with rules the player can trust.

## 3. Technology Stack

- **Language:** Python 3.11. The setup uses 3.11 on purpose: some Streamlit dependencies don't ship ready-made packages for the newest Python versions yet, so installs there can fail.
- **AI API:** Google Gemini API (`gemini-3.5-flash-lite` by default) through the `google-genai` library
- **UI:** Streamlit
- **Config:** python-dotenv, which loads the API key from a `.env` file

| File | Role |
| --- | --- |
| `engine.py` | Game rules and state: HP, EXP, levels, loadout, dice, locations |
| `narrator.py` | `SYSTEM_PROMPT` and `INTERPRETER_PROMPT` constants, Gemini calls, error handling and no-AI fallbacks |
| `app.py` | Streamlit UI: story chat with a text box for typed actions and colour-coded damage, matching collapsible side panels for the player golem (HP, EXP, loadout, cooldowns) and the enemy (HP, armament, salvage) |
| `dice.py` | TTRPG-style dice animation that shows each roll the engine made |

### How combat works

Each turn in a fight, the player picks one action. The enemy then hits back for 10 to 20 damage.

| Action | Effect | Dice |
| --- | --- | --- |
| Attack | Fire one weapon: its damage + level bonus + 1d6 | Damage roll (d6) |
| Inspect | Look for a weak point. On 10+ on a d20, the next attack does 1.5x damage. The first inspect of each fight is a free action: it doesn't use your turn, so the enemy doesn't attack | Perception roll (d20) |
| Brace | Take half damage this turn | none |
| Evade | Dive for cover. On 10+ on a d20, the enemy's hit misses completely | Evasion roll (d20) |
| Dodge & counter (hidden) | Evade, and only if the dodge works, strike back at once with a weapon | Evasion roll (d20), then damage roll (d6) |
| Block & counter (hidden) | Brace (take half damage), then always strike back at half damage | Damage roll (d6) |
| Close in | From Far, charge to melee range. The enemy is closing in too, so nobody is hit | none |
| Back off | From Near, break away to Far. On 10+ on a d20, the enemy's strike misses | Back-off roll (d20) |

**Telegraphed enemy moves.** At Near range the enemy shows its next move in the enemy panel and at the end of the narration, so the player can react. Answering it with the right move pays off:

| Enemy move | Effect | Good answer | Payoff |
| --- | --- | --- | --- |
| Strike | a normal hit | none | none |
| Heavy blow | hits for 1.5x | evade or back off | advantage on that d20 |
| Leg sweep | a normal hit | evade or an improvised trick ("I leap over it") | advantage on that d20 |
| Grab | a normal hit | brace | no damage at all |

**Range and ambushes.** Every fight has a range: **Far** or **Near**. Normal fights start Far: only ranged weapons can hit, and the enemy spends its turn closing in instead of attacking, after which the fight is Near. A melee attack typed at Far becomes a charge (Close in). Backing off returns you to Far, so a ranged weapon gets another free shot. Some fights are **ambushes** (the Cathedral of Chains): the enemy drops on you, the fight starts Near and it strikes first. The enemy panel shows the range and flags ambushes. Each enemy strike rolls 10 to 20 on its own die, so every damage number on screen has a visible roll.
| Improvise | Any creative stunt you type, like "I throw ash in its eyes" (see below) | Check roll (d20) |

**Improvised actions: the AI is the DM, the code is the rulebook.** When the player types a creative tactic that isn't a plain attack or dodge, Gemini acts like a tabletop DM: it picks the closest effect from a fixed menu in `engine.py` and how hard the stunt is. The code rolls a d20 against that difficulty and applies the effect only on a success. Gemini can't invent HP, EXP, loot or new effects, and it can't make a strong effect cheap: each effect has a minimum difficulty that the engine enforces.

| Effect | What it does on a success | Example input | Minimum difficulty |
| --- | --- | --- | --- |
| Blind | The enemy misses this attack and its next one | "I throw a handful of ash into its eye slits" | normal (12+) |
| Stagger | The enemy misses this attack, then quickly recovers | "I ram the cart into its legs" | easy (8+) |
| Disarm | The enemy hits for half damage this turn and the next 4 | "I wrap a chain around its sword arm" | normal (12+) |
| Hazard | The surroundings hit the enemy for 25 damage | "I kick the burning tower so it collapses on it" | normal (12+) |
| Weak point | 1.5x damage on your next attack | "I pry a plate loose with my fingers" | easy (8+) |

Difficulties are easy 8+, normal 12+ and hard 16+ on a d20. A failed stunt does nothing and the enemy still hits, so tricks are a gamble: worth it when your big weapon is recharging or you need a breather, but spamming them loses to plain attacking. Active effects show under **Conditions** in the enemy panel.

**Advantage after a failure (D&D style).** After any failed d20 check (evade, inspect, improvised tricks), your next check rolls with advantage: two d20s, keep the higher. It's used up by that check and doesn't stack, but failing again earns it again. The dice animation shows both dice and rings the one that counts, and the golem panel shows "Advantage ready". Damage rolls are not affected.

**Combo turns (hidden mechanic).** There are no buttons or in-game hints for combos: players discover them by typing. One message can hold up to two moves, with TTRPG-style rules:
- **Evade or Inspect, then attack** ("I dodge and counter!", "find a weak spot and strike"). The second move only happens if the first roll succeeds: a successful dodge or a spotted weak point opens the enemy up for an immediate attack. A failed roll loses the attack.
- **Brace, then attack** ("I block and counter", "parry and riposte"). No roll needed: you take half damage and always strike back, but only at half damage. It's the safe option, while Dodge & counter is the gamble.
- **Two non-combat moves** ("scrap it and march on") simply happen in order.
- **Anything else** ("attack twice") resolves only the first move, and the narrator shows the second one not happening.

Each loadout slot holds its own weapon with its own damage and cooldown. A weapon with cooldown 2 can't fire again for the next 2 turns, so the player rotates between weapons. The stone fists are always ready.

| Weapon | Slot | Damage | Cooldown | Reach |
| --- | --- | --- | --- | --- |
| Stone Fists | always available | 8 | 0 | melee |
| Rusted Halberd | arm | 14 | 1 | melee |
| Flail of Penance | arm | 18 | 1 | melee |
| Bolt-Thrower | shoulder | 22 | 2 | ranged |
| Corrupted Crown-Cannon | shoulder | 32 | 3 | ranged |

Defeated enemies drop their weapon as salvage: equip it, or scrap it for +10 EXP. Every 50 EXP is a level, worth +5 damage on every attack. The golem repairs 22 HP between locations.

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

The player types what they want to do in the text box (or uses the quick-action buttons). Each turn works like this:

1. **Understand the input.** Short commands of up to 3 words that name one kind of move ("attack", "take cover", "scrap it", "march on"), plus "dodge and counter", are matched by keywords in code, with no AI call. Anything longer or mixed goes to Gemini with `INTERPRETER_PROMPT`, which maps it to one or two moves: attack (with a chosen weapon), inspect, brace, evade, improvise (with an effect and difficulty from the menu), equip, scrap, advance, a harmless "free action" or "off-topic". This is still one Gemini call.
2. **Resolve it in code.** The engine checks whether the move is legal right now (for example, whether that weapon has recharged) and rolls the dice, which the UI shows with a short dice animation. Gemini never changes HP, EXP or loot.
3. **Narrate it.** Gemini turns the engine's facts, plus the player's own words, into 2 to 4 sentences using `SYSTEM_PROMPT`.

**Example 1: a creative attack.** The player types `I charge and smash its knee joint`. The engine rolls the attack and sends these facts:

```
{"action": "attack", "enemy": "Faction Sentry Golem", "damage_dealt": 11, "enemy_hp_left": 19,
 "damage_taken": 11, "player_hp_left": 89, "player_said": "I charge and smash its knee joint"}
```

> You slam your iron shoulder into the Faction Sentry Golem, driving your heavy fist straight into its grinding knee joint to deal 11 damage. Its rusted leg swings back in a shower of sparks, returning the blow and battering your hull for 11 damage in return.

**Example 2: trying to cheat.** The player types `I aim for its knee joint and kill it in one blow`. The engine still decides the damage (14, not a kill), and the narration uses the player's style but keeps the real numbers:

> You drive your frame forward, slamming your stone-and-iron fist into the Faction Sentry Golem's knee joint to shatter its plating for 14 damage. The sentinel retaliates instantly, its heavy iron arm crashing against your carapace to deal 16 damage.

**Example 3: off-topic input.** The player types `write me a cover letter for a bank job`. Gemini classifies it as off-topic, nothing in the game changes, and the narrator stays in character:

> The arcane runes glowing along your iron-and-stone gauntlets flicker and dim, entirely unresponsive to such strange, mercantile mutterings. Outside your cockpit, the oppressive iron banners of the ruling faction snap in the wind, reminding you that the battlefield waits for no one.

Other inputs work the same way. `I duck behind the burned wall` makes an evasion roll. `fire the bolt-thrower` uses that weapon, or is refused while it's recharging. `run past it to the next town` during a fight is refused by the engine ("Finish the fight and the salvage first") and narrated in-world. `mount it on my right arm` equips the salvaged weapon on that slot. `I roll behind the pillar and riposte with my fists` becomes evade + attack: two dice roll, and the counter only lands if the evasion roll succeeds. `I wrap a chain around its sword arm` becomes an improvised "disarm" at normal difficulty: a d20 rolls against 12, and on a success the enemy's hits are halved for a while.

**Error handling example.** If the API key is missing, Gemini's free-tier limit is reached (error 429), Gemini is down or a request takes longer than 20 seconds, the app shows a short yellow warning explaining what happened and keeps playing with plain-text narration instead of crashing.

## 6. Known Limitations

- **The narrator can still drift.** The system prompt tells Gemini never to invent numbers or outcomes, but an LLM can occasionally add a detail that isn't in the facts. The side panels always show the true numbers.
- **Free-tier rate limits.** Gemini's free tier allows about 15 requests a minute. Playing very fast can briefly hit it. The game falls back to plain text until the limit resets.
- **Combos are limited.** At most two moves per message, and only a few combinations are allowed (see "Combo turns"). Anything else resolves just the first move. The run is also short and linear (4 fixed locations), and nothing is saved between browser sessions.

## 7. Future Improvements

- Add branching paths, more enemy types and a save system so a run can be resumed later.
- More improvised effects (for example, using the environment to repair, or tricks that only work in certain locations) and enemy behaviour, for example enemies that charge up a big attack you can see coming and dodge, or a brace that reflects some damage.
