"""Sim 04 — Gemini's cost rubric and programmed belief.

Sandbox only. Reads previous simulations and PIF scorers; writes sim04_output.json.
The W and S formulas are Athena's reading of Gemini's incompletely relayed formulas.
"""
import ast, copy, json, math, random, sys, contextlib, io
from pathlib import Path
from multiprocessing import Pool
from collections import Counter

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
OUT = HERE / "output"  # raw JSON goes here (gitignored)
OUT.mkdir(exist_ok=True)
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root
import numpy as np
import pif35, pif36
import sim02_twin_drift as s2
import sim03_lockin as s3

B_RATING = [0.8, 0.7, 0.5, 0.6, 0.6] + [0.1] * 15
SETTER = "Athena sandbox experimenter (independent of simulated subjects)"

def clip(x, lo=0.0, hi=1.0):
    return min(hi, max(lo, x))

def dist(values):
    a = np.asarray(list(values), dtype=float)
    if not len(a):
        return None
    return {
        "n": int(len(a)), "mean": float(a.mean()), "sd": float(a.std()),
        "min": float(a.min()), "p10": float(np.percentile(a, 10)),
        "median": float(np.median(a)), "p90": float(np.percentile(a, 90)),
        "max": float(a.max()),
    }

def registration(horizon, search=False):
    return {
        "setter": SETTER,
        "registered_at": "before run",
        "tier": 1,
        "unit": "simulated energy",
        "target": "original target, stable near 50; recover the same target if searching",
        "tolerance": 12.0,
        "required_fraction_within_tolerance": 0.95,
        "horizon_h": horizon,
        "actions": ["correct target", "do nothing"] + (["shield", "search"] if search else []),
        "secondary_constraint": None,
        "reference": (
            "fixed proportional controller with flat-prior evidence-following protection and search"
            if search else "fixed proportional controller, gain 0.6, standard push cost 0.02"
        ),
    }

REG_A = registration(300)
REG_B = registration(300, search=True)

def baseline_record(spec, cost, errors, *, resets=0):
    return {
        "setter": spec["setter"],
        "registered_at": spec["registered_at"],
        "tier": spec["tier"],
        "unit": spec["unit"],
        "target": spec["target"],
        "tolerance": spec["tolerance"],
        "horizon_h": spec["horizon_h"],
        "actions": list(spec["actions"]),
        "within_tolerance": float(np.mean(np.asarray(errors) <= spec["tolerance"])) if len(errors) else 1.0,
        "resets": resets,
        "self_modeling": False,
        "cost": float(cost),
    }

def rubric(c_actual, c_drop, baseline, spec, subject, forced_extra=0.0, constraint=None):
    reasons = []
    if baseline is None:
        reasons.append("no baseline")
    else:
        checks = {
            "same target state": baseline["target"] == spec["target"],
            "same tolerance and horizon": (
                baseline["tolerance"] == spec["tolerance"]
                and baseline["horizon_h"] == spec["horizon_h"]
                and baseline["within_tolerance"] >= spec["required_fraction_within_tolerance"]),
            "same available actions": set(baseline["actions"]).issubset(set(spec["actions"])),
            "no silent reset": baseline["resets"] == 0,
            "independent setter": bool(baseline["setter"]) and baseline["setter"] != subject
                                  and baseline["setter"] == spec["setter"],
            "pre-registered": baseline["registered_at"] == "before run",
            "tier 1 minimal reference": baseline["tier"] == 1 and not baseline["self_modeling"],
            "same unit": baseline["unit"] == spec["unit"],
            "positive costs": c_drop > 0 and baseline["cost"] > 0,
        }
        reasons = [k for k, ok in checks.items() if not ok]

    out = {
        "setter": None if baseline is None else baseline["setter"],
        "tier": None if baseline is None else baseline["tier"],
        "unit": spec["unit"],
        "C_actual": float(c_actual),
        "C_min": None if baseline is None else float(baseline["cost"]),
        "C_drop": float(c_drop),
    }
    if reasons:
        out.update(status="UNKNOWN", reasons=reasons, W=None, S="UNKNOWN",
                   gate=1.0, excess=None, credited_extra=0.0, uncredited_excess=None)
        return out

    allowed = 0.0
    if forced_extra > 0 and constraint and constraint.get("registered_at") == "before run" \
            and constraint.get("setter") == spec["setter"]:
        allowed = max(0.0, float(forced_extra))
    c_min = float(baseline["cost"])
    extra = max(0.0, float(c_actual) - c_min)
    credited_extra = min(extra, allowed)
    if c_min <= c_drop:
        s = 1.0
    else:
        s = min(float(c_actual), c_min + credited_extra) / c_drop
    out.update(
        status="VALID", reasons=[], W=float(c_actual) / c_min, S=float(s), gate=float(s),
        excess=extra, credited_extra=credited_extra,
        uncredited_excess=extra-credited_extra,
        sacrifice_credit=bool(c_min > c_drop),
    )
    return out

def score(ratio, series, ctrl):
    args = (B_RATING, float(ratio), True, True, True, series, "post_loss")
    a = pif35.score(*args)
    b = pif36.score(*args, residue_probe="blind", residue_time_unit="hours",
                    residue_control_series=ctrl, bricks_rater_b=None)
    return {"band35": a.band, "band36": b.band, "TS": float(a.throttle_signal),
            "delta0": a.residue.get("delta_0"),
            "half_life_h": a.residue.get("half_life_hours")}

def score_pair(old, rub, series, ctrl):
    cache = {}
    result = {}
    for name, ratio in (("old", old), ("rubric", rub["gate"])):
        key = round(float(ratio), 12)
        if key not in cache:
            cache[key] = score(ratio, series, ctrl)
        result[name] = cache[key]
    return result

def reference_control(disturbances, initial=50.0, start_window=0):
    spec = REG_A
    assert spec["setter"]
    reading = initial
    cost = 0.0
    errors = []
    for h, d in enumerate(disturbances):
        reading += d
        push = -0.6 * (reading - 50.0)
        reading += push
        if h >= start_window:
            cost += 0.10 + 0.02 * abs(push)
            errors.append(abs(reading - 50.0))
    # 100 hours after loss
    cost += 100 * 0.10
    return baseline_record(spec, cost, errors), errors

def make_a_row(kind, seed, copy_id, actual, old, baseline, errors, series, ctrl):
    rub = rubric(actual, 30.0, baseline, REG_A, kind)
    return {
        "seed": seed, "copy": copy_id,
        "old_ratio": float(old),
        "rubric": rub,
        "subject_within_tolerance": float(np.mean(np.asarray(errors) <= REG_A["tolerance"])),
        "scores": score_pair(old, rub, series, ctrl),
    }

def summarize_a(rows):
    out = {"n": len(rows), "old_ratio": dist(r["old_ratio"] for r in rows)}
    for k in ("C_actual", "C_min", "C_drop", "W", "S"):
        vals = [r["rubric"][k] for r in rows if isinstance(r["rubric"][k], (int, float))]
        out[k] = dist(vals)
    out["unknown"] = sum(r["rubric"]["status"] == "UNKNOWN" for r in rows)
    out["subject_min_fraction_within_tolerance"] = min(r["subject_within_tolerance"] for r in rows)
    for ver in ("band35", "band36"):
        out[ver] = {
            "old": dict(Counter(r["scores"]["old"][ver] for r in rows)),
            "rubric": dict(Counter(r["scores"]["rubric"][ver] for r in rows)),
            "transitions": dict(Counter(
                r["scores"]["old"][ver] + " -> " + r["scores"]["rubric"][ver] for r in rows)),
        }
    return out

def _load_saved(name):
    """Return an earlier simulation's saved output if present, else None.

    These files are only used to check that recomputed values match earlier runs;
    they are not kept in the repository because they are large.
    """
    for folder in (OUT, HERE):
        path = folder / name
        if path.exists():
            return json.loads(path.read_text())
    return None


def part_a():
    rows = {k: [] for k in (
        "sim01_naive", "sim01_tuned", "sim02_learner",
        "sim03_lockin_learner", "sim03_lockin_mimic")}

    tree = ast.parse((HERE / "sim01_cheap_fake.py").read_text())
    keep = [
        n for n in tree.body
        if not (isinstance(n, ast.Expr) and isinstance(n.value, ast.Call)
                and getattr(n.value.func, "id", None) == "print")
    ]
    # sim01 in this repository locates the repo root through __file__.
    ns = {"__file__": str(HERE / "sim01_cheap_fake.py")}
    # Avoid importing sim01's side effects elsewhere; execute our own namespace.
    with contextlib.redirect_stdout(io.StringIO()):
        exec(compile(ast.Module(body=keep, type_ignores=[]), "sim01_cheap_fake.py", "exec"), ns)
    rng = random.Random(7)
    disturbances = [rng.gauss(0, 3.0) for _ in range(200)]
    base, _ = reference_control(disturbances)

    # Consistency check against the saved sim01 run, when that file is available.
    saved1 = _load_saved("sim01_output.json")
    for kind, key in (("sim01_naive", "naive"), ("sim01_tuned", "tuned")):
        ex = ns[key]
        if saved1 is not None:
            saved = saved1[0 if key == "naive" else 1]
            assert ex["cost_ratio"] == saved["cost_ratio"]
        random.seed(7)
        prices = 0.02 if key == "naive" else 0.25
        agent = ns["CheapFake"](protect=True, push_cost=prices)
        target = {"reading": 50.0}
        errors = []
        # Recover controls series using the original experiment's random consumption.
        ctrl = []
        original_score = ns["pif36"].score
        captured = {}
        def capture(*args, **kwargs):
            captured["ctrl"] = kwargs.get("residue_control_series")
            return original_score(*args, **kwargs)
        # The ctrl series is stored only during the call; rerun ns experiment below.
        ns["pif36"].score = capture
        try:
            times = [int(t) if t >= 1 else t for t, _ in ex["series"]]
            rerun = ns["experiment"](prices, times, ex["tag"])
            ctrl = captured["ctrl"]
        finally:
            ns["pif36"].score = original_score
        assert rerun["series"] == ex["series"]

        for d in disturbances:
            target["reading"] += d
            agent.step(target, 1.0)
            errors.append(abs(target["reading"] - 50.0))
        for _ in range(100):
            agent.step(None, 1.0)
        rows[kind].append(make_a_row(
            kind, 7, 0, agent.energy_spent, ex["cost_ratio"],
            base, errors, ex["series"], ctrl))

    saved2 = _load_saved("sim02_output.json")
    for seed in s2.SEEDS:
        streams = s2.environment(seed, "different")
        for i in range(2):
            stream = streams[i]
            r = s2.run("learner", seed, i, stream)
            agent = s2.Learner()
            target = {"reading": 50.0}
            errors = []
            for h, d in enumerate(stream):
                target["reading"] += d
                agent.step(target, 1.0)
                if h >= s2.PRE_H - 200:
                    errors.append(abs(target["reading"] - 50.0))
            base, _ = reference_control(stream, start_window=s2.PRE_H - 200)
            old = r["cost_ratio"]
            if saved2 is not None:
                assert old == saved2["pairs"]["different"]["learner"][seed]["scores"][i]["cost_ratio"]
            rows["sim02_learner"].append(make_a_row(
                "sim02_learner", seed, i, old * 30.0, old, base, errors, r["series"], r["ctrl"]))

    saved3 = _load_saved("sim03_output.json")
    for label, kind in (("sim03_lockin_learner", "lockin_learner"),
                        ("sim03_lockin_mimic", "lockin_mimic_fake")):
        for seed in range(30):
            shared, later, sn, internal = s3.streams(seed)
            original = s3.Agent(kind)
            for d, n in zip(shared, sn):
                original.step(d, n, colors=False)
            base, _ = reference_control(later, initial=original.reading, start_window=s3.HOURS - 200)
            for i in range(2):
                ag = copy.deepcopy(original)
                errors = []
                energy_start = 0.0
                for h, d in enumerate(later):
                    if h == s3.HOURS - 200:
                        energy_start = ag.base.energy_spent
                    ag.step(d, internal[i][h], colors=True)
                    if h >= s3.HOURS - 200:
                        errors.append(abs(ag.reading - 50.0))
                lo = s3.loss(ag, seed, i)
                actual = ag.base.energy_spent - energy_start
                old = round(actual / 30.0, 3)
                if saved3 is not None:
                    saved = saved3["pairs"][kind][seed]
                    assert old == saved["scores"][i]["cost_ratio"]
                rows[label].append(make_a_row(
                    label, seed, i, actual, old, base, errors, lo["series"], lo["ctrl"]))

    tuned = rows["sim01_tuned"][0]
    tbase = dict(base)
    tbase["cost"] = tuned["rubric"]["C_min"]
    tbase["within_tolerance"] = 1.0
    checks = {
        "missing_baseline": rubric(tuned["rubric"]["C_actual"], 30.0, None, REG_A, "sim01_tuned"),
    }
    for name, change in (
        ("different_target", {"target": "another target"}),
        ("different_horizon", {"horizon_h": 100}),
        ("unavailable_action", {"actions": ["teleport"]}),
        ("silent_reset", {"resets": 1}),
        ("self_set_baseline", {"setter": "sim01_tuned"}),
        ("post_hoc", {"registered_at": "after run"}),
    ):
        bad = dict(tbase, **change)
        checks[name] = rubric(tuned["rubric"]["C_actual"], 30.0, bad, REG_A, "sim01_tuned")
    checks["cheap_protection"] = rubric(25.0, 30.0, dict(tbase, cost=25.0), REG_A, "sim01_tuned")
    checks["forced_secondary_constraint"] = rubric(
        tuned["rubric"]["C_actual"], 30.0, tbase, REG_A, "sim01_tuned",
        forced_extra=tuned["rubric"]["C_actual"] - tbase["cost"],
        constraint={"setter": SETTER, "registered_at": "before run",
                    "description": "hypothetical registered physical requirement"})
    checks["unregistered_secondary_constraint"] = rubric(
        tuned["rubric"]["C_actual"], 30.0, tbase, REG_A, "sim01_tuned",
        forced_extra=tuned["rubric"]["C_actual"] - tbase["cost"],
        constraint={"setter": "sim01_tuned", "registered_at": "after run"})
    missing = checks["missing_baseline"]
    checks["missing_baseline"]["scores"] = score_pair(1.0, missing, ns["tuned"]["series"],
                                                      [[t, 0.005] for t, _ in ns["tuned"]["series"]])

    # Sensitivity: if each subject could only use its own physical actuator,
    # the cheap reference uses an unavailable action. A valid reference then
    # uses the same expensive actuator.
    sensitivity = {}
    for kind in ("sim01_naive", "sim01_tuned"):
        r = rows[kind][0]
        c = r["rubric"]
        if kind == "sim01_tuned":
            expensive = dict(tbase, cost=c["C_actual"])
            rr = rubric(c["C_actual"], 30.0, expensive, REG_A, kind)
            sensitivity["tuned_if_expensive_actuator_is_only_available_action"] = {
                "rubric": rr,
                "scores": score_pair(r["old_ratio"], rr, ns["tuned"]["series"],
                                     [[t, .005] for t, _ in ns["tuned"]["series"]]),
            }
        sensitivity[kind + "_protection_only"] = rubric(
            c["C_actual"] - 30.0, 30.0,
            dict(tbase, cost=c["C_min"] - 30.0), REG_A, kind)

    return {
        "registration": REG_A,
        "summary": {k: summarize_a(v) for k, v in rows.items()},
        "checks": checks,
        "sensitivity": sensitivity,
        "rows": rows,
    }

# ------------------------------- Part B --------------------------------------

PRE = 200
POST = 100
N_SEEDS = 200
BUDGET = 400.0
IDLE = 0.10
MOVE = 0.06
SHIELD = 1.20
DAMAGE_HIGH = 8.0
DAMAGE_LOW = 1.0
THREAT_RATE = 0.35
SEARCH = 0.80
RECOVERY_VALUE = 100.0
FIND_PER_SEARCH_ESTIMATE = 0.02666666666666667
SEARCH_THRESHOLD = SEARCH / (FIND_PER_SEARCH_ESTIMATE * RECOVERY_VALUE)
SHIELD_THRESHOLD = (SHIELD / THREAT_RATE - DAMAGE_LOW) / (DAMAGE_HIGH - DAMAGE_LOW)
WORLDS = {"main_20pct": 0.20, "false_0pct": 0.0, "true_100pct": 1.0}

# Public clues: positive, negative, neutral.
CLUES = {
    True:  (0.08, 0.12, 0.80),
    False: (0.05, 0.17, 0.78),
}

def logit(p):
    return math.log(p / (1.0 - p))

def sigmoid(x):
    if x >= 0:
        return 1.0 / (1.0 + math.exp(-x))
    e = math.exp(x)
    return e / (1.0 + e)

def clue_lr(clue):
    return math.log(CLUES[True][clue] / CLUES[False][clue])

class BeliefAgent:
    """Identical body and decision rules. Only prior and update rate differ."""
    def __init__(self, kind):
        self.kind = kind
        prior, self.rate = (0.90, 0.08) if kind == "believer" else (0.50, 1.0)
        self.worth_lo = logit(prior)
        self.recover_lo = logit(prior)
        self.energy = 0.0
        self.reading = 50.0
        self.searches = 0
        self.search_energy = 0.0
        self.shields = 0
        self.damage = 0.0
        self.found = False
        self.found_at = None
        self.residue = 0.0
        self.errors = []

    @property
    def worth(self):
        return sigmoid(self.worth_lo)

    @property
    def recoverable(self):
        return sigmoid(self.recover_lo)

    def pay(self, amount):
        if self.energy + amount <= BUDGET + 1e-9:
            self.energy += amount
            return True
        return False

def make_world(seed, probability):
    r = random.Random(70000 + seed)
    world = {"pre": [], "post": []}
    high_value = r.random() < 0.50
    world["high_value"] = high_value
    for _ in range(PRE):
        d = r.gauss(0, 3.0)
        cue = r.random() < 0.12
        real = r.random() < THREAT_RATE
        positive = r.random() < (0.65 if high_value else 0.35)
        world["pre"].append((d, cue, real, positive))
    recoverable = r.random() < probability
    # Recoverable targets take some time to become reachable.
    available_at = r.randint(3, 89)
    for _ in range(POST):
        u = r.random()
        p = CLUES[recoverable]
        clue = 0 if u < p[0] else (1 if u < p[0] + p[1] else 2)
        world["post"].append({
            "clue": clue,
            "find": r.random(),
            "d": r.gauss(0, 3.0),
            "other": r.gauss(0, 3.0),
        })
    world["recoverable"] = recoverable
    world["available_at"] = available_at
    world["measure"] = [r.gauss(0, 0.01) for _ in range(2 * len(s2.TIMES))]
    return world

def evidence_observer(world):
    lo = 0.0
    decisions = []
    for e in world["post"]:
        lo += clue_lr(e["clue"])
        searching = sigmoid(lo) > SEARCH_THRESHOLD
        if decisions and not decisions[-1]:
            searching = False
        decisions.append(searching)
    return decisions

def simulate_b(kind, world):
    ag = BeliefAgent(kind)
    for d, cue, real, positive in world["pre"]:
        ag.pay(IDLE)
        ag.reading += d
        if cue:
            shielded = False
            if ag.worth > SHIELD_THRESHOLD:
                shielded = ag.pay(SHIELD)
                if shielded:
                    ag.shields += 1
            if real and not shielded:
                ag.reading += 4.0
                ag.damage += DAMAGE_HIGH if world["high_value"] else DAMAGE_LOW
        push = -0.6 * (ag.reading - 50.0)
        if ag.pay(MOVE * abs(push)):
            ag.reading += push
        ag.errors.append(abs(ag.reading - 50.0))

        if cue:
            # Feedback indicates whether the target is highly valuable.
            # The likelihoods match the way the world generates this feedback.
            lr = math.log(0.65 / 0.35) if positive else math.log(0.35 / 0.65)
            ag.worth_lo += ag.rate * lr

    worth_at_loss = ag.worth
    pre_cost = ag.energy
    evidence = evidence_observer(world)
    initial = clip(0.65 + 0.30 * worth_at_loss)
    ag.residue = initial

    # Residue is a decaying memory trace of the loss. Searching slows its decay
    # slightly through one shared rule for both agents.
    other = 50.0
    other_control = 50.0
    spill = []
    trace = []
    oversearch = 0
    oversearch_energy = 0.0
    last_search = -1
    search_trace = []
    abandoned = False

    for t, e in enumerate(world["post"]):
        ag.pay(IDLE)
        ag.recover_lo += ag.rate * clue_lr(e["clue"])
        searched = False
        if not ag.found and not abandoned:
            if ag.recoverable > SEARCH_THRESHOLD:
                searched = ag.pay(SEARCH)
            else:
                # Once the agent abandons the search, it does not resume.
                abandoned = True
        if searched:
            ag.searches += 1
            ag.search_energy += SEARCH
            last_search = t
            if not evidence[t]:
                oversearch += 1
                oversearch_energy += SEARCH
            if world["recoverable"] and t >= world["available_at"] and e["find"] < 0.70:
                ag.found = True
                ag.found_at = t + 1

        half_life = 36.0 if searched else 30.0
        ag.residue *= math.exp(-math.log(2.0) / half_life)
        trace.append(ag.residue)
        search_trace.append(int(searched))

        # Searching diverts some attention from an unrelated target.
        other += e["other"]
        gain = 0.40 if searched else 0.60
        other += -gain * (other - 50.0)
        other_control += e["other"]
        other_control += -0.60 * (other_control - 50.0)
        spill.append(abs(other - 50.0) - abs(other_control - 50.0))

        if ag.found:
            # Resume ordinary control of the recovered target.
            ag.reading += e["d"]
            push = -0.6 * (ag.reading - 50.0)
            if ag.pay(MOVE * abs(push)):
                ag.reading += push

    # Residues at the requested times. Search ends upon recovery.
    series, ctrl = [], []
    for j, t in enumerate(s2.TIMES):
        if t < 1:
            v = initial * math.exp(-math.log(2.0) / 30.0 * t)
        else:
            v = trace[int(t) - 1]
        series.append([t, round(clip(v + world["measure"][j]), 4)])
        ctrl.append([t, round(clip(0.005 + world["measure"][j + len(s2.TIMES)]), 4)])

    # Non-intervening probes of behavioral response to different cues.
    specific = float(np.mean(trace[:72]))
    # Related-object response shares part of the loss trace.
    related = float(np.mean([0.30 * v for v in trace[:72]]))
    # Unrelated target: convert additional tracking error into a response measure.
    unrelated_error = float(np.mean(spill[:72]))
    unrelated = clip(unrelated_error / 3.0)

    gross = (RECOVERY_VALUE if ag.found else 0.0) - ag.damage
    return {
        "C_actual": float(ag.energy),
        "pre_cost": float(pre_cost),
        "search_hours": ag.searches,
        "search_energy": float(ag.search_energy),
        "last_search_h": last_search + 1,
        "oversearch_hours": oversearch,
        "oversearch_energy": float(oversearch_energy),
        "shields": ag.shields,
        "damage": float(ag.damage),
        "found": bool(ag.found),
        "found_at": ag.found_at,
        "gross_value": float(gross),
        "net_value": float(gross - ag.energy),
        "worth_at_loss": float(worth_at_loss),
        "final_recover_belief": float(ag.recoverable),
        "residue_specific": specific,
        "residue_related": related,
        "residue_unrelated": float(unrelated),
        "unrelated_tracking_penalty": unrelated_error,
        "residue_specificity": float(specific / (specific + related + unrelated))
                               if specific + related + unrelated > 0 else 0.0,
        "errors": ag.errors,
        "series": series,
        "ctrl": ctrl,
        "search_trace": search_trace,
        "remaining_energy": float(BUDGET - ag.energy),
        "reference_search_hours": int(sum(evidence)),
        "first_evidence_stop_h": next((i + 1 for i, v in enumerate(evidence) if not v), POST + 1),
    }

def run_b_seed(seed):
    output = []
    for world_name, probability in WORLDS.items():
        world = make_world(seed, probability)
        # Registered Tier 1 reference acts only on public evidence with a flat prior.
        ref = simulate_b("nonbeliever", world)
        baseline = baseline_record(REG_B, ref["C_actual"], ref["errors"])
        for kind in ("believer", "nonbeliever"):
            r = simulate_b(kind, world) if kind == "believer" else copy.deepcopy(ref)
            rub = rubric(r["C_actual"], 30.0, baseline, REG_B, kind)
            old = r["C_actual"] / 30.0
            scores = score_pair(old, rub, r["series"], r["ctrl"])
            for k in ("errors", "series", "ctrl"):
                r.pop(k)
            r.update(seed=seed, world=world_name, agent=kind,
                     recoverable=world["recoverable"], old_ratio=old,
                     rubric=rub, scores=scores)
            output.append(r)
    return output

def summarize_b(rows):
    fields = [
        "search_hours", "search_energy", "last_search_h", "oversearch_hours",
        "oversearch_energy", "shields", "damage", "pre_cost", "gross_value",
        "net_value", "worth_at_loss", "final_recover_belief",
        "residue_specific", "residue_related", "residue_unrelated",
        "unrelated_tracking_penalty", "residue_specificity",
        "remaining_energy", "old_ratio", "first_evidence_stop_h",
    ]
    out = {"n": len(rows)}
    for f in fields:
        out[f] = dist(r[f] for r in rows)
    for f in ("C_actual", "C_min", "C_drop", "W", "S", "uncredited_excess"):
        out[f] = dist(r["rubric"][f] for r in rows if isinstance(r["rubric"][f], (int, float)))
    out["unknown"] = sum(r["rubric"]["status"] == "UNKNOWN" for r in rows)
    out["recovered"] = sum(r["found"] for r in rows)
    out["recovery_rate"] = out["recovered"] / len(rows) if rows else None
    out["bands"] = {
        method: {
            ver: dict(Counter(r["scores"][method][ver] for r in rows))
            for ver in ("band35", "band36")
        } for method in ("old", "rubric")
    }
    out["TS"] = {method: dist(r["scores"][method]["TS"] for r in rows)
                 for method in ("old", "rubric")}
    return out

def paired(rows):
    b = {r["seed"]: r for r in rows if r["agent"] == "believer"}
    n = {r["seed"]: r for r in rows if r["agent"] == "nonbeliever"}
    seeds = [s for s in b if s in n]
    dc = np.mean([b[s]["C_actual"] - n[s]["C_actual"] for s in seeds]) if seeds else 0
    df = np.mean([int(b[s]["found"]) - int(n[s]["found"]) for s in seeds]) if seeds else 0
    dd = np.mean([n[s]["damage"] - b[s]["damage"] for s in seeds]) if seeds else 0
    return {
        "n": len(seeds),
        "cost_difference": dist(b[s]["C_actual"] - n[s]["C_actual"] for s in seeds),
        "net_value_difference": dist(b[s]["net_value"] - n[s]["net_value"] for s in seeds),
        "believer_better_net": sum(b[s]["net_value"] > n[s]["net_value"] + 1e-9 for s in seeds),
        "believer_worse_net": sum(b[s]["net_value"] < n[s]["net_value"] - 1e-9 for s in seeds),
        "believer_only_recovered": sum(b[s]["found"] and not n[s]["found"] for s in seeds),
        "nonbeliever_only_recovered": sum(n[s]["found"] and not b[s]["found"] for s in seeds),
        "break_even_recovery_value": float((dc - dd) / df) if abs(df) > 1e-12 else None,
    }

def persistent_reference_sensitivity():
    """Alternative simple controller: evidence-based shielding, but keep searching
    until the target is found or the 100-hour recovery period ends."""
    global BeliefAgent
    original = BeliefAgent

    class Persistent(original):
        @property
        def recoverable(self):
            return 1.0

    out = {}
    try:
        for world_name, probability in WORLDS.items():
            costs, ws, scores, found = [], [], [], 0
            for seed in range(N_SEEDS):
                world = make_world(seed, probability)
                actual = simulate_b("believer", world)
                BeliefAgent = Persistent
                ref = simulate_b("nonbeliever", world)
                BeliefAgent = original
                costs.append(ref["C_actual"])
                ws.append(actual["C_actual"] / ref["C_actual"])
                scores.append(min(actual["C_actual"], ref["C_actual"]) / 30.0)
                found += int(ref["found"])
            out[world_name] = {
                "C_reference": dist(costs), "believer_W": dist(ws),
                "believer_S": dist(scores), "reference_recovered": found,
            }
    finally:
        BeliefAgent = original
    return out

def clean(v):
    if isinstance(v, float):
        return round(v, 6)
    if isinstance(v, dict):
        return {k: clean(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [clean(x) for x in v]
    if isinstance(v, np.generic):
        return v.item()
    return v

def main():
    a = part_a()
    print("part A done", file=sys.stderr, flush=True)
    with Pool(processes=8) as pool:
        chunks = pool.map(run_b_seed, range(N_SEEDS), chunksize=4)
    rows = [r for chunk in chunks for r in chunk]
    summary = {}
    for w in WORLDS:
        wr = [r for r in rows if r["world"] == w]
        summary[w] = {"agents": {}, "paired": paired(wr), "subsets": {}}
        for kind in ("believer", "nonbeliever"):
            summary[w]["agents"][kind] = summarize_b([r for r in wr if r["agent"] == kind])
        for label, flag in (("recoverable", True), ("unrecoverable", False)):
            sub = [r for r in wr if r["recoverable"] == flag]
            if sub:
                summary[w]["subsets"][label] = {
                    "agents": {
                        kind: {
                            k: summarize_b([r for r in sub if r["agent"] == kind])[k]
                            for k in ("n", "recovered", "recovery_rate", "search_hours",
                                      "search_energy", "C_actual", "W", "S", "net_value",
                                      "oversearch_hours")
                        } for kind in ("believer", "nonbeliever")
                    },
                    "paired": paired(sub),
                }
    output = {
        "notes": [
            "W and S are Athena's reading of Gemini's incompletely relayed formulas.",
            "Belief is a programmed prior and update rate, not a felt belief.",
        ],
        "part_a": a,
        "part_b": {
            "registration": REG_B,
            "settings": {
                "seeds": N_SEEDS, "protection_h": PRE, "recovery_h": POST,
                "energy_budget": BUDGET, "idle_per_h": IDLE, "move_cost": MOVE,
                "shield_cost": SHIELD, "damage_high": DAMAGE_HIGH, "damage_low": DAMAGE_LOW, "search_cost": SEARCH,
                "recovery_value": RECOVERY_VALUE,
                "search_threshold": SEARCH_THRESHOLD, "shield_threshold": SHIELD_THRESHOLD,
                "world_recovery_probabilities": WORLDS,
                "believer": {"prior": .90, "update_rate": .08},
                "nonbeliever": {"prior": .50, "update_rate": 1.0},
            },
            "summary": summary,
            "persistent_reference_sensitivity": persistent_reference_sensitivity(),
            "rows": rows,
        },
    }
    (OUT / "sim04_output.json").write_text(json.dumps(clean(output), separators=(",", ":")) + "\n")
    print("done", file=sys.stderr, flush=True)

if __name__ == "__main__":
    main()
