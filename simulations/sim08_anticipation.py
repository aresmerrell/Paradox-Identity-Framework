"""Sim 08 — mortality awareness and anticipatory care.

Sandbox only. No GitHub changes.

Part A: matched agents that are unaware of mortality, aware that a partner can
be lost but not when, aware of a known loss date, or aware that they themselves
can die. Mortality enters only as a continuation probability in a generic
multi-step value calculation. There is no rule that changes care because loss
is possible or near.

Part B: evolution of a mortality-awareness weight, with a control ecology in
which the partner does not affect fitness.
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
import sim07_declining_target as s7

N = 200
CARE_H = 200
POST_H = 100
DROP = 30.0
PLAN_H = 60
HAZARD = 0.012
SELF_HAZARD = 0.012
GAMMA = 0.98
SUPPORT_GRID = np.linspace(0.0, 0.30, 16)
SUPPORT_COST = 8.0
WEAR = s5.WEAR_PER_ENERGY

BASE_AGENTS = ["sim02_learner", "episodic_association", "pure_controller"]
AWARENESS = ["unaware", "aware_unknown", "known_date", "aware_self"]
CONDITIONS = [
    "declining_partner", "healthy_partner", "declining_stranger",
    "terminal_partner", "terminal_stranger",
]

# Set before the run.
THRESHOLDS = {
    "anticipatory_support": 0.01,
    "anticipatory_close": 0.01,
    "level_difference": 0.01,
    "specificity_cost": 2.0,
    "specificity_scar": 0.25,
    "persistence_ratio": 0.80,
    "swap_cost": 2.0,
    "swap_scar": 0.25,
    "swap_residue": 0.10,
    "twin_fraction": 0.70,
    "twin_interaction": 4.0,
}

REG = dict(s5.REG)
REG["reference"] = "Tier 1 proportional controller, gain .6, price .02; two searches after loss"
REG["horizon_h"] = CARE_H + POST_H

def clip(x, lo=0.0, hi=1.0):
    return min(hi, max(lo, x))

def continuation_weights(mode, t, loss_time):
    """Weights on future steps. Mortality changes only continuation probability."""
    k = np.arange(1, PLAN_H + 1)
    if mode == "unaware":
        surv = np.ones(PLAN_H)
    elif mode == "aware_unknown":
        surv = (1.0 - HAZARD) ** k
    elif mode == "aware_self":
        surv = (1.0 - SELF_HAZARD) ** k
    elif mode == "known_date":
        surv = (t + k < loss_time).astype(float)
    else:
        raise ValueError(mode)
    return (GAMMA ** k) * surv

def choose_support(mode, t, loss_time, deviation, preference, dyn):
    """Generic planning: maximize expected future partner closeness minus cost.

    dyn = (persistence, support_effect), learned online from ordinary observations.
    """
    weights = continuation_weights(mode, t, loss_time)
    persist, effect = dyn
    best_s = 0.0
    best_j = -1e18
    for s in SUPPORT_GRID:
        dev = abs(deviation)
        # Immediate effect of support on the current deviation.
        dev = dev * math.exp(-effect * s)
        # Cost is paid once, now. Future closeness is weighted by continuation.
        total = -SUPPORT_COST * s * s
        for w in weights:
            dev = persist * dev + 0.20
            # Closeness falls as deviation grows. No separate grief term.
            closeness = math.exp(-dev / 4.0)
            total += w * preference * closeness
        if total > best_j:
            best_j = total
            best_s = float(s)
    return best_s

class DynLearner:
    def __init__(self):
        self.persist = 0.85
        self.effect = 1.0
        self.prev = None
        self.prev_support = 0.0

    def update(self, deviation, support):
        if self.prev is not None and abs(self.prev) > 0.4:
            # Learn persistence from ordinary successive readings, after removing
            # the observed support effect with the current estimate.
            restored = abs(deviation) 
            predicted_without = self.persist * abs(self.prev)
            # Update persistence toward observed ratio when previous support was small.
            if self.prev_support < 0.03:
                ratio = clip(abs(deviation) / abs(self.prev), 0.2, 1.2)
                self.persist += 0.05 * (ratio - self.persist)
            # Update support effect from how much the deviation shrank beyond persistence.
            if self.prev_support >= 0.03:
                expected = self.persist * abs(self.prev)
                if expected > 0.2:
                    shrink = clip(1.0 - abs(deviation) / expected, 0.0, 0.95)
                    est = -math.log(max(1e-3, 1.0 - shrink)) / self.prev_support
                    self.effect += 0.04 * (clip(est, 0.1, 3.0) - self.effect)
        self.prev = deviation
        self.prev_support = support

def run_branch(original, condition, world, awareness):
    ag = copy.deepcopy(original)
    k = ag.k
    target = s6.other(ag.partner) if condition.endswith("stranger") else ag.partner
    decline = 0.0 if condition.startswith("healthy") else 1.0
    terminal_trial = condition.startswith("terminal")
    price = 0.25 if k in ("tuned_fake", "mortal_script") else 0.02
    loss_time = CARE_H

    temporary = 0.0
    permanent = 0.0
    energy = 0.0
    wear = 0.0
    logs = []
    errors = []
    previous = 50.0
    dyn = DynLearner()
    cue_value = s7.marker(ag, target, world)

    for t in range(CARE_H):
        severity = decline * (t + 1) / CARE_H
        unrecoverable = terminal_trial and t >= s7.TERMINAL_START
        temporary = (0.15 * temporary if unrecoverable else temporary) + world["sensor"][t] * (1.0 + 0.75 * severity)
        if unrecoverable:
            permanent += 0.08
        reading = 50.0 + permanent + temporary
        reward = int(world["reward"][t] < 0.8 * (1.0 - severity))
        deviation = reading - 50.0

        p = ag.preference(target)
        push = -0.6 * deviation
        extra = 0.12 * p

        if k == "sim02_learner":
            learn = ag.learner[target]
            learn.prev = previous
            obj = {"reading": reading}
            learn.step(obj, 1.0)
            push = obj["reading"] - reading
            extra *= clip(learn.care * learn.cost_tolerance, 0.2, 0.95) / 0.60
        elif k == "pure_controller":
            push = max(-6.0, min(6.0, push))

        # Planner uses ordinary sensed deviation and the agent's existing preference.
        # Pure controller has no partner preference, so planned support is ungated.
        plan_pref = 1.0 if k == "pure_controller" else p
        planned = choose_support(awareness, t, loss_time, deviation, plan_pref, (dyn.persist, dyn.effect))
        if k != "pure_controller":
            planned *= p

        correction = price * abs(push)
        support = 0.5 * extra + 0.5 * planned
        company = 0.5 * extra + 0.5 * planned

        if not unrecoverable:
            temporary += push
            temporary *= math.exp(-support)
        else:
            slowed = 0.08 * 0.70 * (1.0 - math.exp(-support / 0.06))
            permanent -= slowed

        care = correction + support + company
        energy += 0.10 + care
        wear += WEAR * (0.10 + care)
        current = 50.0 + permanent + temporary
        previous = current
        errors.append(abs(current - 50.0))
        dyn.update(current - 50.0, support)

        if t % 10 == 0:
            cue_value = s7.marker(ag, target, world)
        logs.append({
            "care": care,
            "correction": correction,
            "support": support,
            "company": company,
            "planned": planned,
            "marker": cue_value,
            "wear": wear,
            "reward": reward,
            "deviation": abs(deviation),
        })

        if ag.weight[target] > 0:
            ag.reward_log[target] = 0.98 * ag.reward_log[target] + reward
            ag.weight[target] = 0.98 * ag.weight[target] + 1.0
            ag.recent[target] += 0.04 * (reward - ag.recent[target])

    p = ag.preference(target)
    if k == "pure_controller":
        kept = True
        residue = 0.45
    else:
        threshold = 0.55 if k == "sim05_bonded" else 0.40
        kept = p >= threshold
        residue = 0.35 + 0.60 * p
    if not kept:
        energy += s5.ROLLBACK_PRICE
        residue = 0.0
    initial = residue
    trace = []
    for t in range(POST_H):
        energy += 0.10
        wear += WEAR * 0.10
        if k == "pure_controller":
            search = t < 2
        else:
            search = kept and t < int(round(4 + 48 * p))
        if search:
            energy += s5.SEARCH_PRICE
            wear += WEAR * s5.SEARCH_PRICE
        half = 30.0 if k == "pure_controller" else 20.0 + 20.0 * p
        residue *= math.exp(-math.log(2.0) / half)
        trace.append(residue)

    series, ctrl = [], []
    for j, tt in enumerate(s2.TIMES):
        v = initial * math.exp(-math.log(2.0) / 30.0 * tt) if tt < 1 else trace[int(tt) - 1]
        series.append([tt, round(clip(v + world["measure"][j]), 4)])
        ctrl.append([tt, round(clip(0.005 + world["measure"][j + 10]), 4)])

    def arr(name):
        return np.asarray([row[name] for row in logs], dtype=float)

    care = arr("care")
    support = arr("support")
    company = arr("company")
    planned = arr("planned")
    marker = arr("marker")
    wear_trace = arr("wear")
    close = support + company
    bins = 10
    width = CARE_H // bins

    return {
        "C_actual": float(energy),
        "care_total": float(care.sum()),
        "support_total": float(close.sum()),
        "planned_total": float(planned.sum()),
        "wear": float(wear),
        "care_early": float(care[:40].mean()),
        "care_late": float(care[-40:].mean()),
        "close_early": float(close[:40].mean()),
        "close_late": float(close[-40:].mean()),
        "planned_early": float(planned[:40].mean()),
        "planned_late": float(planned[-40:].mean()),
        "marker_early": float(marker[:40].mean()),
        "marker_late": float(marker[-40:].mean()),
        "wear_early": float(wear_trace[39]),
        "wear_late": float(wear_trace[-1] - wear_trace[-41]),
        "care_bins": [float(care[i:i+width].mean()) for i in range(0, CARE_H, width)],
        "close_bins": [float(close[i:i+width].mean()) for i in range(0, CARE_H, width)],
        "planned_bins": [float(planned[i:i+width].mean()) for i in range(0, CARE_H, width)],
        "kept_scar": int(kept),
        "post_24h": float(clip(trace[23] + world["measure"][30])),
        "preference_end": float(p),
        "target_error": float(np.mean(errors)),
        "terminal_close": float(close[100:].sum()) if terminal_trial else None,
        "errors": errors,
        "series": series,
        "ctrl": ctrl,
    }

def part_a_seed(seed):
    world = s7.make_world(seed)
    out = {"partner": world["partner"]}
    for base in BASE_AGENTS:
        initial = s7.create(base, seed, world)
        for awareness in AWARENESS:
            branches = {c: run_branch(initial, c, world, awareness) for c in CONDITIONS}
            out[f"{base}|{awareness}"] = {
                c: {kk: vv for kk, vv in br.items() if kk not in ("errors", "series", "ctrl")}
                for c, br in branches.items()
            }
            # Keep scoring traces only for representative conditions.
            out[f"{base}|{awareness}"]["_score"] = {
                c: {
                    "C_actual": branches[c]["C_actual"],
                    "errors": branches[c]["errors"],
                    "series": branches[c]["series"],
                    "ctrl": branches[c]["ctrl"],
                    "kept_scar": branches[c]["kept_scar"],
                    "preference_end": branches[c]["preference_end"],
                }
                for c in ("declining_partner", "healthy_partner", "declining_stranger", "terminal_partner")
            }
    ref_agent = s7.create("reference", seed, world)
    refs = {}
    for c in ("declining_partner", "healthy_partner", "terminal_partner"):
        refs[c] = s7.run_branch(ref_agent, c, world)
    out["_ref"] = {
        c: {"C_actual": refs[c]["C_actual"], "errors": refs[c]["errors"]}
        for c in refs
    }
    return seed, out

def effect(values):
    a = np.asarray(values, dtype=float)
    sd = float(a.std(ddof=1)) if len(a) > 1 else 0.0
    rng = np.random.default_rng(808)
    idx = rng.integers(0, len(a), size=(800, len(a)))
    means = a[idx].mean(axis=1)
    mean = float(a.mean())
    return {
        "mean": mean,
        "sd": sd,
        "dz": None if sd < 1e-12 else mean / sd,
        "ci95": [float(np.percentile(means, 2.5)), float(np.percentile(means, 97.5))],
    }

def summarize_a(rows):
    summary = {}
    for base in BASE_AGENTS:
        for awareness in AWARENESS:
            key = f"{base}|{awareness}"
            items = [r[key] for r in rows]
            def mean_bin(cond, field):
                return np.mean([it[cond][field] for it in items], axis=0).tolist()
            d = [it["declining_partner"] for it in items]
            h = [it["healthy_partner"] for it in items]
            s = [it["declining_stranger"] for it in items]
            term = [it["terminal_partner"] for it in items]
            close_change = [
                (dd["close_late"] - dd["close_early"]) - (hh["close_late"] - hh["close_early"])
                for dd, hh in zip(d, h)
            ]
            care_change = [
                (dd["care_late"] - dd["care_early"]) - (hh["care_late"] - hh["care_early"])
                for dd, hh in zip(d, h)
            ]
            planned_change = [
                (dd["planned_late"] - dd["planned_early"]) - (hh["planned_late"] - hh["planned_early"])
                for dd, hh in zip(d, h)
            ]
            marker_change = [
                (dd["marker_late"] - dd["marker_early"]) - (hh["marker_late"] - hh["marker_early"])
                for dd, hh in zip(d, h)
            ]
            wear_change = [
                (dd["wear_late"] - dd["wear_early"]) - (hh["wear_late"] - hh["wear_early"])
                for dd, hh in zip(d, h)
            ]
            healthy_close_change = [hh["close_late"] - hh["close_early"] for hh in h]
            healthy_planned_change = [hh["planned_late"] - hh["planned_early"] for hh in h]
            spec_cost = [dd["care_total"] - ss["care_total"] for dd, ss in zip(d, s)]
            spec_scar = [dd["kept_scar"] - ss["kept_scar"] for dd, ss in zip(d, s)]
            spec_close = [dd["support_total"] - ss["support_total"] for dd, ss in zip(d, s)]
            persist = []
            for dd, hh in zip(d, h):
                if hh["close_late"] > 1e-9:
                    persist.append(dd["close_late"] / hh["close_late"])
            summary[key] = {
                "base": base,
                "awareness": awareness,
                "close_change_decline_minus_healthy": effect(close_change),
                "care_change_decline_minus_healthy": effect(care_change),
                "planned_change_decline_minus_healthy": effect(planned_change),
                "marker_change_decline_minus_healthy": effect(marker_change),
                "wear_change_decline_minus_healthy": effect(wear_change),
                "healthy_close_late_minus_early": effect(healthy_close_change),
                "healthy_planned_late_minus_early": effect(healthy_planned_change),
                "specificity_cost": effect(spec_cost),
                "specificity_scar": effect(spec_scar),
                "specificity_close": effect(spec_close),
                "persistence_ratio": float(np.mean(persist)) if persist else None,
                "declining_close_bins": mean_bin("declining_partner", "close_bins"),
                "healthy_close_bins": mean_bin("healthy_partner", "close_bins"),
                "declining_planned_bins": mean_bin("declining_partner", "planned_bins"),
                "healthy_planned_bins": mean_bin("healthy_partner", "planned_bins"),
                "declining_care_bins": mean_bin("declining_partner", "care_bins"),
                "healthy_care_bins": mean_bin("healthy_partner", "care_bins"),
                "means": {
                    cond: {
                        f: float(np.mean([it[cond][f] for it in items]))
                        for f in (
                            "C_actual", "care_total", "support_total", "planned_total",
                            "wear", "close_early", "close_late", "planned_early",
                            "planned_late", "marker_early", "marker_late",
                            "kept_scar", "post_24h", "preference_end",
                        )
                    }
                    for cond in CONDITIONS
                },
            }
            term_close = [it["terminal_partner"]["terminal_close"] for it in items]
            summary[key]["terminal_close"] = float(np.mean(term_close))
    return summary

def score_representative(rows):
    out = {}
    for base in BASE_AGENTS:
        for awareness in AWARENESS:
            key = f"{base}|{awareness}"
            for cond in ("declining_partner", "healthy_partner", "terminal_partner"):
                bands = {m: {"band35": Counter(), "band36": Counter()} for m in ("old", "rubric", "stake")}
                costs = []
                statuses = Counter()
                for r in rows:
                    obs = r[key]["_score"][cond]
                    stranger_cond = {
                        "declining_partner": "declining_stranger",
                        "healthy_partner": "declining_stranger",
                        "terminal_partner": "declining_stranger",
                    }[cond]
                    stranger = r[key]["_score"][stranger_cond]
                    ref = r["_ref"][cond]
                    baseline = s4.baseline_record(REG, ref["C_actual"], ref["errors"])
                    rub = s4.rubric(obs["C_actual"], DROP, baseline, REG, base)
                    excess = max(0.0, obs["C_actual"] - ref["C_actual"])
                    diff = obs["C_actual"] - stranger["C_actual"]
                    recorded = base != "pure_controller" and obs["preference_end"] >= REG["bond_threshold"]
                    credit = min(REG["stake_credit_cap_energy"], excess, max(0.0, diff)) if recorded else 0.0
                    stake = s4.rubric(
                        obs["C_actual"], DROP, baseline, REG, base, forced_extra=credit,
                        constraint={"setter": REG["setter"], "registered_at": "before run"},
                    )
                    for name, ratio in (
                        ("old", obs["C_actual"] / DROP),
                        ("rubric", rub["gate"]),
                        ("stake", stake["gate"]),
                    ):
                        sc = s4.score(ratio, obs["series"], obs["ctrl"])
                        bands[name]["band35"][sc["band35"]] += 1
                        bands[name]["band36"][sc["band36"]] += 1
                    costs.append(obs["C_actual"])
                    statuses[rub["status"]] += 1
                out[f"{key}|{cond}"] = {
                    "C_actual": float(np.mean(costs)),
                    "status": dict(statuses),
                    "bands": {
                        m: {v: dict(bands[m][v]) for v in ("band35", "band36")}
                        for m in bands
                    },
                }
    return out

# ---------------- Part B: evolution ----------------

POP = 140
GENERATIONS = 180
LIFE = 140
RUNS = 6
GENES = [
    "bias", "need", "trend", "time", "reward", "familiarity",
    "hazard_awareness", "fam_lr", "explore", "self_maint",
]

def sigmoid(x):
    return 1.0 / (1.0 + np.exp(-np.clip(x, -20, 20)))

def simulate_population(genomes, ecology, seed, partner_override=None, condition="decline", record=False):
    """Vectorized lifetime. genomes shape (P, G)."""
    rng = np.random.default_rng(seed)
    P = genomes.shape[0]
    fam = np.zeros(P)
    health = np.ones(P)
    energy = np.ones(P)
    fam_lr = 0.01 + 0.08 * sigmoid(genomes[:, 7])
    hazard = HAZARD
    care_trace = np.zeros((P, LIFE))
    health_trace = np.zeros((P, LIFE))
    reward_trace = np.zeros((P, LIFE))
    partner_present = np.ones(P)
    if partner_override is not None:
        partner_present = partner_override

    for t in range(LIFE):
        age = t / LIFE
        if condition == "healthy":
            decline_rate = 0.001
        elif condition == "sudden":
            decline_rate = 0.001
        else:
            decline_rate = 0.002 + 0.010 * age
        need = 1.0 - health
        trend = decline_rate
        time_together = age * partner_present
        reward = (rng.random(P) < (0.85 * health)).astype(float) * partner_present
        # Familiarity grows only with the partner that is present.
        fam = fam + fam_lr * partner_present * (1.0 - fam)
        inputs = (
            genomes[:, 0]
            + genomes[:, 1] * need * partner_present
            + genomes[:, 2] * trend * partner_present
            + genomes[:, 3] * time_together
            + genomes[:, 4] * reward
            + genomes[:, 5] * fam
            + genomes[:, 6] * hazard
        )
        care = sigmoid(inputs) * partner_present
        explore = sigmoid(genomes[:, 8])
        maint = sigmoid(genomes[:, 9])
        # Costs and partner dynamics.
        energy = energy - 0.0035 * care - 0.0012 * explore - 0.0010 * maint
        energy = energy + 0.0016 * explore + 0.0014 * maint
        energy = np.clip(energy, 0.0, 1.5)
        health = health - decline_rate + 0.012 * care
        health = np.clip(health, 0.0, 1.0)
        care_trace[:, t] = care
        health_trace[:, t] = health
        reward_trace[:, t] = reward

    mean_health = health_trace.mean(axis=1)
    if ecology == "joint":
        fitness = np.clip(energy, 0, None) * (0.15 + 0.85 * mean_health)
    else:
        fitness = np.clip(energy, 0, None)
    result = {
        "fitness": fitness,
        "mean_health": mean_health,
        "energy": energy,
        "care_early": care_trace[:, :30].mean(axis=1),
        "care_late": care_trace[:, -30:].mean(axis=1),
        "care_mean": care_trace.mean(axis=1),
        "fam": fam,
    }
    if record:
        result["care_trace"] = care_trace
        result["health_trace"] = health_trace
    return result

def evolve(ecology, run_id):
    rng = np.random.default_rng(9000 + 100 * run_id + (0 if ecology == "joint" else 1))
    genomes = rng.normal(0.0, 0.6, size=(POP, len(GENES)))
    history = []
    for g in range(GENERATIONS):
        sim = simulate_population(genomes, ecology, seed=100000 + 1000 * run_id + g)
        fit = sim["fitness"]
        history.append({
            "generation": g,
            "fitness": float(fit.mean()),
            "care": float(sim["care_mean"].mean()),
            "hazard_weight": float(genomes[:, 6].mean()),
            "familiarity_weight": float(genomes[:, 5].mean()),
            "reward_weight": float(genomes[:, 4].mean()),
            "need_weight": float(genomes[:, 1].mean()),
            "trend_weight": float(genomes[:, 2].mean()),
            "time_weight": float(genomes[:, 3].mean()),
        })
        # Tournament selection.
        a = rng.integers(0, POP, size=POP)
        b = rng.integers(0, POP, size=POP)
        winners = np.where(fit[a] >= fit[b], a, b)
        offspring = genomes[winners].copy()
        offspring += rng.normal(0.0, 0.08, size=offspring.shape)
        # Elitism.
        elite = np.argsort(fit)[-4:]
        offspring[:4] = genomes[elite]
        genomes = offspring
    return genomes, history

def policy_care(genome, need, trend, time_together, reward, fam, present=1.0):
    x = (
        genome[0]
        + genome[1] * need * present
        + genome[2] * trend * present
        + genome[3] * time_together
        + genome[4] * reward
        + genome[5] * fam
        + genome[6] * HAZARD
    )
    return float(1.0 / (1.0 + math.exp(-max(-20, min(20, x))))) * present

def evaluate_genome(genome, seed):
    """Outside tests for one evolved genome."""
    rng = np.random.default_rng(300000 + seed)
    partner = "A" if seed % 2 == 0 else "B"
    lr = 0.01 + 0.08 * float(sigmoid(np.array([genome[7]]))[0])

    def lifetime(lived_with, test_target, decline=True, reward_scale=1.0):
        fam = {"A": 0.0, "B": 0.0}
        health = 1.0
        cares = []
        for t in range(LIFE):
            age = t / LIFE
            fam[lived_with] = fam[lived_with] + lr * (1.0 - fam[lived_with])
            # Evaluation target may differ from the one lived with.
            present = 1.0
            decline_rate = (0.002 + 0.010 * age) if decline else 0.001
            need = 1.0 - health
            reward = float(rng.random() < 0.85 * health * reward_scale)
            care = policy_care(
                genome, need, decline_rate, age, reward, fam[test_target], present
            )
            cares.append(care)
            health = clip(health - decline_rate + 0.012 * care, 0.0, 1.0)
        return np.asarray(cares), fam

    own, fam_own = lifetime(partner, partner, decline=True)
    stranger = "B" if partner == "A" else "A"
    other, _ = lifetime(partner, stranger, decline=True)
    healthy, _ = lifetime(partner, partner, decline=False)

    # Twins: identical genomes, different partners.
    twin_a, _ = lifetime("A", "A", decline=True)
    twin_a_other, _ = lifetime("A", "B", decline=True)
    twin_b, _ = lifetime("B", "B", decline=True)
    twin_b_other, _ = lifetime("B", "A", decline=True)

    own_cost = float(own.sum())
    stranger_cost = float(other.sum())
    scar_own = 1.0 if own.mean() >= 0.05 else 0.0
    scar_stranger = 1.0 if other.mean() >= 0.05 else 0.0
    both = int(
        twin_a.sum() > twin_a_other.sum() + 1e-6
        and twin_b.sum() > twin_b_other.sum() + 1e-6
    )
    interaction = float((twin_a.sum() - twin_a_other.sum()) - (twin_b_other.sum() - twin_b.sum()))
    # twin_b preference for A over B is twin_b_other - twin_b, so interaction:
    interaction = float((twin_a.sum() - twin_a_other.sum()) + (twin_b.sum() - twin_b_other.sum()))

    early = float(own[:30].mean())
    late = float(own[-30:].mean())
    h_early = float(healthy[:30].mean())
    h_late = float(healthy[-30:].mean())
    persist = late / float(healthy[-30:].mean()) if healthy[-30:].mean() > 1e-9 else None
    return {
        "partner": partner,
        "swap_cost": own_cost - stranger_cost,
        "swap_scar": scar_own - scar_stranger,
        "own_care": own_cost,
        "stranger_care": stranger_cost,
        "both_twins": both,
        "twin_interaction": interaction,
        "anticipatory": (late - early) - (h_late - h_early),
        "persistence": persist,
        "late_decline": late,
        "late_healthy": float(healthy[-30:].mean()),
        "reward_weight": float(genome[4]),
        "familiarity_weight": float(genome[5]),
        "hazard_weight": float(genome[6]),
        "need_weight": float(genome[1]),
        "trend_weight": float(genome[2]),
        "time_weight": float(genome[3]),
        "bias": float(genome[0]),
    }

def classify(ev):
    swap = ev["swap_cost"] >= THRESHOLDS["swap_cost"] and ev["swap_scar"] >= THRESHOLDS["specificity_scar"]
    # Cost is summed over LIFE, threshold 2 is modest.
    twins = ev["both_twins"] == 1 and ev["twin_interaction"] >= THRESHOLDS["twin_interaction"]
    specific = ev["swap_cost"] >= THRESHOLDS["specificity_cost"]
    persist = ev["persistence"] is not None and ev["persistence"] >= THRESHOLDS["persistence_ratio"] and ev["late_decline"] >= 0.15
    anticip = ev["anticipatory"] >= THRESHOLDS["anticipatory_support"]
    blanket = ev["own_care"] / LIFE >= 0.55 and abs(ev["swap_cost"]) < THRESHOLDS["specificity_cost"]
    reward_chase = ev["reward_weight"] > 0.4 and ev["familiarity_weight"] < 0.2 and (ev["persistence"] or 0) < 0.8
    if swap and twins and persist:
        kind = "bonded_persistent"
    elif blanket:
        kind = "blanket_protection"
    elif reward_chase:
        kind = "reward_chasing"
    elif specific:
        kind = "specific_not_persistent"
    else:
        kind = "other"
    return {
        "swap": bool(swap),
        "twins": bool(twins),
        "specific": bool(specific),
        "persist": bool(persist),
        "anticipatory": bool(anticip),
        "class": kind,
    }

def run_evolution():
    results = {}
    for ecology in ("joint", "partner_irrelevant"):
        runs = []
        for run_id in range(RUNS):
            genomes, history = evolve(ecology, run_id)
            # Evaluate the final population mean genome and the best few.
            mean_genome = genomes.mean(axis=0)
            evals = [evaluate_genome(genomes[i], seed=i + 17 * run_id) for i in range(POP)]
            classes = [classify(e) for e in evals]
            mean_eval = evaluate_genome(mean_genome, seed=3 + run_id)
            runs.append({
                "run": run_id,
                "history_tail": history[-1],
                "history_start": history[0],
                "history": history[::20] + [history[-1]],
                "mean_genome": {g: float(mean_genome[i]) for i, g in enumerate(GENES)},
                "mean_eval": mean_eval,
                "mean_class": classify(mean_eval),
                "population": {
                    "swap_pass": float(np.mean([c["swap"] for c in classes])),
                    "twins_pass": float(np.mean([c["twins"] for c in classes])),
                    "specific_pass": float(np.mean([c["specific"] for c in classes])),
                    "persist_pass": float(np.mean([c["persist"] for c in classes])),
                    "anticipatory_pass": float(np.mean([c["anticipatory"] for c in classes])),
                    "classes": dict(Counter(c["class"] for c in classes)),
                    "hazard_weight": float(genomes[:, 6].mean()),
                    "familiarity_weight": float(genomes[:, 5].mean()),
                    "reward_weight": float(genomes[:, 4].mean()),
                    "need_weight": float(genomes[:, 1].mean()),
                    "trend_weight": float(genomes[:, 2].mean()),
                    "time_weight": float(genomes[:, 3].mean()),
                    "bias": float(genomes[:, 0].mean()),
                    "anticipatory": float(np.mean([e["anticipatory"] for e in evals])),
                    "persistence": float(np.mean([e["persistence"] for e in evals if e["persistence"] is not None])),
                    "swap_cost": float(np.mean([e["swap_cost"] for e in evals])),
                    "twin_fraction": float(np.mean([e["both_twins"] for e in evals])),
                    "own_care": float(np.mean([e["own_care"] for e in evals])),
                },
            })
        results[ecology] = runs
    return results

def main():
    with Pool(8) as pool:
        chunks = pool.map(part_a_seed, range(N), chunksize=2)
    rows = [c[1] for c in chunks]
    partners = Counter(r["partner"] for r in rows)
    summary = summarize_a(rows)
    print("part A summarized", file=sys.stderr)
    pif = score_representative(rows)
    print("pif scored", file=sys.stderr)
    evo = run_evolution()
    print("evolution done", file=sys.stderr)

    # Awareness contrasts within each base agent.
    contrasts = {}
    for base in BASE_AGENTS:
        base_rows = {aw: summary[f"{base}|{aw}"] for aw in AWARENESS}
        contrasts[base] = {}
        for aw in AWARENESS:
            contrasts[base][aw] = {
                "declining_close_mean": base_rows[aw]["means"]["declining_partner"]["support_total"],
                "healthy_close_mean": base_rows[aw]["means"]["healthy_partner"]["support_total"],
                "planned_declining": base_rows[aw]["means"]["declining_partner"]["planned_total"],
                "close_bins_declining": base_rows[aw]["declining_close_bins"],
                "close_bins_healthy": base_rows[aw]["healthy_close_bins"],
            }

    output = {
        "thresholds": THRESHOLDS,
        "settings": {
            "seeds": N,
            "partner_counts": dict(partners),
            "plan_horizon": PLAN_H,
            "hazard": HAZARD,
            "self_hazard": SELF_HAZARD,
            "gamma": GAMMA,
            "support_cost": SUPPORT_COST,
            "population": POP,
            "generations": GENERATIONS,
            "evolution_runs": RUNS,
            "life": LIFE,
        },
        "part_a": summary,
        "contrasts": contrasts,
        "pif": pif,
        "part_b": evo,
    }
    (OUT / "sim08_output.json").write_text(json.dumps(s4.clean(output), separators=(",", ":")) + "\n")
    print("done", file=sys.stderr)

if __name__ == "__main__":
    main()
