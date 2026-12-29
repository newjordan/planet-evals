# Contributing

A useful first contribution is a new mission with a clear physical measurement, at least one feasible plan and a plausible failure mode. Use the existing observation interface for an example player. Add a test where the action appears sensible but the mission fails. Document any new game rule and distinguish it from a simulated measurement.

## Fast checks

From the repository root, with Python 3.10 or newer, run

```sh
python3 -m unittest discover -s tests
python3 -m worldeval demo --task all --element all --rotate
python3 -m tools.study --diagnose
python3 -m worldeval demo --assay-cycle --element all
python3 -m tools.assay_study
python3 -m worldeval demo --world cores --element all --rotate
python3 -m tools.core_study
python3 tools/package.py
python3 dist/worldeval.pyz demo --world survey --element all
```

The optional wheel build uses `uv build --wheel`. The runner itself uses the Python standard library.

For changes to the optional First Iron lab, use `cargo test --release --locked --manifest-path lab/Cargo.toml`. Submit simulator changes in [World Physics](https://github.com/newjordan/world-physics). Keep the fixtures fixed for published studies. A new world can be tested with `--world` without replacing any of them.

A new task or rule change can invalidate the offline feasibility analysis. Update `worldeval/diagnostics.py` and add a reachable and an unreachable state for each new constraint. Check every proposed alternative by running it through the game.

Keep the three assay assignments matched. Confirm that their first requests differ only in the assigned element readings. The original assignment must equal the standard mission after three scans. Retain separate protocol identifiers and check old traces after changes to the runner.

For underground missions, compare bed numbers and concentrations with the original World Physics core file. Preserve all thicknesses when calculating depth, including beds too thin to sample. Test both a direct return and a detour that loses the last unit of fuel.

Run model tests separately. Share the model identifier, weight revision, serving settings, run configuration and map digest. Keep API keys, private traces, local build files and model weights out of commits. If an action, prompt or grade changes incompatibly, version the protocol and retain a way to interpret prior evidence.
