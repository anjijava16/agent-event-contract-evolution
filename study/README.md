# Study tooling

Run everything from the repository root, after `pip install -e agents`.

| Step | Command | Output |
|---|---|---|
| Pilot, 10 cases x 3 configurations | `python -m study.pilot` | `study/results/pilot_traces.csv` |
| Writer x reader version matrix | `python -m study.matrix` | `study/results/version_matrix.csv` |
| Mine contract history (RQ1) | `python -m study.mine --corpus study/corpus.json --work .work` | `study/results/manifest.csv` |
| Live paired replay (RQ2, RQ3) | `python -m study.live --help` | `study/results/live_verdicts.csv` |
| Summary and conditional proportion | `python -m study.analyze` | stdout |

## Before you collect data

1. Edit `corpus.json`: confirm eligibility, licence, paths and the pinned `ref` for each repository.
2. Set `"frozen": true` and commit. The miner refuses to write a study manifest from an unfrozen corpus
   unless you pass `--smoke-test`, and it marks smoke-test rows as such.
3. Label rows in `annotations.csv` from consumer code, tests or normative text. Never derive a label from a
   checker verdict.
4. Leave anything you cannot evidence as `indeterminate`.

Protobuf checks need the [buf CLI](https://buf.build/docs/cli/installation/) on `PATH` (or set `BUF`).
If it is missing, or a file does not build, the verdict is `INDETERMINATE` with the reason.
