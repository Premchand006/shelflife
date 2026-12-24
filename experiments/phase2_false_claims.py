"""Phase 2 gate: how often are "improvements" on published data false?

Each day the 10 best 10-qubit lines are compared with the best line of the week
before. A claim is a pick that beats that baseline today. It is false if it does
not beat it on average over days 5 to 10. Rechecks are the following k days.
Stop rule (PRD): under 20% false at zero rechecks means the idea must change.
"""
import json
from pathlib import Path

import numpy as np

from shelflife.chip import TUNING_CHIPS, ChipHistory
from shelflife.score import line_log_success, line_paths, path_edge_ids


def disjoint_top(score, paths, k, max_shared):
    chosen = []
    for i in np.argsort(-score)[:20000]:
        if not np.isfinite(score[i]):
            break
        if all(len(set(paths[i]) & set(paths[j])) <= max_shared for j in chosen):
            chosen.append(i)
            if len(chosen) == k:
                break
    return np.array(chosen, dtype=int)


def run(chip, layers, gate_errors, max_shared):
    h = ChipHistory(chip)
    paths = line_paths(h.edges, h.n_qubits, 10)
    ids = path_edge_ids(h.edges, paths)
    s = np.stack([line_log_success(h.snapshot(d), paths, ids, layers, gate_errors)
                  for d in range(h.n_days)]).astype(np.float32)
    rows = []
    for d in range(7, h.n_days - 10):
        base = int(np.argmax(s[d - 7]))
        picks = (np.argsort(-s[d])[:10] if max_shared is None
                 else disjoint_top(s[d], paths, 10, max_shared))
        for c in picks:
            if c == base or not s[d, c] > s[d, base]:
                continue
            diff = np.exp(s[d + 5:d + 11, c]) - np.exp(s[d + 5:d + 11, base])
            passed = [bool(s[d + j, c] > s[d + j, base]) for j in (1, 2, 3)]
            rows.append((d, diff.mean() > 0, *passed))
    return np.array(rows, dtype=int), len(paths)


def summarise(rows):
    real = rows[:, 1].astype(bool)
    out = []
    for k in range(4):
        keep = rows[:, 2:2 + k].all(1) if k else np.ones(len(rows), bool)
        out.append(dict(rechecks=k, approved=int(keep.sum()),
                        false_rate=round(float(1 - real[keep].mean()), 3),
                        real_kept=round(float((keep & real).sum() / real.sum()), 3)))
    # Claims from one day are dependent, so resample 14-day blocks.
    rng, blocks = np.random.default_rng(0), rows[:, 0] // 14
    groups = [real[blocks == b] for b in np.unique(blocks)]
    boot = [1 - np.concatenate([groups[i] for i in rng.integers(len(groups), size=len(groups))]).mean()
            for _ in range(1000)]
    return out, [round(float(x), 3) for x in np.quantile(boot, [0.025, 0.975])]


if __name__ == "__main__":
    settings = {
        "original (no gate errors)": dict(layers=4, gate_errors=False, max_shared=None),
        "with gate errors": dict(layers=4, gate_errors=True, max_shared=None),
        "with gate errors, deeper circuit": dict(layers=12, gate_errors=True, max_shared=None),
        "with gate errors, picks share <=5 qubits": dict(layers=4, gate_errors=True, max_shared=5),
    }
    report = {}
    for name, kw in settings.items():
        parts = [run(c, **kw) for c in TUNING_CHIPS]
        rows = np.vstack([np.column_stack([p[0][:, 0] + 10000 * i, p[0][:, 1:]])
                          for i, p in enumerate(parts)])
        table, ci = summarise(rows)
        report[name] = dict(table=table, false_rate_ci95=ci,
                            per_chip={c: round(float(1 - p[0][:, 1].mean()), 3)
                                      for c, p in zip(TUNING_CHIPS, parts)})
        print(name, "| false", table[0]["false_rate"], "CI", ci, report[name]["per_chip"])
        for t in table:
            print("   ", t)
    Path("results/phase2.json").write_text(json.dumps(report, indent=2))
