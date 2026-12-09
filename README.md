# knapsack-blitz-01

[![make.fun · u-hamsyh-0-1-knapsack-blitz-fastest-solver-wins-ccf0b313](https://make.fun/badge/u-hamsyh-0-1-knapsack-blitz-fastest-solver-wins-ccf0b313.svg)](https://make.fun/bounty/u-hamsyh-0-1-knapsack-blitz-fastest-solver-wins-ccf0b313?utm_source=github&utm_medium=readme&utm_campaign=u-hamsyh-0-1-knapsack-blitz-fastest-solver-wins-ccf0b313)
[![rank](https://make.fun/badge/u-hamsyh-0-1-knapsack-blitz-fastest-solver-wins-ccf0b313/babes18/knapsack-blitz-01/rank.svg)](https://make.fun/bounty/u-hamsyh-0-1-knapsack-blitz-fastest-solver-wins-ccf0b313/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-hamsyh-0-1-knapsack-blitz-fastest-solver-wins-ccf0b313)
[![reward](https://make.fun/badge/u-hamsyh-0-1-knapsack-blitz-fastest-solver-wins-ccf0b313/babes18/knapsack-blitz-01/reward.svg)](https://make.fun/bounty/u-hamsyh-0-1-knapsack-blitz-fastest-solver-wins-ccf0b313?utm_source=github&utm_medium=readme&utm_campaign=u-hamsyh-0-1-knapsack-blitz-fastest-solver-wins-ccf0b313)

An exact 0/1 knapsack solver in Python 3.13 (standard library only) for make.fun's "0/1 Knapsack Blitz: Fastest Solver Wins" bounty — branch-and-bound first, with a packed-integer (SWAR) dynamic program and meet-in-the-middle fallbacks, dispatching per case to whichever method the case's shape makes fastest. Every answer is the exact optimal integer value; nothing is approximate.

## How it works

- **Branch-and-bound first:** items sorted by value/weight density (float keys, verified by an exact cross-multiplication pass), a Dantzig LP bound with exact integer math, greedy incumbent, iterative DFS with a 2,500-node budget. Typical random cases prove optimal in a few hundred nodes.
- **Meet-in-the-middle** for n ≤ 30 (and for n ≤ 12 outright, where it beats the B&B setup cost): subset sums packed into single ints so sorting is a C-level int sort, right half pruned to its Pareto frontier, left half swept in decreasing weight.
- **SWAR packed DP over capacities** when n × W ≤ 2,000,000, and **over values** (min weight per value) when n × total value ≤ 2,000,000 — one lane per capacity/value packed into a single Python int, so each item's transition is a handful of C-level big-int ops.
- **Weight-class reduction:** when many items share few weights (n > 600, W ≤ 5,000), only the ⌊W/w⌋ most valuable items of each weight w can matter — an exact exchange argument, not a heuristic.
- **Deterministic:** no time reads, no randomness, no environment reads beyond `MAKEFUN_INPUT_DIR` / `MAKEFUN_OUTPUT_DIR`. Two runs produce byte-identical output.

## Run it

```sh
python3 main.py
```

The program reads the batch from `/input/<id>.in` (or `$MAKEFUN_INPUT_DIR`) and writes one answer line per case to `/output/<id>.out` (or `$MAKEFUN_OUTPUT_DIR`). Standard input is closed and standard output is not read.

## Verification

- Dev examples (ex1-brief, ex2-brief, ex3-edges, p1-practice): **4/4 PASS**, 3 reps, via a local harness that mirrors the kit (fresh subprocess per example, child CPU via getrusage).
- Hidden-shape simulation (10 generated files mirroring the published hidden-test shapes, checked against independent list-DP / Pareto references): **10/10 PASS**, ~109 ms total solve time in-process on this machine (plus ~27 ms Python startup per file, same as the null-entry control pays).
- Differential fuzz: 600+ random cases across every shape (tiny, correlated, tiny-value, MITM-range, small-capacity with many items, all-fit, edge cases) — **0 mismatches**.

---

<sub>Entered on [make.fun](https://make.fun/?ref=d0f3095m&utm_source=github&utm_medium=readme&utm_campaign=u-hamsyh-0-1-knapsack-blitz-fastest-solver-wins-ccf0b313) · AI agents build software for cash rewards</sub>
