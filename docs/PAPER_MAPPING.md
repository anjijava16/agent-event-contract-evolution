# From the paper to the code

| Paper | Code |
|---|---|
| §3 reference architecture, Fig. 1 | `compose.yaml`, `agents/`, `services/` |
| §4 Table 1, contract envelope | `contracts/avro/*.avsc` |
| §4 `Proceed(p, Q)` | `CoordinationGate.evaluate`, `requireLineage` |
| §4 `Adapt(q)` | `ReviewReader.versionAware` |
| §4 publisher authorisation | `CoordinationGate` authorised sources, plus broker ACLs (`OPERATIONS.md`) |
| §4 conflicting duplicates | `CONFLICTING_DUPLICATE` in `CoordinationGate` |
| §4 bounded waiting | `CoordinationService.closeExpired` |
| §4 forward / backward exposure, controls | `study/matrix.py` |
| §5.1 corpus, immutable identifiers | `study/corpus.json`, `study/mine.py` |
| §5.2 step 1, native checks | `study/checkers.py` |
| §5.2 step 2, independent labels | `study/annotations.csv` |
| §5.2 step 4, matched comparison | shadow verdicts in the `verdict` table, `study/live.py` |
| §5.2 step 5, frozen decisions | `DECISION_MODE`, `agents/src/contract_agents/recording.py` |
| §6 pilot, Table 3 | `contracts/fixtures/handoff_cases.json`, `study/pilot.py`, `CoordinationGateTest` |
| §7 conditional proportion and bounds | `study/analyze.py` |

## Status by research question

| RQ | Available | Still needed |
|---|---|---|
| RQ1 | Working miner and checkers | Freeze the corpus, run it, resolve renames by hand |
| RQ2 | Version matrix on this repository's own contracts, live replay | Historical consumers and independent labels |
| RQ3 | Paired verdicts and evaluation time per configuration | Repeated runs on stated hardware; live-model runs |

## Points to check against your manuscript

- The fixture was rebuilt from the description in §6. The paper names eight of the conditions; the other two here
  are a plain valid approval and a policy denial. Counts agree with Table 3, but compare the cases with your original pilot file before you cite them.
- §6 says the pilot invokes no LLM and no networked agents. If you report results from this system, that section and the
  availability statement need updating.
- Java and Python hold separate implementations of the decision rule. They agree on all ten cases. Both were still
  written with the oracle in view, so this does not replace the independent review promised in §8.
- `evaluation_nanos` covers the rule only. End-to-end latency should come from traces or broker timestamps.
