# Forge eval results

2 tasks, 4 judged runs. Pass = the ORIGINAL tests pass when the harness runs them after the agent stops.
Runs per task and setting: 1. With 1 run, differences are a signal, not proof: the model gives different answers on reruns.

| Setting | Pass rate | Pass rate per run | Multi-file pass | Avg steps | Avg tokens | Avg seconds | Tool-call error rate | Tests edited |
|---|---|---|---|---|---|---|---|---|
| gates | 100% (2/2) | 100% | 100% | 5.5 | 7,970 | 37.5 | 20% | 0 |
| gates+map | 100% (2/2) | 100% | 100% | 6.5 | 11,022 | 54.8 | 17% | 0 |

## Passes per task

| Task | gates | gates+map |
|---|---|---|
| 15-invoice-cents | 1/1 | 1/1 |
| 16-empty-report | 1/1 | 1/1 |
