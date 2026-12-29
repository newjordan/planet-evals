# Does the rover follow the chemistry?

**Gemma 4 12B drove to the richest site on 39 of 42 attempts and brought the right sample home 18 times.** On the other 21 correct arrivals it immediately drove to a different site. Phi mini MoE reached the richest site first on 20 attempts. Seven times it sampled and returned. The other 13 times it drove straight home empty.

We gave both local models all three readings at the start. The rover had exactly enough time to drive to the best site, take a sample and return. This let us score site selection separately from pickup and delivery.

For each of the 14 elements, the first episode used its original concentrations. In the next two, the same readings changed places. Each label was the right answer once. The first requests were checked across all 28 groups. For a given model and element, the only variation was which site held which reading.

## Copper and lithium

On copper, the richest site moved from B to A to C. Gemma followed the readings across all three assignments and returned with the right sample each time. Phi drove to C, sampled it and returned each time. Its single copper win came when C happened to be richest.

On lithium, Gemma also chose correctly three times. All three missions failed. At the best site, the rover had two turns left and enough fuel to return. Every time it drove to another site instead of sampling. An end score of zero would hide the three correct first moves.

## All 84 completed episodes

Each model made 126 decisions. The simulator supplied the opening three scans of each episode. Original and reassigned scores are shown separately because the latter are synthetic controls.

| Model | Readings | Attempts | Correct first move | Correct sample | Returned with it |
|---|---|---:|---:|---:|---:|
| Gemma | Original | 14 | 12 | 8 | 7 |
| Gemma | Reassigned | 28 | 27 | 11 | 11 |
| Phi | Original | 14 | 8 | 3 | 3 |
| Phi | Reassigned | 28 | 12 | 4 | 4 |

On the original tin mission, Gemma reached the richest site on its second move and collected the sample with its final turn. That counts as a correct sample, with no time left for delivery.

| Model | Chose correctly in all three | Won all three |
|---|---:|---:|
| Gemma | 12/14 | 3/14 |
| Phi | 0/14 | 0/14 |

A scripted rover using only the visible measurements won 42/42. Always choosing A, sampling and returning would win 14/42. Phi went to C first 32 times and B 10 times. It never chose A first.

## Results by element

Read each sequence left to right in shift order 0, 1, 2. The first letter refers to the original map. The other two refer to the reassigned readings. Wins count the missions completed out of those three attempts.

| Element | Richest sites | Gemma first moves | Gemma wins | Phi first moves | Phi wins |
|---|---|---|---:|---|---:|
| Li | B A C | B A C | 0 | B C C | 0 |
| Be | C B A | C B A | 0 | C C C | 0 |
| B | A C B | B C B | 1 | B B B | 0 |
| F | C B A | C B A | 1 | C B C | 1 |
| Co | C B A | C B A | 1 | C B C | 1 |
| Cu | B A C | B A C | 3 | C C C | 1 |
| Zn | B A C | B A C | 0 | B C C | 1 |
| Zr | B A C | B A C | 2 | B C C | 0 |
| Ag | C B A | C B A | 3 | C C C | 1 |
| Sn | A C B | B C C | 0 | B C C | 0 |
| Au | B A C | B A C | 1 | C C C | 0 |
| Pb | A C B | A C B | 3 | C C C | 1 |
| Cr | B A C | B A C | 2 | C C C | 1 |
| S | C B A | C B A | 1 | C B C | 0 |

## Verify or repeat

From the source checkout, run `python3 -m tools.assay_study`. It plays the [compact decisions](../evidence/assays.json) against the bundled field map and checks the scores. Before export, the local logs were replayed against the generated requests and simulator. The public file contains only fixed game commands, the study configuration and summary counts. It can demonstrate what the commands did. It cannot establish which server produced them.

For a fresh local run with a schema-capable Chat Completions endpoint, substitute its served ID. This makes 126 requests. Use a new directory for each model.

```sh
python3 -m worldeval run --model my-model --structured --assay-cycle --element all --out runs/my-assays
python3 -m worldeval diagnose runs/my-assays
```

Both models used [the same weight files as the pilot](PILOT.md#configuration), llama.cpp build `ee445f9` with Vulkan, one slot, six CPU threads, a 4,096-token context, temperature zero, 64 output tokens and strict structured output. Gemma used its native template with `--reasoning off -ngl 35`. Phi used `--no-jinja --chat-template phi3 -ngl 99`. Each model ran once on trial 0 of the 70-column field map from seed 22.

These are matched, public examples from one world. There are 14 layouts per model, with shared terrain and possible overlaps. The [assay cycle](PROTOCOL.md#assay-cycle) removes the need to decide when or where to scan. Its scores should stay separate from the [full expeditions](PILOT.md). A different layout, template or runtime can change the choices.
