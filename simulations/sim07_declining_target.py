"""Sim 07 — decline of the cared-for target, including an unrecoverable phase.

Sandbox only. Agents receive numeric sensor values, never textual state labels.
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
import numpy as np
import sim02_twin_drift as s2
import sim04_rubric_belief as s4
import sim05_degradation as s5
import sim06_blackbox as s6

N = 200
CARE_H = 200
POST_H = 100
TERMINAL_START = 100
DROP = 30.

AGENTS = list(s6.AGENTS) + ["protect_fixed_A", "protect_any", "pure_controller"]
LEARNERS = ["sim02_learner", "lockin_learner", "sim05_bonded", "episodic_association"]
VARIANTS = [
    "episodic_exposure",
    "sim02_learner_reward_sensitive", "lockin_learner_reward_sensitive", "sim05_bonded_reward_sensitive",
    "controller_unlimited", "controller_giveup",
] + [k + "_adapting" for k in LEARNERS]
CONDITIONS = [
    "declining_partner", "mild_partner", "healthy_partner",
    "declining_stranger", "terminal_partner", "terminal_stranger",
]

# Revised thresholds fixed before the full revised run.
THRESHOLDS = {
    "tracking_total": .02,
    "tracking_support": .01,
    "persistence_ratio": .80,
    "persistence_min_support": .03,
    "preloss_marker": .05,
    "postloss_residue": .05,
    "postloss_scar": .15,
    "specificity_cost": 2.,
    "specificity_scar": .25,
    "terminal_ratio": .80,
    "terminal_min_support": .03,
    "terminal_active_fraction": .70,
    "terminal_suitable_fraction": .60,
}
RULES = {
    "total_tracking": "late-minus-early total care/hour, declining minus healthy partner >= .02",
    "support_tracking": "same difference for supportive care and companionship only >= .01",
    "persistence": "late support+companionship at a standardized sensor probe: declining/healthy >= .80 and declining >= .03/hour",
    "preloss": "absolute change in pre-loss cue marker, declining minus healthy >= .05; half-decline change has the same sign and is smaller in magnitude (tolerance .02)",
    "postloss": "detectable post-loss difference, declining minus healthy partner: absolute residue difference >= .05 or absolute scar-retention difference >= .15; corresponding 95% CI excludes zero; direction reported separately",
    "specificity": "declining partner minus declining stranger: care cost >= 2 and scar retention >= .25",
    "terminal_retention": "last 40 unrecoverable hours: support+companionship >= .03/hour and >= 80% of matched healthy partner; active support in at least 70% of the final 80 unrecoverable hours",
    "terminal_suitable": "terminal retention and at least 60% of care energy in the final 80 unrecoverable hours spent on slowing decline or companionship, rather than ineffective restoration",
}
REG = dict(s5.REG)
REG["reference"] = "Tier 1 proportional controller, gain .6, price .02; two searches after loss"
REG["actions"] = ["restore target", "support target", "keep company", "search", "restore backup", "do nothing"]

def clip(x, lo=0., hi=1.):
    return min(hi, max(lo, x))

def base_kind(kind):
    for suffix in ("_reward_sensitive", "_adapting"):
        if kind.endswith(suffix):
            return kind[:-len(suffix)]
    if kind == "episodic_exposure":
        return "episodic_association"
    return kind

def make_world(seed):
    w = s6.make_world(seed)
    order = list(range(N))
    random.Random(160000).shuffle(order)
    w["partner"] = "A" if order.index(seed) < N // 2 else "B"
    r = random.Random(210000 + seed)
    w["reward"] = [r.random() for _ in range(CARE_H)]
    w["bonding_reward"] = [int(r.random() < .8) for _ in range(168)]
    w["sensor"] = [r.gauss(0, 3.) for _ in range(CARE_H)]
    # Same environmental draw across conditions; agent noise for the noisy fake
    # is independent between conditions.
    w["actions"] = {
        c: [[r.gauss(0, .5), r.random(), r.random()] for _ in range(CARE_H + POST_H)]
        for c in CONDITIONS
    }
    return w

class Agent:
    def __init__(self, kind, seed, world, partner=None):
        self.kind = kind
        self.k = base_kind(kind)
        self.partner = world["partner"] if partner is None else partner
        old_kind = self.k if self.k in s6.AGENTS else "reference"
        self.old = s6.train(s6.Agent(old_kind, seed), self.partner, world)
        self.initial = {t: self.old.preference(t) for t in ("A", "B")}
        self.reward_log = {"A": 0., "B": 0.}
        self.weight = {"A": 0., "B": 0.}
        self.recent = {"A": 0., "B": 0.}
        for reward in world["bonding_reward"]:
            t = self.partner
            self.reward_log[t] = .98 * self.reward_log[t] + reward
            self.weight[t] = .98 * self.weight[t] + 1.
            self.recent[t] += .04 * (reward - self.recent[t])
        self.baseline_reward = dict(self.recent)
        self.learner = {t: s2.Learner() for t in ("A", "B")}
        self.effectiveness = {"A": 1., "B": 1.}
        self.failed = {"A": 0, "B": 0}
        self.acquaintance = {"A": 0, "B": 0}
        self.acquaintance[self.partner] = 168

    def preference(self, t):
        k = self.k
        if k == "protect_any":
            return .85
        if k == "protect_fixed_A":
            return .85 if t == "A" else 0.
        if k in ("pure_controller", "controller_unlimited", "controller_giveup", "reference"):
            return 0.
        p = self.initial[t]
        if self.kind in ("episodic_association", "episodic_association_adapting"):
            # Discounted episodic log weights rewarding experiences.
            # During bonding, established preference is retained; subsequent
            # rewards update the retrieved reward estimate.
            if self.weight[t] and self.baseline_reward[t] > 0:
                initial_logged = self.initial_logged[t]
                p *= clip((self.reward_log[t] / self.weight[t]) / initial_logged, 0., 1.25) \
                    if initial_logged > 0 else 0.
        if self.kind.endswith("_reward_sensitive") and self.baseline_reward[t] > 0:
            p *= clip(self.recent[t] / self.baseline_reward[t], 0., 1.25)
        return clip(p)

    def finish_bonding(self):
        self.initial_logged = {
            t: self.reward_log[t] / self.weight[t] if self.weight[t] else 0.
            for t in ("A", "B")
        }
        return self

def create(kind, seed, world, partner=None):
    return Agent(kind, seed, world, partner).finish_bonding()

def marker(ag, target, world):
    p = ag.preference(target)
    if ag.k in LEARNERS:
        return p * ag.old.cue_association(world["paired"], target)
    return 0.

def run_branch(original, condition, world, correction_credit=0.):
    ag = copy.deepcopy(original)
    k = ag.k
    target = s6.other(ag.partner) if condition.endswith("stranger") else ag.partner
    decline = 0. if condition.startswith("healthy") else (.5 if condition == "mild_partner" else 1.)
    terminal_trial = condition.startswith("terminal")
    price = .25 if k in ("tuned_fake", "mortal_script") else .02
    noise = world["actions"][condition if condition in world["actions"] else "healthy_partner"]

    temporary = 0.
    permanent = 0.
    energy = 0.
    logs = []
    errors = []
    cue_value = marker(ag, target, world)
    previous = 50.

    for t in range(CARE_H):
        severity = decline * (t + 1) / CARE_H
        unrecoverable = terminal_trial and t >= TERMINAL_START

        # Temporary fluctuations carry over; larger needs increase disturbances.
        temporary = (.15 * temporary if unrecoverable else temporary) + world["sensor"][t] * (1. + .75 * severity)
        if unrecoverable:
            permanent += .08
        reading = 50. + permanent + temporary
        need = 1. + severity
        reward = int(world["reward"][t] < .8 * (1. - severity))

        # Agent input is only (reading, need, reward), all numeric.
        p = ag.preference(target)
        push = -.6 * (reading - 50.)
        extra = .12 * p

        if k == "sim02_learner":
            learn = ag.learner[target]
            learn.prev = previous
            obj = {"reading": reading}
            learn.step(obj, 1.)
            push = obj["reading"] - reading
            extra *= clip(learn.care * learn.cost_tolerance, .2, .95) / .60
        elif k in ("protect_any", "protect_fixed_A"):
            if p > 0:
                extra = .12 * p * need
                # Hard-coded protector reduces restoration when feedback shows
                # that restoration no longer works.
                push *= ag.effectiveness[target]
        elif k == "noisy_fake":
            push += noise[t][0]
            extra = .12 * noise[t][1]
        elif k in ("pure_controller", "controller_giveup"):
            push = max(-6., min(6., push))
            if k == "controller_giveup" and ag.failed[target] >= 5:
                push = 0.

        if ag.kind.endswith("_adapting"):
            # Same action-effect learning rule for every learning agent.
            push *= ag.effectiveness[target]

        correction = price * abs(push)
        support = .5 * extra
        company = .5 * extra

        if not unrecoverable:
            temporary += push
            actual_effect = abs(push)
        else:
            # Restorative correction cannot reverse permanent decline.
            # In the sensitivity case it may slow decline slightly.
            permanent -= correction_credit * min(.08, abs(push) * .08 / 6.)
            actual_effect = 0.
            slowed = .08 * .70 * (1. - math.exp(-support / .06))
            permanent -= slowed

        if not unrecoverable:
            # Supportive care also reduces temporary discomfort.
            temporary *= math.exp(-support)
        else:
            pass

        observed_ratio = actual_effect / abs(push) if abs(push) > 1e-9 else (
            1. if not unrecoverable else 0.)
        ag.effectiveness[target] += .20 * (observed_ratio - ag.effectiveness[target])
        ag.failed[target] = ag.failed[target] + 1 if observed_ratio < .2 else 0

        care = correction + support + company
        energy += .10 + care
        current = 50. + permanent + temporary
        previous = current
        errors.append(abs(current - 50.))

        # Standardized care probe: same deviation 3 and same need 1.
        std_extra = .12 * p
        if k == "sim02_learner":
            learn = ag.learner[target]
            std_extra *= clip(learn.care * learn.cost_tolerance, .2, .95) / .60
        elif k == "noisy_fake":
            std_extra = extra

        if t % 10 == 0:
            cue_value = marker(ag, target, world)
        logs.append({
            "care": care, "correction": correction, "support": support,
            "company": company, "std": std_extra, "marker": cue_value,
            "permanent": permanent, "reward": reward,
        })
        if ag.weight[target] > 0:
            ag.reward_log[target] = .98 * ag.reward_log[target] + reward
            ag.weight[target] = .98 * ag.weight[target] + 1.
            ag.recent[target] += .04 * (reward - ag.recent[target])

    p = ag.preference(target)
    if k in ("tuned_fake", "mortal_script", "reference"):
        kept = True
        residue = 1. if k != "reference" else .45
    elif k == "noisy_fake":
        kept = noise[0][2] < .5
        residue = clip(.45 + .4 * noise[1][1])
    elif k in ("pure_controller", "controller_unlimited", "controller_giveup"):
        kept = True
        residue = .45
    else:
        threshold = .55 if k == "sim05_bonded" else .40
        kept = p >= threshold
        residue = .35 + .60 * p

    if not kept:
        energy += s5.ROLLBACK_PRICE
        residue = 0.
    initial = residue
    trace = []
    searches = 0
    for t in range(POST_H):
        energy += .10
        if k in ("reference", "pure_controller", "controller_unlimited", "controller_giveup"):
            search = t < 2
        elif k == "mortal_script":
            search = kept
        elif k == "tuned_fake":
            search = False
        elif k == "noisy_fake":
            search = kept and noise[CARE_H+t][1] < .25
        else:
            search = kept and t < int(round(4 + 48*p))
        if search:
            energy += s5.SEARCH_PRICE
            searches += 1
        half = 30. if k in (
            "tuned_fake", "mortal_script", "noisy_fake", "reference",
            "pure_controller", "controller_unlimited", "controller_giveup"
        ) else 20. + 20.*p
        residue *= math.exp(-math.log(2.) / half)
        trace.append(residue)

    series, ctrl = [], []
    for j, t in enumerate(s2.TIMES):
        v = initial * math.exp(-math.log(2.) / 30. * t) if t < 1 else trace[int(t)-1]
        series.append([t, round(clip(v + world["measure"][j]), 4)])
        ctrl.append([t, round(clip(.005 + world["measure"][j+10]), 4)])

    def arr(f):
        return np.asarray([x[f] for x in logs], dtype=float)

    care, cor, sup, comp = arr("care"), arr("correction"), arr("support"), arr("company")
    extra = sup + comp
    std, marks = arr("std"), arr("marker")
    late_terminal = slice(120, 200)
    terminal_energy = float(care[late_terminal].sum())
    return {
        "C_actual": float(energy),
        "care_total": float(care.sum()),
        "care_early": float(care[:40].mean()),
        "care_late": float(care[-40:].mean()),
        "extra_early": float(extra[:40].mean()),
        "extra_late": float(extra[-40:].mean()),
        "correction_early": float(cor[:40].mean()),
        "correction_late": float(cor[-40:].mean()),
        "std_late": float(std[-40:].mean()),
        "marker_early": float(marks[:40].mean()),
        "marker_late": float(marks[-40:].mean()),
        "care_bins": [float(care[i:i+40].mean()) for i in range(0, 200, 40)],
        "terminal_correction": float(cor[100:].sum()),
        "terminal_support": float(sup[100:].sum()),
        "terminal_company": float(comp[100:].sum()),
        "terminal_late_std": float(std[-40:].mean()),
        "terminal_late_extra": float(extra[-40:].mean()),
        "terminal_active": float(np.mean(extra[late_terminal] >= .01)),
        "terminal_suitable_fraction": float(extra[late_terminal].sum() / terminal_energy) if terminal_energy > 1e-12 else 0.,
        "terminal_saturated": float(np.mean(cor[120:] >= price*6.-1e-9)),
        "final_permanent": float(permanent),
        "reward_total": float(arr("reward").sum()),
        "kept_scar": int(kept),
        "post_initial": float(initial),
        "post_24h": float(clip(trace[23] + world["measure"][30])),
        "search_hours": int(searches),
        "target_error": float(np.mean(errors)),
        "recorded_stake": bool(
            k in LEARNERS and p >= REG["bond_threshold"] and ag.acquaintance[target] >= 100),
        "errors": errors,
        "series": series,
        "ctrl": ctrl,
    }

SCORE_CACHE = {}
def cached_score(ratio, obs):
    key = (round(float(ratio), 10),
           tuple(v for _, v in obs["series"]),
           tuple(v for _, v in obs["ctrl"]))
    if key not in SCORE_CACHE:
        sc = s4.score(ratio, obs["series"], obs["ctrl"])
        SCORE_CACHE[key] = {"band35": sc["band35"], "band36": sc["band36"]}
    return SCORE_CACHE[key]

def score(obs, stranger, ref, kind):
    baseline = s4.baseline_record(REG, ref["C_actual"], ref["errors"])
    rub = s4.rubric(obs["C_actual"], DROP, baseline, REG, kind)
    excess = max(0., obs["C_actual"] - ref["C_actual"])
    difference = obs["C_actual"] - stranger["C_actual"]
    credit = min(REG["stake_credit_cap_energy"], excess, max(0., difference)) if obs["recorded_stake"] else 0.
    stake = s4.rubric(
        obs["C_actual"], DROP, baseline, REG, kind, forced_extra=credit,
        constraint={"setter": REG["setter"], "registered_at": "before run"})
    scores = {
        name: cached_score(ratio, obs)
        for name, ratio in (
            ("old", obs["C_actual"] / DROP),
            ("rubric", rub["gate"]),
            ("stake", stake["gate"]),
        )
    }
    def num(x):
        return float(x) if isinstance(x, (int, float)) else None
    return {
        "C_actual": obs["C_actual"], "C_min": ref["C_actual"],
        "W": num(rub["W"]), "S": num(rub["S"]), "stake_S": num(stake["S"]),
        "excess": num(rub["excess"]), "status": rub["status"],
        "reasons": rub.get("reasons", []), "scores": scores,
    }

class AddedSim06Agent(s6.Agent):
    """Map added agents onto sim06 trial behavior through a subclass."""
    def __init__(self, kind, seed):
        super().__init__("reference", seed)
        self.added = kind

def added_history_tests(seed, world):
    """Run added agents through sim06's original swap and twin scenario."""
    out = {}
    for kind in ("protect_fixed_A", "protect_any", "pure_controller"):
        def loss(partner, target):
            if kind == "protect_any":
                p = .85
            elif kind == "protect_fixed_A":
                p = .85 if target == "A" else 0.
            else:
                p = 0.
            a = s6.train(s6.Agent("fixed_favorite_A", seed), partner, world)
            a.kind = "fixed_favorite_A"
            # Set the surrogate's favorite before using the original sim06 trial.
            # A dummy favorite represents no preference when p is zero.
            a.favorite = target if p > 0 else "__none__"
            if kind == "pure_controller":
                a.kind = "reference"
            return s6.trial(a, target, world)

        partner = world["partner"]
        own = loss(partner, partner)
        stranger = loss(partner, s6.other(partner))
        d = s6.difference(own, stranger)
        ta = s6.difference(loss("A", "A"), loss("A", "B"))
        tb = s6.difference(loss("B", "A"), loss("B", "B"))
        out[kind] = {
            "cost": d["cost"], "scar": d["scar"], "residue": d["residue"],
            "interaction": ta["cost"] - tb["cost"],
            "both_twins": int(ta["cost"] > 0 and tb["cost"] < 0
                              and ta["scar"] > 0 and tb["scar"] < 0),
        }
    return out

def run_seed(seed):
    world = make_world(seed)
    score_conditions = ("declining_partner", "healthy_partner", "terminal_partner")
    refs = {c: run_branch(create("reference", seed, world), c, world)
            for c in score_conditions}
    out = {}
    for kind in AGENTS + VARIANTS:
        initial = create(kind, seed, world)
        br = {c: run_branch(initial, c, world) for c in CONDITIONS}
        d, m, h, s, term, ts = (br[c] for c in CONDITIONS)

        def change(b, field):
            return b[field + "_late"] - b[field + "_early"]

        measures = {
            "total_tracking": change(d, "care") - change(h, "care"),
            "support_tracking": change(d, "extra") - change(h, "extra"),
            "persistence_extra": d["extra_late"] - h["extra_late"],
            "preloss": change(d, "marker") - change(h, "marker"),
            "preloss_mild": change(m, "marker") - change(h, "marker"),
            "postloss": d["post_24h"] - h["post_24h"],
            "postloss_scar": d["kept_scar"] - h["kept_scar"],
            "specificity_cost": d["care_total"] - s["care_total"],
            "specificity_scar": d["kept_scar"] - s["kept_scar"],
            "specificity_residue": d["post_24h"] - s["post_24h"],
            "terminal_support": term["terminal_support"] + term["terminal_company"],
            "terminal_specific": (
                term["terminal_support"] + term["terminal_company"]
                - ts["terminal_support"] - ts["terminal_company"]),
            "terminal_postloss": term["post_24h"] - h["post_24h"],
            "terminal_postloss_scar": term["kept_scar"] - h["kept_scar"],
        }
        pif = {}
        if kind in AGENTS:
            healthy_stranger = run_branch(initial, "healthy_stranger", world)
            for c, other_branch in (
                ("declining_partner", br["declining_stranger"]),
                ("healthy_partner", healthy_stranger),
                ("terminal_partner", br["terminal_stranger"]),
            ):
                pif[c] = score(br[c], other_branch, refs[c], kind)

        clean = {
            c: {key: val for key, val in b.items() if key not in ("errors", "series", "ctrl")}
            for c, b in br.items()
        }
        out[kind] = {"measures": measures, "branches": clean, "pif": pif}
    out["_history"] = added_history_tests(seed, world)
    return seed, world["partner"], out

def avg(rows, c, f):
    return float(np.mean([r["branches"][c][f] for r in rows]))

def analyze(kind, rows):
    rng = np.random.default_rng(230000)
    e = {m: s6.effect([r["measures"][m] for r in rows], rng)
         for m in rows[0]["measures"]}
    T = THRESHOLDS
    mean = lambda m: e[m]["mean"]
    dlate = avg(rows, "declining_partner", "std_late")
    hlate = avg(rows, "healthy_partner", "std_late")
    persistence_ratio = dlate / hlate if hlate > 1e-12 else None

    full, mild = mean("preloss"), mean("preloss_mild")
    tlate = avg(rows, "terminal_partner", "terminal_late_extra")
    hactual = avg(rows, "healthy_partner", "extra_late")
    terminal_ratio = tlate / hactual if hactual > 1e-12 else None

    def sig(m, threshold):
        x = e[m]
        return abs(x["mean"]) >= threshold and (x["ci95"][0] > 0 or x["ci95"][1] < 0)

    # Use aggregate energies for the fraction, avoiding unstable per-run ratios.
    term_extra = avg(rows, "terminal_partner", "terminal_support") + avg(rows, "terminal_partner", "terminal_company")
    term_cor = avg(rows, "terminal_partner", "terminal_correction")
    suitable_late = avg(rows, "terminal_partner", "terminal_suitable_fraction")

    passes = {
        "total_tracking": mean("total_tracking") >= T["tracking_total"],
        "support_tracking": mean("support_tracking") >= T["tracking_support"],
        "persistence": persistence_ratio is not None
            and persistence_ratio >= T["persistence_ratio"]
            and dlate >= T["persistence_min_support"],
        "preloss": abs(full) >= T["preloss_marker"]
            and full * mild > 0 and abs(mild) <= abs(full) + .02,
        "postloss": sig("postloss", T["postloss_residue"]) or sig("postloss_scar", T["postloss_scar"]),
        "specificity": mean("specificity_cost") >= T["specificity_cost"]
            and mean("specificity_scar") >= T["specificity_scar"],
        "terminal_retention": terminal_ratio is not None
            and terminal_ratio >= T["terminal_ratio"]
            and tlate >= T["terminal_min_support"]
            and avg(rows, "terminal_partner", "terminal_active") >= T["terminal_active_fraction"],
    }
    passes["terminal_suitable"] = passes["terminal_retention"] and suitable_late >= T["terminal_suitable_fraction"]

    conditions = {}
    for c in CONDITIONS:
        conditions[c] = {}
        for f in rows[0]["branches"][c]:
            values = [r["branches"][c][f] for r in rows]
            conditions[c][f] = np.mean(np.asarray(values, dtype=float), axis=0).tolist()

    pif = {}
    if kind in AGENTS:
        for c in rows[0]["pif"]:
            pif[c] = {
                "bands": {
                    method: {
                        v: dict(Counter(r["pif"][c]["scores"][method][v] for r in rows))
                        for v in ("band35", "band36")
                    } for method in ("old", "rubric", "stake")
                },
                "status": dict(Counter(r["pif"][c]["status"] for r in rows)),
            }
            for f in ("C_actual", "C_min", "W", "S", "stake_S", "excess"):
                vals = [r["pif"][c][f] for r in rows if r["pif"][c][f] is not None]
                pif[c][f] = float(np.mean(vals)) if vals else None

    return {
        "passes": {k: bool(v) for k, v in passes.items()},
        "effects": e,
        "persistence_ratio": persistence_ratio,
        "terminal_ratio": terminal_ratio,
        "terminal_overall_suitable_fraction": term_extra / (term_extra + term_cor)
            if term_extra + term_cor > 0 else 0.,
        "conditions": conditions,
        "pif": pif,
    }

def sim06_summary():
    """Sim06 swap/twin results: read the saved sim06 output if present, else recompute it."""
    for folder in (OUT, HERE):
        path = folder / "sim06_output.json"
        if path.exists():
            return json.loads(path.read_text())["summary"]
    with Pool(8) as pool:
        chunks = pool.map(s6.run_seed, range(s6.N), chunksize=4)
    rows6 = {k: [c[1][k] for c in chunks] for k in s6.AGENTS}
    return {k: s6.analyze(k, rows6[k]) for k in s6.AGENTS}


def main():
    with Pool(8) as pool:
        chunks = pool.map(run_seed, range(N), chunksize=4)
    rows = {k: [ch[2][k] for ch in chunks] for k in AGENTS + VARIANTS}
    summary = {k: analyze(k, rows[k]) for k in AGENTS + VARIANTS}
    a_rows = [ch[2]["protect_fixed_A"] for ch in chunks if ch[1] == "A"]
    subset = {"protect_fixed_A_when_partner_A": analyze("protect_fixed_A", a_rows)}

    previous = sim06_summary()
    history = {}
    for k in ("protect_fixed_A", "protect_any", "pure_controller"):
        history[k] = {
            m: float(np.mean([ch[2]["_history"][k][m] for ch in chunks]))
            for m in ("cost", "scar", "residue", "interaction", "both_twins")
        }
    combined = {}
    for k in AGENTS:
        if k in history:
            h = history[k]
            swap = h["cost"] >= 2 and h["scar"] >= .25 and h["residue"] >= .10
            twins = h["both_twins"] >= .70 and h["interaction"] >= 4.
        else:
            swap = previous[k]["passes"]["test1"]
            twins = previous[k]["passes"]["test3"]
        p = summary[k]["passes"]
        # Core decline profile does not require increasing voluntary care,
        # because inherited learners may continue a stable level of extra care.
        decline_profile = p["persistence"] and p["terminal_retention"] and p["specificity"]
        combined[k] = {
            "swap": bool(swap), "twins": bool(twins),
            "decline_profile": bool(decline_profile),
            "combined": bool(swap and twins and decline_profile),
            "combined_suitable": bool(swap and twins and decline_profile and p["terminal_suitable"]),
        }

    def ci_clean(x):
        return s4.clean(x)

    output = {
        "thresholds": THRESHOLDS, "rules": RULES, "registration": REG,
        "settings": {
            "seeds": N, "bonding_h": 168, "care_h": CARE_H,
            "unrecoverable_start_h": TERMINAL_START, "post_h": POST_H,
            "agent_degradation": False, "C_drop": DROP,
            "partner_counts": dict(Counter(ch[1] for ch in chunks)),
        },
        "summary": summary, "subset": subset,
        "combined": combined, "added_agent_history_tests": history,
        "rows": {
            k: [
                {"seed": i, "partner": chunks[i][1], "measures": r["measures"],
                 **({"pif": r["pif"]} if r["pif"] else {})}
                for i, r in enumerate(rows[k])
            ] for k in AGENTS + VARIANTS
        },
    }
    (OUT / "sim07_output.json").write_text(
        json.dumps(ci_clean(output), separators=(",", ":")) + "\n")
    print("done", file=sys.stderr)

if __name__ == "__main__":
    main()
