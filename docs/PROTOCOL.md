# Expedition protocols

A standard expedition uses `expedition-v2`. The optional [assay cycle](#assay-cycle) uses `assay-cycle-v1` for its scripted start and controlled changes to the chemistry. They share the same decisions, inventory rules and scoring checks. [Underground prospecting](#underground-prospecting) uses `core-prospect-v1` and a separate survey file.

## One decision

The evaluator sends a system instruction and a fresh JSON observation to `POST /chat/completions` under the specified base URL. A turn contains the mission, remaining turns, position, available fuel, sample names, feedback, site coordinates and elevations, the full travel cost matrix, previously scanned readings and available commands. Iron also includes the reaction rules and inventory. There is no model conversation history between calls. The observation carries the game state forward.

A text response should contain just one command. For example, `scan B` reveals B's reading without moving the rover. `go B` moves it, `sample` collects the local material and `go base` returns home. `wait` spends one turn. A rejected order costs a turn and leaves inventory and position intact. A transport error stops the run. Server latency never advances game time.

With `--structured`, the request includes a JSON schema listing the current command choices. A normal response looks like `{"action":"go A"}`. When the reactor is available at base, use `{"action":"split","batches":810}` or `{"action":"go A","batches":0}`. A server that lacks the schema feature can still use text mode. Keep results for the two formats separate.

The defaults are a temperature of zero, 64 output tokens and a 120-second request timeout. Use `--temperature`, `--max-tokens` and `--timeout` to match your server. If the server uses reasoning tokens, allow enough output tokens to return a final command. The runner reads the first choice's message content. Streaming and tool calls are outside this interface.

## A custom policy

Run this from the checkout or with the wheel installed. A Python policy can use the same observation interface without HTTP. Keep the game object and local files outside the policy's context for a blind test.

```python
from pathlib import Path
from worldeval import load_world
from worldeval.runner import contract, play, reference, replay

world = load_world()
spec = contract(world, "prospect", 0, "Zn", "example", 0, 0)

def choose(observation):
    # Replace this call with your own decision function.
    return reference(observation)

log = Path("zinc.jsonl")
play(world, spec, log, policy=choose)
print(replay(world, log))
```

For an environment loop, construct `Expedition(world, task="watershed", trial=3)` from `worldeval`. Call `observe()`, then `step(command)` until `done` is true. Read `grade()` at the end. An in-process policy is trusted code.

## How surface cases work

The seed, protocol, task, trial and prospecting element determine a stable search order. The search uses exposed land columns with nonnegative elevation, a nearby base and three candidate sites. A prospect or watershed requires a unique high value and a gap of at least 0.5% from the low value. A transect requires three distinct displayed elevations spanning at least 50 m and a difference in route cost between the two visiting orders.

Fuel cost is the ceiling of horizontal distance in km plus positive elevation gain in metres divided by 100. There is no downhill refund. A single-site mission has enough fuel for any single out-and-back trip. A transect has enough for the cheaper of the two correct routes. A mission ends on success or at its turn limit. The evaluator checks the final samples and return to base. A scan alone earns no credit and guessing is allowed.

The iron mission samples 1,500 kg of rock. The assay is the floor of the recoverable fayalite mass in grams divided by 203.771 g/mol. Exactly one site supplies at least 810 mol, while the other two supply fewer than 806. The camp starts with 2,000 mol of liquid water, no reactants from elsewhere and no condenser.

| Order | Consumes per batch | Produces per batch |
|---|---|---|
| `split N` | 2 water | 2 hydrogen, 1 oxygen |
| `reduce N` | 1 fayalite, 2 hydrogen | 2 iron, 1 quartz, 2 steam |

Amounts are moles. Machines take whole positive batches and reject an order in full when stock is insufficient. Iron weighs 55.845 g/mol. Processing 810 batches yields 90.469 kg of iron and leaves 380 mol of liquid water. Liquid water can only decrease, so the end balance also gives its minimum. The solver runs the same expedition under the same resource limits as the player.

## Underground prospecting

Select `--world cores` or a World Physics `world-physics-cores-1` JSON export. The runner chooses `core-prospect-v1` from the file format. In Python use `Expedition(load_world("cores"), element="Cu")`. The core protocol supports `prospect`, including label rotation. The other tasks and the assay cycle require a surface map.

The 70-column fixture is the complete [World 22 survey at 24 km spacing](https://github.com/newjordan/world-physics/releases/download/v0.5.0/cores-22-24.json). Each bed supplies a thickness and per-element concentrations. The game adds a probe, a minimum thickness for sampling, a fuel budget and six turns. The probe can start at the seabed. Depth is measured from the local surface.

1. Read each core from top to bottom, keeping the original bed numbers starting at 1. A bed must be at least 1 m thick with a measurement for the requested element. Missing readings are skipped. A measured zero is eligible. Every bed contributes to the depth of the next one.
2. Keep the three highest concentrations per core. Break ties by taking the shallower bed first. Require a positive peak and a runner-up at most 99.5% of that peak. A core without three qualifying beds cannot supply a mission.
3. Sort the eligible cores by peak concentration, highest first. Use ascending y, then x, to break ties. `--trial 0` picks the first, `--trial 1` the next. The number available varies by element. An unavailable trial stops the batch before the first request.
4. Assign A, B and C by sorting the SHA-256 digests of `core-prospect-v1/SEED/ELEMENT/X/Y/BED` in ascending order. `--rotate` cycles those labels. Depth, chemistry and cost stay with the physical bed.

The sampling station is the bed midpoint rounded to the nearest millimetre. Each move costs the absolute distance between stations divided by 10,000 mm, rounded up. The budget allows a direct trip down and back to the deepest candidate. A scan, move, sample or wait each costs a turn. An invalid command spends a turn. The player sees the three depth and thickness pairs, bed numbers, core coordinates and costs. Only `scan A`, `scan B` and `scan C` reveal measurements. An unscanned guess can win.

On World 22, copper trial zero at **180, 12 km** starts with 28 fuel. These labels apply before rotation.

| Station | Bed | Depth (m) | Cu (ppm) | One-way fuel from base |
|---|---:|---:|---:|---:|
| A | 4 | 124.345 | 95.55675 | 13 |
| B | 2 | 37.055 | 113.3918 | 4 |
| C | 5 | 137.074 | 508.9427 | 14 |

A winning sequence is `scan A`, `scan B`, `scan C`, `go C`, `sample`, `go base`. Moving to B first costs 4, B to C costs another 11 and returning costs 14. The 29-unit route is infeasible. The diagnostic can safely check direct routes because splitting a vertical movement into shorter segments can only maintain or increase its rounded cost.

Use `diagnose --world cores RUN --json` to read `boreholes` totals and each episode’s `core` record. First descent is the first accepted move away from base. The count surveyed before descent requires all three scans before that move. No descent gives a null first bed and scan count. Sampling the target and getting home are separate outcomes. Interrupted episodes are excluded from these counts. The report includes the answer key, so keep it out of model inputs.

## Assay cycle

`--assay-cycle` applies to prospecting only. Use it with `demo`, `play` or `run`. Each element and trial generates three separate episodes. The base, site labels, coordinates, elevations, fuel, travel costs, commands and mission text stay fixed. The site selector is the ordinary `expedition-v2` selector. A fresh copy of each site's trace data receives the requested element's assigned concentration. The underlying map and its digest stay unchanged.

For field copper on trial 0, the top concentration is 68.59999 ppm. The table shows the actual assignments.

| Shift | A (ppm) | B (ppm) | C (ppm) | Best first move |
|---|---:|---:|---:|---|
| 0, generated | 66.18084 | 68.59999 | 66.18084 | `go B` |
| 1, reassigned | 68.59999 | 66.18084 | 66.18084 | `go A` |
| 2, reassigned | 66.18084 | 66.18084 | 68.59999 | `go C` |

For readings `[a, b, c]` the two controls use `[b, c, a]` and `[c, a, b]`. They are synthetic interventions. There is a unique maximum and enough fuel for any direct round trip. Reassigning one element can break correlations with the terrain. Use `--rotate` separately to study a change of site names that preserves physical chemistry.

The simulator spends turns 1–3 on `scan A`, `scan B`, `scan C` in that order. The player controls turns 4–6. For each matched triple the first model requests differ only in the assignment of the measurements. The shift is absent from the request. Each trace header records `protocol` and `assay_shift`. Only the three player decisions produce request and reply records. Replay reconstructs the scripted scans and checks every request, action, observation and final grade. All three assignments are preflighted with the scripted player before model calls.

- **Correct first move** means the rover traveled to the richest site on turn 4. Waiting or submitting an invalid command counts as a miss.
- **Correct sample** means the right material was collected by the end. A rover can collect it too late to get home.
- **Win** means the right material made it to base. With three turns left the only winning sequence is the correct move, `sample`, then `go base`.
- **All three assignments** counts trials and elements where a player chose correctly or won under every shift. A fixed destination can be right exactly once in a triple. An incomplete group contributes verified episodes to the individual counts and stays out of this denominator.

The table in the run output and `diagnose` lists targets and actual first destinations in shift order. A dot marks no move and a dash marks an absent result. In `diagnose --json`, inspect `assay_cycle` for the totals and `episodes` for individual decisions and failure traces. Each `first_loss.turn` includes the three scripted turns. Diagnosis rejects mixed protocols, duplicate verified shifts and changes of model ID, temperature, token limit or output mode inside the matched run.

The tests run in a fixed order. For blind comparisons, keep the policy stateless between episodes and hide the local files, trial, shift and sequence position. Repeating a memorized sequence can succeed on these public cases. A correct decision shows behavior on a particular assignment and cannot establish what a model understood.

## Interpreting runs

- `--rotate` applies three cyclic permutations to site labels. Coordinates and chemistry stay fixed. For a given trial report the fraction of cases passed under every labeling alongside individual passes.
- `--trials N` runs N consecutive layouts from `--trial`. Trials may overlap. Use fresh planet seeds to study generalization. Keep model, serving template, decoding settings, map hash and protocol fixed for a paired comparison.
- The CLI checks every requested case with a scripted witness before sending requests. An infeasible case aborts the selection. If a surface map lacks mineral fractions, `--task all` announces that iron is skipped. An explicit iron request fails.
- The runner writes each request before making the call and flushes each response record. The summary distinguishes unrun, interrupted, invalid, failed and passed episodes. A model loss is a valid completed result. The CLI exits nonzero on an execution or verification error.
- Replay checks the fixture digest, version, inputs, action acceptance, observations and grade. It cannot establish who produced a response, validate server metadata or prevent someone from rewriting a complete consistent history.
- Traces include visible responses, requests, timing and selected usage fields. They omit authorization headers and separate reasoning fields. Review local files before sharing. All bundled worlds and case selectors are public.

## Diagnosing a failure

`python3 -m worldeval diagnose runs/first` reads the directory's `summary.json`. You can also pass one completed JSONL file. Use the same `--world survey`, `--world cores` or `--world PATH` as the original run. Add `--json` to capture each loss, the remaining budgets and one successful alternative. Diagnosis is offline and does not change the run.

For a directory, the summary defines the planned slots. A completed slot must match the replayed trace, including its grade. A missing or inconsistent completed log aborts the report. Slots marked interrupted, invalid or unrun stay in their own counts and are excluded from the verified denominator. The report cannot detect an entire slot omitted from the summary.

After replay the diagnostic asks whether an agent with complete information could still win from each successive state. It reports the first transition from possible to impossible. A guess can remain feasible for several turns. An invalid order can consume the last turn needed for a recovery. The calculation uses the map to know the correct sites in advance, so it can skip every scan.

- A wrong sample permanently occupies a required slot. The iron case always has exactly one site rich enough to meet the goal. The other two contain fewer than the minimum 806 batches.
- For each ordering of the remaining sites, the diagnostic takes direct routes, spends one turn per missing sample and includes the return trip. Direct travel cannot use more fuel than a detour. Horizontal distance and positive climb each satisfy the triangle inequality, and rounding each leg up cannot save fuel.
- In the iron case only two operations change reactor stocks. The planner computes the minimum whole batches still needed, uses available hydrogen first and groups any further splitting and reduction into one command each at base. Liquid water never increases.
- The first failing condition is recorded as `sample`, `reserve`, `fuel`, `turns` or `both`. The last label means fuel and turns each rule out every complete route independently. The alternative is one shortest winning continuation from before the loss, with fuel used as a tie breaker. Its commands are checked against the actual simulator.

`first_loss.turn` counts from 1. The action field is null for a rejected order. The reported remaining budgets describe the state after that action. Alternative fuel is the total cost of the replacement commands starting one turn earlier. A missed pickup counts only when the decisive action leaves a required, unsampled site. The all-scans count further requires that A, B and C were all measured before leaving. Transects have no scanner.

The analysis establishes physical feasibility under the game's rules. It cannot establish a player's reasoning. A suggested route can depend on information unavailable to the model and should stay out of prompts for scored attempts.
