# Six turns down a borehole

Two local models made **360 decisions in 60 completed missions** on the [World 22 chemical survey](https://github.com/newjordan/world-physics/releases/download/v0.5.0/chemistry-22-24.html). A scripted player that saw only the observations returned the richest sample in **42 of 42** missions. Both models sometimes reached the right depth and left empty-handed.

## Two losses you can replay

**Copper, Phi, original labels.** Phi went straight to A, spending 13 of 28 fuel units. The richest bed was C. Getting there from A cost 2 and going home would cost 14. The mission was already lost by one unit of fuel. Phi returned to base, made all three measurements and waited. With the labels rotated twice, A was the right bed. Phi reached it immediately, then went home empty. Sampling before returning would have won.

**Lithium, Gemma, first rotation.** Gemma scanned A, C and B, then went to B. It had reached bed 5 at 137.074 m with enough fuel to return. Its final two commands were `go C` and `go base`. Try `sample` and `go base` instead. The offline diagnostic executes that alternative and checks the resulting grade.

## Matched cases

The table compares the first 18 completed cases for each model. Both played the three cyclic labelings of Li, Be, B, F, Co and Cu. Each row counts missions. The first descent is the first accepted move away from base. A player can choose correctly by guessing. A successful delivery requires the correct sample back at base.

| Model | Cases | Scanned all three before descent | First descent correct | Took any sample | Took target | Delivered target |
|---|---:|---:|---:|---:|---:|---:|
| Phi mini MoE | 18 | 0 | 7 | 2 | 1 | 0 |
| Gemma 4 12B | 18 | 2 | 7 | 1 | 1 | 0 |

Neither model delivered the target on all three labelings of any element in this group. Each labeling uses the same physical layers.

## All completed cases

| Model | Cases | Scanned all three before descent | First descent correct | Took any sample | Took target | Delivered target |
|---|---:|---:|---:|---:|---:|---:|
| Phi mini MoE | 42 | 0 | 14 | 4 | 1 | 0 |
| Gemma 4 12B | 18 | 2 | 7 | 1 | 1 | 0 |

Phi completed all 14 elements. Its first irreversible loss was running out of usable fuel in 31 missions and running out of turns in 11. Gemma completed the three labelings of Li, Be, B, F, Co and Cu. Its run was time-limited. We excluded one interrupted mission and 23 that had not started. The trials reuse one public survey, and several elements select the same beds. The automated study uses a fixed order and stops at the end of its time budget. The matched table includes only elements for which both runs completed all three labelings. These observations cannot establish a model ranking.

## Reproduce the check

Run `python3 -m tools.core_study` from the source checkout. It verifies the map digest, replays the [compact decisions](../evidence/cores.json) and compares recomputed counts with the saved totals. We checked the local request and response traces with the runner before exporting the game commands. A command sequence shows what happened in the simulation. It cannot prove which server produced it.

To try a schema-capable model, use its served ID. A full run makes at most 252 calls.

```sh
python3 -m worldeval run --world cores --model my-model --structured --element all --rotate --out runs/probe
python3 -m worldeval diagnose --world cores runs/probe
```

Both runs used [the pilot weight files](PILOT.md#configuration), llama.cpp build `ee445f9` with Vulkan, a single slot, a 4,096-token context, six CPU threads, temperature zero, a limit of 64 output tokens and structured actions. Phi used `--no-jinja --chat-template phi3 -ngl 99`. Gemma used its native template with `--reasoning off -ngl 25`. Both used [underground prospecting](PROTOCOL.md#underground-prospecting), trial 0, with no scripted scans. Runtime settings and hardware can affect the results.
