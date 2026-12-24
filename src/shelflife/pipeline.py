"""The agent: plan, explore, check, doubt, judge, certify.

Each step is a function from a JSON-serialisable state to a partial update, so
LangGraph can checkpoint after every step and a stopped run resumes where it was.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, replace
from pathlib import Path
from typing import Any, TypedDict

import numpy as np
from qiskit import qasm2, transpile

from . import explorer, skeptic
from .budget import Charge, ShotBudget
from .certificate import Certificate
from .chip import ChipHistory, Replay
from .circuits import (CompileError, Version, benchmark, check_same_job, compile_version, target_for,
                       used_qubits)
from .judge import EProcess, judge
from .llm import Claude
from .twins import GateCounts, panel, simulate_panel
from .world import FaultModel, HiddenChip, Lab, Runnable


@dataclass(frozen=True)
class Settings:
    chip: str = "ibm_kingston"
    task: str = "bv-6"
    day: int = 60
    seed: int = 0
    source: str = "evolution"  # random | evolution | llm
    skeptic: str = "greedy"  # none | random | greedy | llm
    budget: int = 300_000  # shots, both circuits together
    versions: int = 200
    rounds: int = 6
    shortlist: int = 10
    finalists: int = 6
    skeptic_tests: int = 24
    test_shots: int = 1024
    batch_shots: int = 16
    window: int = 4  # days of judging
    min_window: int = 2
    alpha: float = 0.10
    min_gain: float = 0.01  # one percentage point
    promise_share: float = 0.25  # promise this share of the proven bound, leaving room to drift
    entry_bar: float = 0.01  # believed gain needed to reach the Judge
    count_tries: str = "all"  # all | judged; both valid on fresh data, "all" is stricter
    unseal: bool = False

    @property
    def judge_day(self) -> int:
        return self.day + 2


PLAN_SCHEMA = {
    "type": "object", "additionalProperties": False,
    "required": ["finalists", "skeptic_tests", "goal"],
    "properties": {"finalists": {"type": "integer"}, "skeptic_tests": {"type": "integer"},
                   "goal": {"type": "string"}}}
PLAN_SYSTEM = ("You plan a small quantum-circuit search. Reply only with the requested JSON. "
               "Separate code enforces the limits and makes every decision.")


class State(TypedDict, total=False):
    plan: dict
    round: int
    versions: list[dict]  # every version tried, in order, with its three scores
    ideas: dict  # how many ideas each source offered and how many were valid
    shortlist: list[dict]
    sceptic_log: list[str]
    skeptic_round: int
    finalists: list[int]  # indices into shortlist
    verdicts: list[dict]
    issue_day: int
    charges: list[tuple[str, int]]


class Agent:
    """Holds the heavy objects. Everything here can be rebuilt from Settings and State."""

    def __init__(self, s: Settings, history: ChipHistory | None = None,
                 chip: HiddenChip | None = None, llm: Claude | None = None,
                 faults: FaultModel = FaultModel()):
        self.s = s
        self.history = history or ChipHistory(s.chip, unseal=s.unseal)
        self._chip = chip or HiddenChip(self.history, faults, s.seed)
        self.llm = llm
        if "llm" in (s.source, s.skeptic) and llm is None:
            raise ValueError("this configuration needs an LLM client")
        self.view = Replay(self.history, s.day)
        self.snap = self.view.published()
        self.target = target_for(self.snap)
        self.specs = panel(self.view)
        self.qc, self.correct = benchmark(s.task)
        self.n = self.qc.num_qubits
        self._compiled: dict[Version, Any] = {}
        self.baseline = self._find_baseline()

    # ---------------------------------------------------------------- helpers

    def compiled(self, v: Version):
        if v not in self._compiled:
            self._compiled[v] = compile_version(self.s.task, v, self.target)
        return self._compiled[v]

    def runnable(self, v: Version) -> Runnable:
        return Runnable(repr((self.s.task, self.s.day, v)), self.compiled(v), self.correct)

    def _compiles(self, v: Version) -> bool:
        try:
            return self.compiled(v) is not None
        except CompileError:
            return False

    def _find_baseline(self) -> Version:
        """Qiskit's best: optimisation level 3 with error rates, best of four seeds."""
        tries = [v for v in (Version(None, 3, k) for k in range(4)) if self._compiles(v)]
        if not tries:
            raise CompileError("Qiskit could not compile any baseline")
        return max(tries, key=lambda v: GateCounts.of(self.compiled(v)).estimate(self.specs["published"]))

    def _budget(self, state: State) -> ShotBudget:
        return ShotBudget(self.s.budget, [Charge(p, n) for p, n in state.get("charges", [])])

    def _charges(self, b: ShotBudget):
        return [(c.purpose, c.shots) for c in b.charges]

    def _score(self, v: Version, base: dict[str, float]) -> dict:
        """Compile, prove, and score under all three twins. Never raises on a bad idea."""
        row = {"version": v.to_dict(), "ok": False, "scores": None, "gain": None}
        try:
            c = self.compiled(v)
        except Exception as exc:
            return {**row, "why": f"does not compile: {type(exc).__name__}"}
        ok, verdict = check_same_job(self.s.task, c)
        if not ok:
            return {**row, "why": f"not proven equal: {verdict}"}
        g = GateCounts.of(c)
        scores = {k: g.estimate(spec) for k, spec in self.specs.items()}
        gain = float(np.mean([scores[k] - base[k] for k in scores]))
        return {**row, "ok": True, "scores": scores, "gain": gain, "why": verdict}

    # ------------------------------------------------------------------ steps

    def plan(self, state: State) -> State:
        s = self.s
        plan = {"finalists": s.finalists, "skeptic_tests": s.skeptic_tests, "goal": "default split"}
        if s.source == "llm":
            r = self.llm.ask("planner", PLAN_SYSTEM, (
                f"Circuit: {s.task}, {self.n} qubits. Budget: {s.budget} shots. The search tries "
                f"{s.versions} versions. A shortlist of {s.shortlist} goes to a sceptic, whose tests cost "
                f"{2 * s.test_shots} shots each. Survivors go to a Judge, who needs roughly 8,000 to "
                "30,000 shots per claim to confirm a gain of 5 to 3 points. Choose how many finalists "
                "(3 to 8) and how many sceptic tests (8 to 40)."), PLAN_SCHEMA, tag=str(s.seed))
            plan = {"finalists": int(np.clip(r["finalists"], 3, 8)),
                    "skeptic_tests": int(np.clip(r["skeptic_tests"], 8, 40)), "goal": str(r["goal"])}
        return {"plan": plan, "round": 0, "versions": [], "ideas": {}, "charges": [],
                "sceptic_log": [], "skeptic_round": 0}

    def explore(self, state: State) -> State:
        s, r = self.s, state["round"]
        rng = np.random.default_rng([s.seed, s.day, r, 7])
        rows = list(state["versions"])
        base = {k: GateCounts.of(self.compiled(self.baseline)).estimate(x) for k, x in self.specs.items()}
        quota = s.versions // s.rounds + (r < s.versions % s.rounds)
        ranked = sorted((x for x in rows if x["ok"]), key=lambda x: -x["gain"])
        as_version = lambda x: Version(**{**x["version"], "layout": tuple(x["version"]["layout"])})
        batch, ideas = [], dict(state["ideas"])
        if s.source == "llm":
            region = self._region(rng)
            best = [(as_version(x), float(np.mean(list(x["scores"].values())))) for x in ranked[:5]]
            logical = qasm2.dumps(transpile(self.qc.remove_final_measurements(inplace=False),
                                            basis_gates=["cx", "h", "x", "p"], optimization_level=0))
            count = min(20, quota)
            reply = self.llm.ask("explorer", explorer.SYSTEM, explorer.prompt(
                s.task, logical, self.n, self.snap, best, count, region), explorer.IDEA_SCHEMA,
                tag=f"{s.seed}/{r}")
            good, bad = explorer.parse_ideas(reply, self.n, self.snap, 100 * r)
            batch += good[:count]
            ideas["offered"] = ideas.get("offered", 0) + len(good) + len(bad)
            ideas["valid"] = ideas.get("valid", 0) + len(good)
            ideas["refused"] = ideas.get("refused", []) + bad
        if s.source != "random" and r == 0:
            batch += [v for v in self._warm_starts() if v not in batch][: max(0, quota - len(batch))]
        seen = {repr(as_version(x)) for x in rows} | {repr(v) for v in batch}
        guard = 0
        while len(batch) < quota and guard < 50 * quota:
            guard += 1
            pool = [as_version(x) for x in ranked[:12]] or batch
            if s.source == "random" or not pool:
                v = explorer.random_version(self.n, self.snap, rng)
            else:
                v = explorer.mutate(pool[int(rng.integers(len(pool)))], self.n, self.snap, rng)
            if repr(v) not in seen:
                seen.add(repr(v))
                batch.append(v)
        rows += [self._score(v, base) for v in batch]
        return {"versions": rows, "round": r + 1, "ideas": ideas}

    def _warm_starts(self) -> list[Version]:
        """Qiskit's own layouts under the published and the two-week median calibration."""
        steady = replace(self.snap, **{k: np.where(self.snap.qubit_ok, getattr(self.specs[
            "two_week_median"], k), np.nan) for k in ("sx", "p01", "p10")}, cz=np.array([
                self.specs["two_week_median"].cz[(int(a), int(b))] if ok else np.nan
                for (a, b), ok in zip(self.snap.edges, self.snap.edge_ok)]))
        out: list[Version] = []
        for target in (target_for(steady), self.target):
            for seed in range(6):
                try:
                    c = compile_version(self.s.task, Version(None, 3, seed), target)
                except CompileError:
                    continue
                v = Version(tuple(c.layout.initial_index_layout(filter_ancillas=True)), 3, seed)
                if explorer.layout_problem(v.layout, self.n, self.snap) is None and \
                        v.layout not in [o.layout for o in out]:
                    out.append(v)
        return out

    def _region(self, rng) -> np.ndarray:
        """The 40 available qubits whose surroundings look best, varied each round."""
        q = np.full(len(self.snap.t1), 1.0)
        cost = self.specs["two_week_median"]
        near: dict[int, list[float]] = {}
        for (a, b), ok in zip(self.snap.edges.tolist(), self.snap.edge_ok):
            if ok:
                near.setdefault(a, []).append(cost.cz[(a, b)])
                near.setdefault(b, []).append(cost.cz[(a, b)])
        for k, v in near.items():
            q[k] = np.mean(v) + (cost.p01[k] + cost.p10[k]) / 2
        seeds = np.argsort(q * rng.lognormal(0, 0.3, len(q)))[:14]
        keep = set(seeds.tolist())
        nbr = explorer.neighbours(self.snap)
        for x in seeds.tolist():
            keep.update(nbr.get(x, []))
        return np.array(sorted(keep))

    def shortlist(self, state: State) -> State:
        """Simulate the best distinct versions exactly under every twin."""
        ranked = sorted((x for x in state["versions"] if x["ok"]), key=lambda x: -x["gain"])
        base = simulate_panel(self.compiled(self.baseline), self.correct, self.specs)
        chosen, sets = [], []
        for x in ranked:
            v = Version(**{**x["version"], "layout": tuple(x["version"]["layout"])})
            where = set(used_qubits(self.compiled(v)))
            if any(len(where & o) > self.n - 1 for o in sets):
                continue
            sets.append(where)
            scores = simulate_panel(self.compiled(v), self.correct, self.specs)
            chosen.append({"version": x["version"], "equivalence": x["why"], "scores": scores,
                           "baseline_scores": base,
                           "gain": float(np.mean([scores[k] - base[k] for k in scores]))})
            if len(chosen) == self.s.shortlist:
                break
        return {"shortlist": chosen}

    def _version(self, x: dict) -> Version:
        return Version(**{**x["version"], "layout": tuple(x["version"]["layout"])})

    def _beliefs(self, state: State) -> skeptic.Beliefs:
        """Rebuild beliefs from the shortlist and the log of finished tests."""
        items = state["shortlist"]
        counts = [GateCounts.of(self.compiled(self._version(x))).cz for x in items]
        base = GateCounts.of(self.compiled(self.baseline)).cz
        edges = sorted(set(base).union(*counts))
        spec, sens = self.specs["two_week_median"], np.zeros((len(items), len(edges)))
        for i, x in enumerate(items):
            for j, e in enumerate(edges):
                per = lambda c, p: c.get(e, 0) * spec.cz[e] * p
                sens[i, j] = (per(counts[i], x["scores"]["pessimistic"])
                              - per(base, x["baseline_scores"]["pessimistic"]))
        p = np.array([x["scores"]["pessimistic"] for x in items])
        q = np.array([x["baseline_scores"]["pessimistic"] for x in items])
        b = skeptic.Beliefs(np.array([x["gain"] for x in items]), sens, edges,
                            p * (1 - p) + q * (1 - q))
        for line in state["sceptic_log"]:
            tid, value, var = line.split(" ")
            b.update(skeptic.Test(tid), float(value), float(var))
        return b

    def doubt(self, state: State) -> State:
        """Buy one round of tests, then update beliefs with plain arithmetic."""
        s, r = self.s, state["skeptic_round"]
        rounds, items = 4, state["shortlist"]
        budget = self._budget(state)
        log = list(state["sceptic_log"])
        lab = Lab(self._chip, budget, s.seed)
        rng = np.random.default_rng([s.seed, s.day, r, 11])
        want = state["plan"]["skeptic_tests"] // rounds
        if s.skeptic == "none" or len(items) < 2:
            return {"skeptic_round": rounds}
        b, keep = self._beliefs(state), min(state["plan"]["finalists"], len(items))
        # a probe only makes sense where the claims disagree with the baseline
        touched = [e for j, e in enumerate(b.edges) if np.abs(b.h[:, j]).max() > 1e-4]
        tests = ([skeptic.Test(f"ab:{i}") for i in range(len(items))]
                 + [skeptic.Test(f"edge:{a}-{c}") for a, c in touched])
        var = {t.id: (b.one_shot_var[int(t.id[3:])] / s.test_shots if t.id.startswith("ab:") else 0.03)
               for t in tests}
        picks: list[skeptic.Test] = []
        if s.skeptic == "llm":
            reply = self.llm.ask("skeptic", skeptic.SYSTEM, skeptic.prompt(
                b, tests, keep, want, [x.split(" ")[0] for x in log]), skeptic.TEST_SCHEMA,
                tag=f"{s.seed}/{r}")
            known = {t.id: t for t in tests}
            picks = [known[x["id"]] for x in reply.get("tests", []) if x.get("id") in known][:want]
        day = s.day + (r >= rounds // 2)
        for k in range(want):
            if not budget.can_afford(2 * s.test_shots):
                break
            if k < len(picks):
                t = picks[k]
            elif s.skeptic == "random":
                t = tests[int(rng.integers(len(tests)))]
            else:
                t = skeptic.greedy_choice(b, tests, var, keep, s.min_gain)
            name = f"skeptic/{r}/{k}"
            if t.id.startswith("ab:"):
                i = int(t.id[3:])
                d = lab.paired_batches(self.runnable(self._version(items[i])),
                                       self.runnable(self.baseline), day,
                                       s.test_shots // s.batch_shots, s.batch_shots, name)
                value, v = float(d.mean()), float(var[t.id])
            else:
                e = tuple(map(int, t.id[5:].split("-")))
                hit, n = lab.probe_edge(e, day, 2 * s.test_shots, name)
                spec = self.specs["two_week_median"]
                ro = (1 - spec.p10[e[0]]) * (1 - spec.p10[e[1]])
                x = np.clip((hit / n / ro - 0.25) / 0.75, 1e-3, 1 - 1e-4)
                err = 0.75 * (1 - x ** (1 / 40))
                value, v = float(np.log(err / spec.cz[e])), float(var[t.id])
            b.update(t, value, v)
            log.append(f"{t.id} {value:.6f} {v:.8f}")
        return {"sceptic_log": log, "skeptic_round": r + 1, "charges": self._charges(budget)}

    def decide(self, state: State) -> State:
        """Fresh, paired, interleaved data for each finalist; then the Judge's rules."""
        s, items = self.s, state["shortlist"]
        if not items:
            return {"finalists": [], "verdicts": [], "issue_day": s.judge_day}
        gains = self._beliefs(state).gains()[0]
        order = [int(i) for i in np.argsort(-gains) if gains[i] > s.entry_bar]
        final = order[: state["plan"]["finalists"]]
        budget = self._budget(state)
        tries = len(state["versions"]) if s.count_tries == "all" else max(len(final), 1)
        lab = Lab(self._chip, budget, s.seed)
        es, day = [EProcess() for _ in final], s.judge_day
        verdicts = []
        if final:
            batches = budget.remaining // (2 * s.batch_shots * len(final) * s.window)
            for w in range(s.window):
                if batches == 0:
                    break
                for e, i in zip(es, final):
                    e.update(lab.paired_batches(self.runnable(self._version(items[i])),
                                                self.runnable(self.baseline), day, batches,
                                                s.batch_shots, f"judge/{w}"))
                day += 1
                verdicts = judge(es, tries, s.alpha, s.min_gain)
                if w + 1 >= s.min_window and all(v.approved for v in verdicts):
                    break  # e-values allow stopping early
        return {"finalists": final, "verdicts": [asdict(v) for v in verdicts], "issue_day": day,
                "charges": self._charges(budget)}

    # ----------------------------------------------------------------- output

    def promise(self, verdict: dict) -> float:
        """Always below the proven bound, so the proof covers it with room to drift."""
        return self.s.promise_share * verdict["lower_bound"]

    def qasm(self, v: Version) -> str:
        return qasm2.dumps(self.compiled(v))

    def certificates(self, state: State, shelf_life) -> list[Certificate]:
        """One per approved claim. ``shelf_life`` maps a verdict to days, or None when no
        honest date exists; such claims are not certified."""
        out = []
        for i, v in zip(state["finalists"], state["verdicts"]):
            days = shelf_life(v) if v["approved"] else None
            if not days:
                continue
            x = state["shortlist"][i]
            cand, base = self.compiled(self._version(x)), self.compiled(self.baseline)
            out.append(Certificate(
                chip=self.s.chip, calibration_date=str(self.snap.date),
                baseline_qasm=qasm2.dumps(base), candidate_qasm=self.qasm(self._version(x)),
                baseline_layout=used_qubits(base), candidate_layout=used_qubits(cand),
                equivalence=x["equivalence"], proven_gain=round(v["lower_bound"], 6),
                gain_lower_bound=round(self.promise(v), 6),
                confidence=1 - self.s.alpha, versions_tried=len(state["versions"]),
                issued_day=state["issue_day"], expires_day=state["issue_day"] + days))
        return out

    # ---------------------------------------------------------------- running

    def next_step(self, state: State) -> str:
        if state["round"] < self.s.rounds:
            return "explore"
        if "shortlist" not in state:
            return "shortlist"
        return "doubt" if state["skeptic_round"] < 4 else "decide"

    def run(self, start: State | None = None) -> State:
        """Run without checkpoints (experiments), optionally from a saved search."""
        state: State = start or self.plan({})
        while (step := self.next_step(state)) != "decide":
            state = {**state, **getattr(self, step)(state)}
        return {**state, **self.decide(state)}

    def run_resumable(self, checkpoint: Path, thread: str) -> State:
        """Run under LangGraph; call again with the same thread to continue (R10)."""
        from langgraph.checkpoint.sqlite import SqliteSaver
        from langgraph.graph import END, START, StateGraph

        g = StateGraph(State)
        for name in ("plan", "explore", "shortlist", "doubt", "decide"):
            g.add_node(name, getattr(self, name))
        g.add_edge(START, "plan")
        for name in ("plan", "explore", "shortlist", "doubt"):
            g.add_conditional_edges(name, self.next_step, ["explore", "shortlist", "doubt", "decide"])
        g.add_edge("decide", END)
        checkpoint.parent.mkdir(parents=True, exist_ok=True)
        config = {"configurable": {"thread_id": thread}, "recursion_limit": 100}
        with SqliteSaver.from_conn_string(str(checkpoint)) as saver:
            graph = g.compile(checkpointer=saver)
            old = graph.get_state(config)
            if old.values and not old.next:
                return old.values  # already finished
            return graph.invoke(None if old.next else {}, config, durability="sync")
