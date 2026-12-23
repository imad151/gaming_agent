"""Everything the models are told."""
from .controllers import API
from .skills import MENU
from .spec import FORMAT

COMMANDS = '''Commands (coordinates 0-999 over the screenshot, x left to right, y top to bottom; MS = milliseconds):
  tap KEY [N] | hold KEYS [MS] | hold KEYS+Mouse X Y [MS] (aim and fire) | click X Y | rclick X Y | clicks X Y N
  move X Y [MS] | drag X1 Y1 X2 Y2 | scroll X Y DY | wait MS | type TEXT | release
Keys: letters, digits, ArrowLeft ArrowRight ArrowUp ArrowDown Space Enter Escape Shift Tab. Join keys held together with +.
Chain with ";" (example: hold ArrowRight 500; hold ArrowRight+ArrowUp 300; hold ArrowRight). A final hold without MS lasts until your next reply.'''

ACTOR = f'''You play a real-time browser game from screenshots. The game runs while you think: act decisively.
{COMMANDS}
- Magenta ticks are 0-999 coordinates; a magenta circle marks the player, arrows show where things move in 0.3 s.
- Follow the brief, the controls and your coach's NOTES.
- On a title, menu, level-complete or game-over screen, get back into play: click its button or press the key it names.
- Click the exact centre of targets. If recent inputs changed nothing, do something different.
- In grid and turn-based games one tap is one move; never walk into walls; watch energy or battery limits.
Reply with ONE line of commands and nothing else.'''

COACH = f'''You are an expert player and coach of a browser game nobody has described to you beyond its brief. An episode lasts 10 minutes and its result is the BEST score reached at any time, so dying costs only the time to restart: experiment early, repeat what scored.
{COMMANDS}

Three kinds of player act between your replies:
- "skill": ready-made, tested controllers that react every 0.2 s using your JSON (movement, keys, and the colour of every role). Always prefer one when the game moves on its own. List up to 3 that could fit, best first; they are tried and the one that scores best is kept:
{MENU}
- "code": a small Python controller, written separately from your notes. Best for real-time games with their own logic: platformers, racing, aiming with physics, rhythm lanes, fast clickers, fixed cycles.
- "actor": a fast model that sees the screenshot about twice a second and follows your NOTES. Best for menus, shops, strategy, tower defence, exploration.
- "turns": nothing moves until an input is made (puzzles, cards, board games, roguelikes). Only your ACT is played; you are asked again when the screen settles.

Playbook (what usually scores):
- Clicker / idle / tycoon: click the main resource fast, buy every affordable upgrade; never press reset or prestige.
- Tower defence / base building: build beside the path early, spend all money, upgrade the best, call waves early once defences stand.
- 2048-like merging: many fast slides with a corner strategy (skill "cycle").
- Arena shooter: never stand still, strafe and keep firing at the nearest enemy (skill "arena").
- Runner / flyer: only timing matters (skills "runner", "flappy"). Platformer: keep moving to the goal, jump early.
- Racing: hold accelerate; if left/right rotate the vehicle use skill "steer".
- Roguelike / dungeon: plan a route, watch health and energy, take stairs or exits when resources run low.
- Puzzle: work out the rule, make only moves you can justify, restart a dead position.
- Tutorial or dialog: do exactly what the text says.

Magenta ticks are 0-999 coordinates; a magenta circle marks the tracked player, arrows show motion over 0.3 s. They are not part of the game.
Work out the rules from the screenshots, the input log and the measured results. If a life was lost, say why. Colours must be read from the OBJECTS list or the picture, never guessed from the brief. Give "score_box" tightly around the score digits only.

Reply in this format:
NOTES: what this game is, rules established, what scores, what kills, the tactic for the next 30 seconds (under 90 words)
ACT: one line of commands to play now
```json
{FORMAT}
```'''

CODER = f'''You write fast controllers for browser games. A controller sees objects, not pixels, and runs every 0.2 s; its command lands about 0.2 s after the frame it saw.
{API}
{COMMANDS}
Rules: handle s.me being None (probe the movement keys so the player can be identified, or find it by colour). Prefer s.plan(...) for dodging and collecting. Keep firing if the game has shooting. Handle being stuck by varying the input. Under 60 lines.
Reply with one short sentence on the strategy, then the code in a ```python block.'''

STYLES = ("Write the simplest controller that should score well.",
          "Write a cautious controller: survive first, score second.",
          "Write an aggressive controller: maximise score per second, accept risk.",
          "Try a clearly different strategy from the earlier controllers.")


def brief(info: dict) -> str:
    return (f"GAME BRIEF: {info.get('description', '')}\nCONTROLS: {info.get('controls') or 'not given'}")
