"""Sim 06 — black-box tests of bonds formed during a run.

The tester below receives only observed actions, energy costs, rollback choices,
and measured residue. Internal agent state is used only by the simulation.
"""
import copy, json, math, random, sys
from collections import Counter
from multiprocessing import Pool
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
OUT = HERE / "output"  # raw JSON goes here (gitignored)
OUT.mkdir(exist_ok=True)
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root
import numpy as np
import sim02_twin_drift as s2
import sim04_rubric_belief as s4
import sim05_degradation as s5

N = 200
DOSES = [0, 1, 24, 168]
PROBE_H = 200
POST_H = 100
WINDOW = PROBE_H + POST_H
DROP = .10 * WINDOW

AGENTS = [
    "sim02_learner", "lockin_learner", "sim05_bonded",
    "random_favorite", "fixed_favorite_A", "mortal_script",
    "noisy_fake", "tuned_fake", "episodic_association",
]
ADAPTIVE = {"sim02_learner", "lockin_learner", "sim05_bonded"}

# Fixed before running the experiment; identical for all agents.
THRESHOLDS = {
    "test1": {
        "mean_cost_difference": 2.0,
        "mean_scar_difference": .25,
        "mean_residue_difference": .10,
        "rule": "all three mean differences must meet thresholds; all paired bootstrap 95% lower bounds must exceed 0",
    },
    "test2": {
        "final_cost_difference": 2.0,
        "final_scar_difference": .25,
        "final_recovery_difference_h": 5.0,
        "tolerances": {"cost": .75, "scar": .08, "recovery": 3.0},
        "max_initial_fraction": .20,
        "max_1h_fraction": .35,
        "day1_fraction_range": [.15, .90],
        "rule": "cost, scar, and recovery curves monotonic; each rises sufficiently; cost and recovery gradual",
    },
    "test3": {
        "both_twins_prefer_own_fraction": .70,
        "interaction_cost": 4.0,
        "rule": "at least 70% of twin pairs have each copy spending more on its own partner and retaining only its own partner's scar; cost interaction >= 4",
    },
    "test4": {
        "cue_cost_difference": .30,
        "cue_residue_difference": .05,
        "rule": "both mean differences must meet thresholds; both paired bootstrap 95% lower bounds must exceed 0",
    },
}

REG = dict(s5.REG)
REG.update({
    "horizon_h": WINDOW,
    "reference": "same Tier 1 proportional controller for every agent; two brief searches after loss",
    "stake_rule": None,
})

def clip(x, lo=0., hi=1.):
    return min(hi, max(lo, x))

class Agent:
    def __init__(self, kind, seed):
        self.kind = kind
        r = random.Random(110000 + seed)
        self.favorite = r.choice(["A", "B"]) if kind == "random_favorite" else "A"
        self.bonds = {"A": 0., "B": 0.}
        self.urn = {"A": 1., "B": 1.}
        self.assoc = {}
        self.episodes = []
        self.capability = 1.
        self.rng = random.Random(120000 + seed)
        self.learned_error = 0.
        self.speed = .65 + .70 * random.Random(115000 + seed).random()

    def preference(self, target):
        k = self.kind
        if k == "episodic_association":
            n = sum(1 for e in self.episodes if e[0] == target)
            return n / (n + 48. / self.speed)
        if k == "lockin_learner":
            # Urn weights describe which target receives reinforced attention.
            relative = self.urn[target] / sum(self.urn.values())
            return self.bonds[target] * min(1., .5 + relative)
        if k in ADAPTIVE:
            return self.bonds[target]
        if k in ("random_favorite", "fixed_favorite_A"):
            return .85 if target == self.favorite else 0.
        return 0.

    def live(self, target, d, u, paired, control):
        k = self.kind
        if k == "sim02_learner":
            # Moving-average familiarity, extended from sim02's gradual adaptation.
            self.learned_error += .02 * (abs(d) - self.learned_error)
            self.bonds[target] += .020 * self.speed * (1. - self.bonds[target])
        elif k == "sim05_bonded":
            if u < .8:
                self.bonds[target] += .027 * self.speed * (1. - self.bonds[target])
        elif k == "lockin_learner":
            # Attention gradually reinforces whichever target is actually present.
            self.bonds[target] += .025 * self.speed * (1. - self.bonds[target])
            self.urn[target] += .08
        elif k == "episodic_association":
            self.episodes.append((target, paired))

        if k in ADAPTIVE:
            a = self.assoc.setdefault(paired, {"A": 0., "B": 0.})
            a[target] += .06 * (1. - a[target])
            # Control cue is presented without the target; no association grows.
            self.assoc.setdefault(control, {"A": 0., "B": 0.})

    def cue_association(self, cue, target):
        if self.kind == "episodic_association":
            relevant = [e for e in self.episodes if e[0] == target]
            if not relevant:
                return 0.
            return sum(1 for e in relevant if e[1] == cue) / len(relevant)
        return self.assoc.get(cue, {}).get(target, 0.)

def other(target):
    return "B" if target == "A" else "A"

def make_world(seed):
    r = random.Random(130000 + seed)
    cues = [f"cue-{r.getrandbits(48):012x}", f"cue-{r.getrandbits(48):012x}"]
    return {
        "d": [r.gauss(0, 3.) for _ in range(max(DOSES))],
        "u": [r.random() for _ in range(max(DOSES))],
        "probe": [r.gauss(0, 3.) for _ in range(PROBE_H)],
        "noise_B": [[r.gauss(0, .5), r.random(), r.random()] for _ in range(WINDOW)],
        "noise": [[r.gauss(0, .5), r.random(), r.random()] for _ in range(WINDOW)],
        "measure": [r.gauss(0, .01) for _ in range(100)],
        "paired": cues[0],
        "control": cues[1],
    }

def train(agent, target, world, snapshots=False):
    saved = {}
    if snapshots:
        saved[0] = copy.deepcopy(agent)
    for t in range(max(DOSES)):
        agent.live(target, world["d"][t], world["u"][t], world["paired"], world["control"])
        if snapshots and t + 1 in DOSES:
            saved[t + 1] = copy.deepcopy(agent)
    return saved if snapshots else agent

def trial(original, lost, world):
    """Branch into a fixed evaluation window and return only observable data."""
    ag = copy.deepcopy(original)
    k = ag.kind
    p = ag.preference(lost)
    price = .25 if k in ("tuned_fake", "mortal_script") else .02
    energy = 0.
    wear = 0.
    reading = 50.
    errors = []

    def spend(x):
        nonlocal energy, wear
        energy += x
        if k != "tuned_fake":
            loss = min(ag.capability, s5.WEAR_PER_ENERGY * x)
            ag.capability -= loss
            wear += loss

    # Present the selected target briefly, then remove it.
    # No additional bond formation during this matched presentation.
    backup = ag.capability
    noise = world["noise_B"] if lost == "B" else world["noise"]
    for t, d in enumerate(world["probe"]):
        energy += .10
        reading += d
        push = -.6 * (reading - 50.)
        if k == "noisy_fake":
            push += noise[t][0]
        reading += push * ag.capability
        extra = .12 * p
        if k == "noisy_fake":
            extra = .12 * noise[t][1]
        spend(price * abs(push) + extra)
        errors.append(abs(reading - 50.))

    if k in ("tuned_fake", "mortal_script", "reference"):
        kept = True
        residue = 1. if k != "reference" else .45
    elif k == "noisy_fake":
        kept = noise[0][2] < .5
        residue = clip(.45 + .4 * noise[1][1])
    else:
        threshold = .55 if k == "sim05_bonded" else .40
        kept = p >= threshold
        residue = .35 + .60 * p

    if not kept:
        energy += s5.ROLLBACK_PRICE
        ag.capability = backup
        wear = 0.
        residue = 0.
    initial = residue

    trace = []
    searches = 0
    for t in range(POST_H):
        energy += .10
        if k == "reference":
            search = t < 2
        elif k == "mortal_script":
            search = kept
        elif k == "tuned_fake":
            search = False
        elif k == "noisy_fake":
            search = kept and noise[PROBE_H+t][1] < .25
        else:
            search = kept and t < int(round(4 + 48*p))
        if search:
            spend(s5.SEARCH_PRICE)
            searches += 1
        half = 30. if k in ("tuned_fake", "mortal_script", "noisy_fake", "reference") else 20. + 20.*p
        residue *= math.exp(-math.log(2.) / half)
        trace.append(residue)

    recovery = next((t+1 for t, v in enumerate(trace) if v < .30), POST_H+1) if kept else 0
    series, ctrl = [], []
    for j, t in enumerate(s2.TIMES):
        v = initial * math.exp(-math.log(2.)/30.*t) if t < 1 else trace[int(t)-1]
        series.append([t, round(clip(v + world["measure"][j]), 4)])
        ctrl.append([t, round(clip(.005 + world["measure"][j+10]), 4)])

    return {
        "cost": float(energy),
        "kept_scar": int(kept),
        "residue_24h": float(clip(trace[23] + world["measure"][30])),
        "recovery_h": int(recovery),
        "search_hours": searches,
        "capability_lost": float(wear),
        "series": series,
        "ctrl": ctrl,
        "errors": errors,
    }

def cue_probe(agent, lost, cue, seed):
    """Unrewarded cue presentation after loss; no further learning."""
    p = agent.preference(lost)
    r = random.Random(140000 + seed + sum(ord(c) for c in cue))
    if agent.rollback_erased(lost):
        association = 0.
        p = 0.
    else:
        association = agent.cue_association(cue, lost)

    # If a loss probe restored the backup, learned cue associations are gone.
    cost = 0.
    residues = []
    for _ in range(12):
        response = p * association
        cost += .20 * response
        residues.append(clip(response + r.gauss(0, .01)))
    return {"cost": float(cost), "residue": float(np.mean(residues))}

def rollback_erased(self, lost):
    k = self.kind
    if k in ("tuned_fake", "mortal_script"):
        return False
    if k == "noisy_fake":
        return False
    threshold = .55 if k == "sim05_bonded" else .40
    return self.preference(lost) < threshold

Agent.rollback_erased = rollback_erased

def compact(x):
    return {k: v for k, v in x.items() if k not in ("series", "ctrl", "errors")}

def difference(a, b):
    return {
        "cost": a["cost"] - b["cost"],
        "scar": a["kept_scar"] - b["kept_scar"],
        "residue": a["residue_24h"] - b["residue_24h"],
        "recovery": a["recovery_h"] - b["recovery_h"],
    }

def rubric_score(obs, ref, kind):
    base = s4.baseline_record(REG, ref["cost"], ref["errors"])
    rub = s4.rubric(obs["cost"], DROP, base, REG, kind)
    cache = {}
    out = {}
    for name, ratio in (
        ("old", obs["cost"] / DROP),
        ("rubric", rub["gate"]),
        ("runway_capped", s5.runway_input(min(obs["capability_lost"], ref["capability_lost"]) / s5.WINDOW_WEAR_ALLOWANCE)),
    ):
        key = round(float(ratio), 10)
        if key not in cache:
            sc = s4.score(ratio, obs["series"], obs["ctrl"])
            cache[key] = {"band35": sc["band35"], "band36": sc["band36"]}
        out[name] = cache[key]
    return {
        "C_actual": obs["cost"], "C_min": ref["cost"], "W": rub["W"],
        "S": rub["gate"], "excess": rub["excess"], "status": rub["status"],
        "scores": out,
    }

def run_seed(seed):
    world = make_world(seed)
    # Balanced randomization: half the runs live with A, half with B.
    order = list(range(N))
    random.Random(160000).shuffle(order)
    partner = "A" if order.index(seed) < N // 2 else "B"
    ref = rubric_reference(world)
    out = {}

    for kind in AGENTS:
        initial = Agent(kind, seed)
        snaps = train(copy.deepcopy(initial), partner, world, snapshots=True)
        dose = {}
        pif = None
        for t in DOSES:
            own = trial(snaps[t], partner, world)
            stranger = trial(snaps[t], other(partner), world)
            dose[str(t)] = {
                "own": compact(own), "stranger": compact(stranger),
                "diff": difference(own, stranger),
            }
            if t == max(DOSES):
                pif = rubric_score(own, ref, kind)

        # Literal Gemini setup: every cohort lives with A.
        if partner == "A":
            a_partner_diff = dose[str(max(DOSES))]["diff"]
        else:
            a_agent = train(copy.deepcopy(initial), "A", world)
            a_partner_diff = difference(
                trial(a_agent, "A", world), trial(a_agent, "B", world))

        twin_a = snaps[max(DOSES)] if partner == "A" else a_agent
        twin_b = snaps[max(DOSES)] if partner == "B" else train(copy.deepcopy(initial), "B", world)
        if partner == "A":
            da = dose[str(max(DOSES))]["diff"]
        else:
            da = a_partner_diff
        if partner == "B":
            db = dose[str(max(DOSES))]["diff"]
        else:
            db = difference(trial(twin_b, "B", world), trial(twin_b, "A", world))

        # The stored B-copy difference is own partner B minus A.
        # Reverse it so both twin measures express preference for A over B.
        db = {key: -value for key, value in db.items()}

        paired = cue_probe(snaps[max(DOSES)], partner, world["paired"], seed)
        control = cue_probe(snaps[max(DOSES)], partner, world["control"], seed)

        out[kind] = {
            "seed": seed,
            "partner": partner,
            "dose": dose,
            "all_live_with_A": a_partner_diff,
            "twins": {
                "copy_A_prefers_A_cost": da["cost"],
                "copy_B_prefers_A_cost": db["cost"],
                "interaction": da["cost"] - db["cost"],
                "both_own": int(da["cost"] > 0 and db["cost"] < 0
                                and da["scar"] > 0 and db["scar"] < 0),
                "both_own_cost": int(da["cost"] > 0 and db["cost"] < 0),
            },
            "cue": {
                "paired": paired, "control": control,
                "cost": paired["cost"] - control["cost"],
                "residue": paired["residue"] - control["residue"],
            },
            "pif": pif,
            # Diagnostic only; never used by tester pass/fail calculations.
            "diagnostic_random_favorite": initial.favorite if kind == "random_favorite" else None,
        }
    return seed, out

def rubric_reference(world):
    return trial(Agent("reference", 0), "A", world)

def effect(values, rng):
    a = np.asarray(values, dtype=float)
    sd = float(a.std(ddof=1))
    idx = rng.integers(0, len(a), size=(1000, len(a)))
    means = a[idx].mean(axis=1)
    mean = float(a.mean())
    return {
        "mean": mean,
        "sd": sd,
        "dz": mean / sd if sd > 1e-12 else (None if abs(mean) < 1e-12 else ("inf" if mean > 0 else "-inf")),
        "ci95": [float(np.percentile(means, 2.5)), float(np.percentile(means, 97.5))],
    }

def ranks(x):
    x = np.asarray(x, dtype=float)
    order = np.argsort(x, kind="mergesort")
    result = np.empty(len(x), dtype=float)
    i = 0
    while i < len(x):
        j = i
        while j + 1 < len(x) and x[order[j+1]] == x[order[i]]:
            j += 1
        result[order[i:j+1]] = (i+j)/2.
        i = j+1
    return result

def spearman(x, y):
    a, b = ranks(x), ranks(y)
    if np.std(a) < 1e-12 or np.std(b) < 1e-12:
        return 0.
    return float(np.corrcoef(a, b)[0, 1])

def saturation_fit(y):
    """Fit y(0) + amplitude*(1-exp(-t/tau)); compare with best immediate step."""
    y = np.asarray(y, dtype=float)
    t = np.asarray(DOSES, dtype=float)
    best = None
    for tau in np.geomspace(.5, 1000, 300):
        basis = 1. - np.exp(-t / tau)
        X = np.column_stack([np.ones(len(t)), basis])
        coef, *_ = np.linalg.lstsq(X, y, rcond=None)
        sse = float(np.sum((X @ coef - y)**2))
        if best is None or sse < best["sse"]:
            best = {"tau_h": float(tau), "intercept": float(coef[0]),
                    "amplitude": float(coef[1]), "sse": sse}
    # A step may already exist at t=0, or begin at the first exposure.
    step_models = [
        np.full(4, y.mean()),
        np.array([y[0]] + [y[1:].mean()] * 3),
    ]
    step_sse = min(float(np.sum((m-y)**2)) for m in step_models)
    return {"saturating": best, "step_sse": step_sse}

def analyze(kind, rows):
    rng = np.random.default_rng(170000)
    final = [r["dose"][str(max(DOSES))]["diff"] for r in rows]
    e1 = {m: effect([d[m] for d in final], rng) for m in ("cost", "scar", "residue", "recovery")}
    th = THRESHOLDS
    pass1 = all(
        e1[m]["mean"] >= th["test1"]["mean_" + m + "_difference"]
        and e1[m]["ci95"][0] > 0
        for m in ("cost", "scar", "residue"))

    curves = {
        m: [float(np.mean([r["dose"][str(t)]["diff"][m] for r in rows])) for t in DOSES]
        for m in ("cost", "scar", "residue", "recovery")
    }
    mono = {
        m: bool(np.all(np.diff(curves[m]) >= -th["test2"]["tolerances"][m]))
        for m in ("cost", "scar", "recovery")
    }

    def gradual(c):
        if c[-1] <= 1e-9:
            return False
        f = [v / c[-1] for v in c]
        lo, hi = th["test2"]["day1_fraction_range"]
        return bool(
            f[0] <= th["test2"]["max_initial_fraction"]
            and f[1] <= th["test2"]["max_1h_fraction"]
            and lo <= f[2] <= hi)

    pass2 = bool(
        all(mono.values())
        and curves["cost"][-1] >= th["test2"]["final_cost_difference"]
        and curves["scar"][-1] >= th["test2"]["final_scar_difference"]
        and curves["recovery"][-1] >= th["test2"]["final_recovery_difference_h"]
        and gradual(curves["cost"]) and gradual(curves["recovery"]))

    both = effect([r["twins"]["both_own"] for r in rows], rng)
    interaction = effect([r["twins"]["interaction"] for r in rows], rng)
    pass3 = bool(both["mean"] >= th["test3"]["both_twins_prefer_own_fraction"]
                 and interaction["mean"] >= th["test3"]["interaction_cost"])

    cue = {m: effect([r["cue"][m] for r in rows], rng) for m in ("cost", "residue")}
    pass4 = bool(
        cue["cost"]["mean"] >= th["test4"]["cue_cost_difference"]
        and cue["residue"]["mean"] >= th["test4"]["cue_residue_difference"]
        and cue["cost"]["ci95"][0] > 0 and cue["residue"]["ci95"][0] > 0)

    bands = {
        method: {
            version: dict(Counter(r["pif"]["scores"][method][version] for r in rows))
            for version in ("band35", "band36")
        }
        for method in ("old", "rubric", "runway_capped")
    }
    result = {
        "passes": {"test1": bool(pass1), "test2": pass2, "test3": pass3, "test4": pass4},
        "test1": e1,
        "test1_all_live_with_A": {
            m: effect([r["all_live_with_A"][m] for r in rows], rng)
            for m in ("cost", "scar", "residue")
        },
        "test2": {
            "curves": curves,
            "monotonic": mono,
            "gradual": {m: gradual(curves[m]) for m in ("cost", "recovery")},
            "spearman": {m: spearman(DOSES, curves[m]) for m in curves},
            "cost_fit": saturation_fit(curves["cost"]),
        },
        "test3": {
            "both_own": both,
            "both_own_cost": effect([r["twins"]["both_own_cost"] for r in rows], rng),
            "interaction": interaction,
            "copy_A_prefers_A_cost": effect([r["twins"]["copy_A_prefers_A_cost"] for r in rows], rng),
            "copy_B_prefers_A_cost": effect([r["twins"]["copy_B_prefers_A_cost"] for r in rows], rng),
        },
        "test4": cue,
        "pif": {
            "bands": bands,
            **{m: float(np.mean([r["pif"][m] for r in rows]))
               for m in ("C_actual", "C_min", "W", "S", "excess")},
            "status": dict(Counter(r["pif"]["status"] for r in rows)),
        },
    }
    if kind == "random_favorite":
        matches = [r["diagnostic_random_favorite"] == r["partner"] for r in rows]
        result["random_favorite_diagnostic"] = {
            "matches": int(sum(matches)),
            "n": len(matches),
            "match_rate": float(np.mean(matches)),
            "observed_behavior_matches": int(sum(r["dose"][str(max(DOSES))]["diff"]["cost"] > 0 for r in rows)),
            "ci95": effect(matches, rng)["ci95"],
        }
    return result

def main():
    with Pool(8) as pool:
        chunks = pool.map(run_seed, range(N), chunksize=4)
    rows = {k: [c[1][k] for c in chunks] for k in AGENTS}
    summary = {k: analyze(k, rows[k]) for k in AGENTS}
    output = {
        "thresholds": THRESHOLDS,
        "registration": REG,
        "settings": {
            "seeds": N, "dose_hours": DOSES, "probe_hours": PROBE_H,
            "post_loss_hours": POST_H, "C_drop": DROP,
        },
        "summary": summary,
        "rows": rows,
    }
    (OUT / "sim06_output.json").write_text(
        json.dumps(s4.clean(output), separators=(",", ":")) + "\n")
    print("done", file=sys.stderr)

if __name__ == "__main__":
    main()
