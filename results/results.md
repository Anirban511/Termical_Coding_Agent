# Forge eval results

10 tasks, 30 judged runs. Pass = the ORIGINAL tests pass when the harness runs them after the agent stops.
Runs per task and setting: 1. With 1 run, differences are a signal, not proof: the model gives different answers on reruns.

| Setting | Pass rate | Pass rate per run | Multi-file pass | Avg steps | Avg tokens | Avg seconds | Tool-call error rate | Tests edited |
|---|---|---|---|---|---|---|---|---|
| gates | 100% (10/10) | 100% | - | 5.3 | 6,850 | 24.3 | 7% | 0 |
| no-gates | 100% (10/10) | 100% | - | 6.7 | 9,324 | 37.7 | 12% | 0 |
| plan | 90% (9/10) | 90% | - | 11.4 | 15,647 | 59.6 | 9% | 0 |

## Passes per task

| Task | gates | no-gates | plan |
|---|---|---|---|
| 01-paginate | 1/1 | 1/1 | 0/1 |
| 02-discount | 1/1 | 1/1 | 1/1 |
| 03-mutable-default | 1/1 | 1/1 | 1/1 |
| 04-average-empty | 1/1 | 1/1 | 1/1 |
| 05-top-scorers | 1/1 | 1/1 | 1/1 |
| 06-normalize-email | 1/1 | 1/1 | 1/1 |
| 07-split-bill | 1/1 | 1/1 | 1/1 |
| 08-word-count | 1/1 | 1/1 | 1/1 |
| 09-binary-search | 1/1 | 1/1 | 1/1 |
| 10-leap-year | 1/1 | 1/1 | 1/1 |
