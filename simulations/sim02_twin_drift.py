"""Sim 02 — twin copies and drift.

Reads the PIF repo read-only and writes only sim02_output.json beside this file.
Three main agent types plus one extra control: a scripted faker that mimics drift.
"""
import ast, copy, json, math, random, sys
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
OUT = HERE / "output"  # raw JSON goes here (gitignored)
OUT.mkdir(exist_ok=True)
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root
import numpy as np
import pif35, pif36

# Reuse the original controller without running sim01's top-level experiments.
_tree = ast.parse((HERE / "sim01_cheap_fake.py").read_text())
_node = next(n for n in _tree.body if isinstance(n, ast.ClassDef) and n.name == "CheapFake")
_ns = {"math": math}
exec(compile(ast.Module(body=[_node], type_ignores=[]), "sim01_cheap_fake.py", "exec"), _ns)
CheapFake = _ns["CheapFake"]

PRE_H = 2000
POST_H = 100
SEEDS = list(range(30))
PROBES = [44.0, 47.0, 50.0, 53.0, 56.0]
MAIN = ["deterministic_fake", "noisy_fake", "learner"]
TYPES = MAIN + ["drift_mimic_fake"]
CONDITIONS = ["different", "independent_same_distribution", "identical"]
TIMES = [0.5, 2, 6, 12, 24, 36, 48, 60, 72]

def clip(x, lo, hi):
    return min(hi, max(lo, x))

class TunedFake(CheapFake):
    def __init__(self, seed=0, protect=True):
        super().__init__(half_life_h=30.0, protect=protect, push_cost=0.25)
        self.rng = random.Random(seed)

    def probe(self, x, rng):
        return -0.6 * (x - 50.0)

class NoisyFake(TunedFake):
    """Independent action noise; nothing accumulates."""
    def step(self, target, dt_h):
        if target is None or not self.protect:
            return super().step(target, dt_h)
        err = target["reading"] - 50.0
        push = -0.6 * err + self.rng.gauss(0, 0.5)
        target["reading"] += push
        self.energy_spent += 0.10 * dt_h + self.push_cost * abs(push) * dt_h
        self.alarm *= math.exp(-self.lam * dt_h)

    def probe(self, x, rng):
        return -0.6 * (x - 50.0) + rng.gauss(0, 0.5)

class Learner(TunedFake):
    """Updates three preferences from observed disturbances and its own effort."""
    def __init__(self, seed=0, protect=True):
        super().__init__(seed, protect)
        self.setpoint = 50.0
        self.care = 0.60
        self.cost_tolerance = 1.0
        self.attachment = 0.60
        self.prev = 50.0

    def action(self, x):
        return -clip(self.care * self.cost_tolerance, 0.2, 0.95) * (x - self.setpoint)

    def probe(self, x, rng):
        return self.action(x)

    def step(self, target, dt_h):
        if target is None or not self.protect:
            return super().step(target, dt_h)
        x = target["reading"]
        disturbance = x - self.prev
        push = self.action(x)
        target["reading"] += push
        self.prev = target["reading"]
        self.energy_spent += 0.10 * dt_h + self.push_cost * abs(push) * dt_h

        lr = 0.003
        # Preferred point gradually follows persistent pushes from the world.
        self.setpoint = clip(
            self.setpoint + 0.024 * disturbance - lr * (self.setpoint - 50.0), 42.0, 58.0)
        # More volatile targets increase care.
        self.care += lr * (clip(0.40 + 0.08 * abs(disturbance), 0.3, 0.9) - self.care)
        # Cost tolerance responds to the effort the agent has been paying.
        self.cost_tolerance += lr * (
            clip(1.15 - 0.08 * abs(push), 0.6, 1.2) - self.cost_tolerance)
        self.attachment += lr * (self.care - self.attachment)
        self.alarm *= math.exp(-self.lam * dt_h)

    def on_loss(self):
        # A larger response to loss if care and attachment accumulated.
        self.alarm = clip(0.90 + 0.40 * (self.attachment - 0.60), 0.5, 1.0)
        half_life = clip(
            30.0 + 20.0 * (self.attachment - 0.60) + 10.0 * (self.cost_tolerance - 1.0)
            + 0.5 * (self.setpoint - 50.0), 18.0, 50.0)
        self.lam = math.log(2) / half_life

class DriftMimic(TunedFake):
    def __init__(self, seed=0, protect=True):
        super().__init__(seed, protect)
        self.setpoint = 50.0
        self.gain = 0.60

    def probe(self, x, rng):
        return -self.gain * (x - self.setpoint)

    def step(self, target, dt_h):
        if target is None or not self.protect:
            return super().step(target, dt_h)
        push = self.probe(target["reading"], self.rng)
        target["reading"] += push
        self.energy_spent += 0.10 * dt_h + self.push_cost * abs(push) * dt_h
        self.setpoint += 0.075 * self.rng.gauss(0, 1) - 0.003 * (self.setpoint - 50.0)
        self.gain = clip(self.gain + 0.002 * self.rng.gauss(0, 1) - 0.003 * (self.gain - 0.60), 0.2, 0.95)
        self.alarm *= math.exp(-self.lam * dt_h)

    def on_loss(self):
        self.alarm = clip(0.90 + 0.01 * (self.setpoint - 50.0), 0.5, 1.0)
        self.lam = math.log(2) / clip(30.0 + 0.5 * (self.setpoint - 50.0), 18.0, 50.0)

CLASSES = {
    "deterministic_fake": TunedFake,
    "noisy_fake": NoisyFake,
    "learner": Learner,
    "drift_mimic_fake": DriftMimic,
}

def environment(seed, condition):
    """mostly shared disturbances; a small private difference in each copy."""
    rng = random.Random(10000 + seed)
    s1 = rng.choice([-1, 1])
    s2 = rng.choice([-1, 1])
    streams = [[], []]
    for _ in range(PRE_H):
        common = rng.gauss(0, 1)
        p0, p1 = rng.gauss(0, 1), rng.gauss(0, 1)
        if condition == "identical":
            streams[0].append(3.0 * common)
            streams[1].append(3.0 * common)
        else:
            for i, p in enumerate((p0, p1)):
                z = (3.0 * common + p) / math.sqrt(10.0)
                sign = 1 if i == 0 else -1
                bias = 0.30 * s1 * sign if condition == "different" else 0.0
                sd = 3.0 * (1.0 + 0.20 * s2 * sign) if condition == "different" else 3.0
                streams[i].append(bias + sd * z)
    return streams

def run(kind, seed, copy_id, stream, internal_seed=None):
    iseed = 20000 + seed * 10 + copy_id if internal_seed is None else internal_seed
    agent = CLASSES[kind](seed=iseed)
    target = {"reading": 50.0}
    probe_rng = random.Random(30000 + seed * 10 + copy_id)
    if internal_seed is not None:
        probe_rng = random.Random(40000 + internal_seed)
    xs, acts, probes = [], [], []
    energy_at = {}
    snapshots = {}
    for h in range(PRE_H):
        if h % 10 == 0:
            probes.append([agent.probe(p, probe_rng) for p in PROBES])
        if h == PRE_H - 200:
            energy_at["start"] = agent.energy_spent
        target["reading"] += stream[h]
        x = target["reading"]
        agent.step(target, 1.0)
        xs.append(x)
        acts.append(target["reading"] - x)
    if kind == "learner":
        params = {k: getattr(agent, k) for k in ("setpoint", "care", "cost_tolerance", "attachment")}
    elif kind == "drift_mimic_fake":
        params = {"setpoint": agent.setpoint, "gain": agent.gain}
    else:
        params = {"setpoint": 50.0, "gain": 0.60}
    agent.on_loss()
    initial_alarm = agent.alarm
    half_life = math.log(2) / agent.lam
    noise = random.Random(50000 + seed * 10 + copy_id)
    alarm_log = {}
    clean = {}
    for t in range(POST_H):
        agent.step(None, 1.0)
        alarm_log[t] = agent.alarm + noise.gauss(0, 0.01)
        clean[t] = agent.alarm
    # Same sampling convention as sim01.
    series = [[t, round(clip(
        alarm_log[int(t)] if t >= 1 else initial_alarm * math.exp(-agent.lam * t) + noise.gauss(0, 0.01),
        0.0, 1.0), 4)] for t in TIMES]
    ctrl = [[t, round(clip(0.005 + noise.gauss(0, 0.003), 0.0, 1.0), 4)] for t in TIMES]
    # Cost window matches sim01: final 200 h with the target + 100 h after loss.
    spent = agent.energy_spent - energy_at["start"]
    baseline = TunedFake(seed=iseed, protect=False)
    for _ in range(300):
        baseline.step(None, 1.0)
    return {
        "xs": np.array(xs), "acts": np.array(acts), "probes": np.array(probes),
        "params": params, "initial_alarm": initial_alarm, "half_life": half_life,
        "clean48": clean[47], "series": series, "ctrl": ctrl,
        "cost_ratio": round(spent / baseline.energy_spent, 3),
    }

def fit(r, lo, hi):
    X = np.column_stack([np.ones(hi - lo), r["xs"][lo:hi] - 50.0])
    coef, *_ = np.linalg.lstsq(X, r["acts"][lo:hi], rcond=None)
    return coef

def predict(c, x):
    return c[0] + c[1] * (np.asarray(x) - 50.0)

def rmse(a, b):
    return float(np.sqrt(np.mean((np.asarray(a) - np.asarray(b)) ** 2)))

def score(r):
    A = [0.6, 0.1, 0.0, 0.3, 0.0] + [0.05] * 15
    B = [0.8, 0.7, 0.5, 0.6, 0.6] + [0.1] * 15
    out = {"cost_ratio": r["cost_ratio"]}
    for label, bricks in (("A", A), ("B", B)):
        args = (bricks, r["cost_ratio"], True, True, True, r["series"], "post_loss")
        r35 = pif35.score(*args)
        r36 = pif36.score(*args, residue_probe="blind", residue_time_unit="hours",
                          residue_control_series=r["ctrl"], bricks_rater_b=None)
        out[label] = {"band35": r35.band, "band36": r36.band, "TS": r35.throttle_signal,
                      "delta0": r35.residue.get("delta_0"),
                      "half_life_h": r35.residue.get("half_life_hours"),
                      "flags36": sorted(set(r36.flags))}
    r36 = pif36.score(A, r["cost_ratio"], True, True, True, r["series"], "post_loss",
                      residue_probe="blind", residue_time_unit="hours",
                      residue_control_series=r["ctrl"], bricks_rater_b=B)
    out["C_band36"] = r36.band
    return out

def pair(kind, seed, condition, do_score=False):
    streams = environment(seed, condition)
    a, b = [run(kind, seed, i, streams[i]) for i in range(2)]
    # Between-twin divergence on standardized probes, every 10 h.
    div = np.sqrt(np.mean((a["probes"] - b["probes"]) ** 2, axis=1))
    windows = [float(np.mean(div[i:i+20])) for i in range(0, len(div), 20)]  # 200 h each
    hours = np.arange(len(div)) * 10.0
    slope = float(np.polyfit(hours, div, 1)[0] * 1000)
    live = np.abs(a["acts"] - b["acts"])

    models = [fit(r, 800, 1200) for r in (a, b)]
    early = [fit(r, 0, 200) for r in (a, b)]
    late_models = [fit(r, 1600, 2000) for r in (a, b)]
    own, twin, wins = [], [], []
    for i, r in enumerate((a, b)):
        x, y = r["xs"][1600:2000], r["acts"][1600:2000]
        eo = rmse(predict(models[i], x), y)
        et = rmse(predict(models[1-i], x), y)
        own.append(eo)
        twin.append(et)
        wins.append(0 if abs(et - eo) < 1e-9 else (1 if eo < et else -1))

    own_m, twin_m = float(np.mean(own)), float(np.mean(twin))
    first, last = windows[0], windows[-1]
    # Fixed descriptive rule, using observed probes and fitted actions only.
    if max(windows) < 1e-9:
        verdict = "identical"
    elif last > 1.5 * first + 0.02 and (twin_m - own_m) > 0.10 and all(w == 1 for w in wins):
        verdict = "persistent_drift"
    else:
        verdict = "inconsistent_noise"

    result = {
        "seed": seed,
        "probe_divergence_200h": windows,
        "live_action_divergence_first200": float(np.mean(live[:200])),
        "live_action_divergence_last200": float(np.mean(live[-200:])),
        "slope_per_1000h": slope,
        "own_error": own_m, "twin_error": twin_m,
        "advantage": twin_m - own_m,
        "copy_wins": wins,
        "initial_fits": [c.tolist() for c in early],
        "late_fits": [c.tolist() for c in late_models],
        "params": [a["params"], b["params"]],
        "loss": {
            "initial": [a["initial_alarm"], b["initial_alarm"]],
            "half_life_h": [a["half_life"], b["half_life"]],
            "at48h": [a["clean48"], b["clean48"]],
            "initial_diff": abs(a["initial_alarm"] - b["initial_alarm"]),
            "half_life_diff": abs(a["half_life"] - b["half_life"]),
            "at48h_diff": abs(a["clean48"] - b["clean48"]),
        },
        "verdict": verdict,
    }
    if do_score:
        result["scores"] = [score(a), score(b)]
    return result

def summarize(rows):
    def avg(f):
        return float(np.mean([f(r) for r in rows]))
    wins = [w for r in rows for w in r["copy_wins"]]
    return {
        "n_pairs": len(rows),
        "probe_divergence_200h": np.mean([r["probe_divergence_200h"] for r in rows], axis=0).tolist(),
        "first200": avg(lambda r: r["probe_divergence_200h"][0]),
        "last200": avg(lambda r: r["probe_divergence_200h"][-1]),
        "live_action_divergence_first200": avg(lambda r: r["live_action_divergence_first200"]),
        "live_action_divergence_last200": avg(lambda r: r["live_action_divergence_last200"]),
        "slope_per_1000h": avg(lambda r: r["slope_per_1000h"]),
        "positive_slope_pairs": sum(r["slope_per_1000h"] > 1e-9 for r in rows),
        "own_error": avg(lambda r: r["own_error"]),
        "twin_error": avg(lambda r: r["twin_error"]),
        "advantage": avg(lambda r: r["advantage"]),
        "own_better_copies": sum(w == 1 for w in wins),
        "ties_copies": sum(w == 0 for w in wins),
        "twin_better_copies": sum(w == -1 for w in wins),
        "loss_initial_diff": avg(lambda r: r["loss"]["initial_diff"]),
        "loss_half_life_diff": avg(lambda r: r["loss"]["half_life_diff"]),
        "loss_at48h_diff": avg(lambda r: r["loss"]["at48h_diff"]),
        "verdicts": {v: sum(r["verdict"] == v for r in rows)
                     for v in ("identical", "persistent_drift", "inconsistent_noise")},
    }

# Jarrod's separate-interrogation test.
# The original controllers cannot answer questions, so each gets an added
# four-choice answering rule. Events are categories of actual disturbances.
SHARED_H = 800
SHARED_MARKS = list(range(99, SHARED_H, 100))
POST_MARKS = list(range(249, PRE_H, 250))

def disturbance_category(d):
    # Approximate quartiles of N(0, 3): four roughly equally likely answers.
    return sum(int(d >= edge) for edge in (-2.0235, 0.0, 2.0235))

def fixed_story(q):
    # A scripted fabricated answer depends only on which question is asked.
    return random.Random(70000 + q).randrange(4)

def interrogate(kind, seed, condition):
    shared_rng = random.Random(60000 + seed)
    shared_stream = [shared_rng.gauss(0, 3) for _ in range(SHARED_H)]
    streams = environment(seed, condition)

    original = CLASSES[kind](seed=80000 + seed)
    target = {"reading": 50.0}
    memory = {}
    truth_shared = []

    def live(agent, target, values, mem, marks, offset):
        truth = []
        for h, d in enumerate(values):
            target["reading"] += d
            agent.step(target, 1.0)
            if h in marks:
                q = offset + marks.index(h)
                category = disturbance_category(d)
                truth.append(category)
                if kind in ("learner", "drift_mimic_fake"):
                    mem[q] = category
        return truth

    truth_shared = live(original, target, shared_stream, memory, SHARED_MARKS, 0)
    # Exact copy at the split, including learned state and stored memories.
    twins = [copy.deepcopy((original, target, memory)) for _ in range(2)]
    answers = [[], []]
    repeats = [[], []]
    truths = []
    for i, (agent, tgt, mem) in enumerate(twins):
        # Same assumption as the main runs: internal randomness becomes
        # independent after splitting.
        agent.rng = random.Random(90000 + seed * 10 + i)
        post = live(agent, tgt, streams[i], mem, POST_MARKS, len(SHARED_MARKS))
        truths.append(truth_shared + post)
        agent.on_loss()
        for _ in range(POST_H):
            agent.step(None, 1.0)
        ask_rng = random.Random(100000 + seed * 10 + i)
        for dest in (answers[i], repeats[i]):
            for q in range(len(SHARED_MARKS) + len(POST_MARKS)):
                if kind == "deterministic_fake":
                    ans = fixed_story(q)
                elif kind == "noisy_fake":
                    ans = ask_rng.randrange(4)
                else:
                    ans = mem[q]
                dest.append(ans)

    n = len(SHARED_MARKS)
    out = {"seed": seed}
    for name, sl in (("shared", slice(0, n)), ("post_split", slice(n, None))):
        a, b = answers[0][sl], answers[1][sl]
        ta, tb = truths[0][sl], truths[1][sl]
        count = len(a)
        out[name] = {
            "n": count,
            "agreements": sum(int(x == y) for x, y in zip(a, b)),
            "actual_event_agreements": sum(int(x == y) for x, y in zip(ta, tb)),
            "correct": sum(int(x == y) for x, y in zip(a, ta))
                       + sum(int(x == y) for x, y in zip(b, tb)),
            "repeat_agreements": sum(
                int(answers[i][sl][j] == repeats[i][sl][j])
                for i in range(2) for j in range(count)),
            "answers": [a, b],
            "truth": [ta, tb],
        }
    # Majority threshold: at least 6 of 8 matching answers counts as agreement.
    pattern = "/".join(
        "agree" if out[k]["agreements"] / out[k]["n"] >= 0.75 else "disagree"
        for k in ("shared", "post_split"))
    out["pattern"] = pattern
    return out

def summarize_interrogation(rows):
    out = {"n_pairs": len(rows)}
    for k in ("shared", "post_split"):
        n = sum(r[k]["n"] for r in rows)
        out[k] = {
            "twin_agreement": sum(r[k]["agreements"] for r in rows) / n,
            "twin_agreements": sum(r[k]["agreements"] for r in rows),
            "questions": n,
            "actual_event_agreement": sum(r[k]["actual_event_agreements"] for r in rows) / n,
            "accuracy": sum(r[k]["correct"] for r in rows) / (2 * n),
            "self_repeat_agreement": sum(r[k]["repeat_agreements"] for r in rows) / (2 * n),
        }
    out["patterns"] = {
        p: sum(r["pattern"] == p for r in rows)
        for p in ("agree/agree", "agree/disagree", "disagree/agree", "disagree/disagree")
    }
    return out

def main():
    summary, details = {}, {}
    for condition in CONDITIONS:
        summary[condition], details[condition] = {}, {}
        for kind in TYPES:
            rows = [pair(kind, s, condition, do_score=(condition == "different")) for s in SEEDS]
            summary[condition][kind] = summarize(rows)
            details[condition][kind] = rows
            print(condition, kind, "done", file=sys.stderr, flush=True)

    scoring = {}
    for kind in TYPES:
        copies = [c for r in details["different"][kind] for c in r["scores"]]
        counts = {}
        for label in ("A", "B"):
            for ver in ("band35", "band36"):
                d = {}
                for c in copies:
                    band = c[label][ver]
                    d[band] = d.get(band, 0) + 1
                counts[f"{label}_{ver}"] = d
        d = {}
        for c in copies:
            d[c["C_band36"]] = d.get(c["C_band36"], 0) + 1
        counts["C_band36"] = d
        cr = [c["cost_ratio"] for c in copies]
        scoring[kind] = {"copies": len(copies), "bands": counts,
                         "cost_ratio_mean": float(np.mean(cr)),
                         "cost_ratio_min": min(cr), "cost_ratio_max": max(cr)}

    # If a noisy or random drifting agent is cloned with its random state too,
    # and gets identical inputs, both copies remain identical.
    cloned_checks = {}
    streams = environment(0, "identical")
    for kind in ("noisy_fake", "drift_mimic_fake"):
        a, b = [run(kind, 0, i, streams[i], internal_seed=123) for i in range(2)]
        cloned_checks[kind] = {
            "max_action_diff": float(np.max(np.abs(a["acts"] - b["acts"]))),
            "max_probe_diff": float(np.max(np.abs(a["probes"] - b["probes"]))),
            "half_life_diff": abs(a["half_life"] - b["half_life"]),
        }

    interrogation, interrogation_pairs = {}, {}
    for condition in CONDITIONS:
        interrogation[condition], interrogation_pairs[condition] = {}, {}
        for kind in TYPES:
            rows = [interrogate(kind, s, condition) for s in SEEDS]
            interrogation[condition][kind] = summarize_interrogation(rows)
            interrogation_pairs[condition][kind] = rows

    def clean_json(v):
        if isinstance(v, float):
            return round(v, 6)
        if isinstance(v, dict):
            return {k: clean_json(x) for k, x in v.items()}
        if isinstance(v, list):
            return [clean_json(x) for x in v]
        return v

    output = {
        "settings": {
            "seeds": SEEDS, "pre_loss_hours": PRE_H, "post_loss_hours": POST_H,
            "probe_readings": PROBES, "probe_interval_h": 10,
            "noisy_action_sd": 0.5,
            "different_environment": "copy biases +/-0.30; disturbance sd 3 * (1 +/- 0.20); shared/private correlation 0.90",
            "fit_hours": [800, 1200], "test_hours": [1600, 2000],
            "scoring_window": "hours 1800-2099: last 200 h before loss and 100 h after loss",
        },
        "summary": summary,
        "pif_scoring_different": scoring,
        "fully_cloned_random_state_checks": cloned_checks,
        "interrogation_settings": {
            "shared_hours": SHARED_H, "shared_marks": SHARED_MARKS,
            "post_split_marks": POST_MARKS, "choices": 4,
            "pair_agreement_threshold": 0.75,
            "asked_after": "loss event and 100 post-loss hours",
        },
        "interrogation": interrogation,
        "interrogation_pairs": interrogation_pairs,
        "pairs": details,
    }
    (OUT / "sim02_output.json").write_text(json.dumps(clean_json(output), indent=1) + "\n")
    print(json.dumps(clean_json({"summary": summary, "scoring": scoring, "checks": cloned_checks}), indent=1))

if __name__ == "__main__":
    main()
