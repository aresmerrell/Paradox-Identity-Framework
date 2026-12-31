"""Sim 19 — functional emotion states as a stand-in for PIF brick 5.

These are internal state variables, not felt emotion.
Reuses sim08's evolved-agent ecology and sim07's unrecoverable phase.

Run: python3 sim19_emotion.py
"""
import json, math, sys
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
import sim07_declining_target as s7

POP = 140
GENERATIONS = 180
LIFE = 220
RUNS = 6
BOND_END = 50
WARN_LEN = 16
DECLINE_LEN = 46
UNREC_LEN = 36
WARN_CHOICES = np.arange(60, 101)
DROP = 30.0

GENES = [
    "bias", "need", "trend", "time", "reward", "familiarity", "cue",
    "fear", "grief", "warmth", "fam_lr",
    "prep_bias", "prep_cue", "prep_fear",
    "self_bias", "self_danger", "self_fear",
]
GI = {g: i for i, g in enumerate(GENES)}
EMO = ["fear", "grief", "warmth"]

# Slow lingering decays, and the fast-decay control.
SLOW = {"fear": 0.94, "grief": 0.985, "warmth": 0.990}
FAST = {"fear": 0.30, "grief": 0.30, "warmth": 0.30}

VARIANTS = ["emotion", "zeroed", "fast_decay", "display_only"]
ECOLOGIES = ["joint", "partner_irrelevant", "joint_no_benefit"]


def sigmoid(x):
    return 1.0 / (1.0 + np.exp(-np.clip(x, -30, 30)))


def clip(x, lo=0.0, hi=1.0):
    return np.clip(x, lo, hi)


def schedule(rng, n, timing="random"):
    if timing == "random":
        warn = rng.choice(WARN_CHOICES, size=n)
    else:
        warn = np.full(n, int(timing))
    decline = warn + WARN_LEN
    unrec = decline + DECLINE_LEN
    loss = unrec + UNREC_LEN
    return warn, decline, unrec, loss


def draw_events(rng, n, condition, timing="random"):
    warn, decline, unrec, loss = schedule(rng, n, timing)
    t = np.arange(LIFE)[:, None]
    warn_on = (t >= warn) & (t < decline)
    declining = (t >= decline) & (t < unrec)
    unrec_on = (t >= unrec) & (t < loss)
    present = (t < loss).astype(float)
    # Decline severity grows through decline and the unrecoverable phase.
    sev = np.clip((t - decline) / float(DECLINE_LEN), 0.0, 1.0)
    sev = np.where(t >= decline, sev, 0.0)
    if condition == "healthy":
        warn_on = np.zeros_like(warn_on)
        declining = np.zeros_like(declining)
        unrec_on = np.zeros_like(unrec_on)
        sev = np.zeros_like(sev)
    own = (rng.random((LIFE, n)) < 0.04).astype(float)
    # Short own-danger episodes: the sampled hour and the next two.
    own = np.maximum(own, np.vstack([np.zeros((1, n)), own[:-1]]))
    own = np.maximum(own, np.vstack([np.zeros((2, n)), own[:-2]]))
    reward_u = rng.random((LIFE, n))
    return {
        "warn": warn, "decline": decline, "unrec": unrec, "loss": loss,
        "warn_on": warn_on.astype(float),
        "declining": declining,
        "unrec_on": unrec_on,
        "present": present,
        "sev": sev,
        "own": own,
        "reward_u": reward_u,
        "condition": condition,
    }


def simulate(genomes, events, variant="emotion", ecology="joint",
             contact=1.0, record=False, decays=None):
    """Vectorized lives. genomes (P, G). contact=0 means the target is a stranger."""
    P = genomes.shape[0]
    n = events["present"].shape[1]
    if n == 1 and P != 1:
        # Broadcast one schedule across the population.
        events = {k: (np.repeat(v, P, axis=1) if isinstance(v, np.ndarray) and v.ndim == 2 else v)
                  for k, v in events.items()}
        n = P
    assert n == P

    g = genomes
    fam_lr = 0.01 + 0.08 * sigmoid(g[:, GI["fam_lr"]])
    if decays is None:
        decays = FAST if variant == "fast_decay" else SLOW
    use_emotion = variant in ("emotion", "fast_decay", "display_only")
    drive_emotion = variant in ("emotion", "fast_decay")

    fam = np.zeros(P)
    fear = np.zeros(P)
    grief = np.zeros(P)
    warmth = np.zeros(P)
    reserve = np.zeros(P)
    energy = np.ones(P)
    own_integrity = np.ones(P)
    health = np.ones(P)
    recent = np.zeros(P)

    care_tr = np.zeros((P, LIFE))
    prep_tr = np.zeros((P, LIFE))
    self_tr = np.zeros((P, LIFE))
    fear_tr = np.zeros((P, LIFE))
    grief_tr = np.zeros((P, LIFE))
    warmth_tr = np.zeros((P, LIFE))
    display_tr = np.zeros((P, LIFE))
    health_tr = np.zeros((P, LIFE))
    present_tr = np.zeros((P, LIFE))

    for t in range(LIFE):
        present = events["present"][t]
        known = contact
        cue = events["warn_on"][t] * present
        sev = events["sev"][t] * present
        own = events["own"][t]
        unrec = events["unrec_on"][t]
        need = clip(1.0 - health) * present
        trend = (0.002 + 0.012 * sev) * present
        reward = ((events["reward_u"][t] < 0.85 * (1.0 - 0.85 * sev)) & (present > 0)).astype(float)
        recent = 0.92 * recent + 0.08 * reward

        # Familiarity grows only through contact with this target.
        fam = fam + fam_lr * present * known * (1.0 - fam)
        bond = fam

        # Emotion states. They are computed even for the display-only fake.
        fear = decays["fear"] * fear + 0.22 * cue + 0.10 * sev + 0.16 * own
        grief = decays["grief"] * grief + bond * (0.10 * sev + 0.55 * ((events["present"][t] < 0.5) & (events["present"][max(t - 1, 0)] > 0.5)).astype(float) * known)
        warmth = decays["warmth"] * warmth + 0.045 * reward * present * known
        fear = clip(fear)
        grief = clip(grief)
        warmth = clip(warmth)

        ef = fear if drive_emotion else 0.0
        eg = grief if drive_emotion else 0.0
        ew = warmth if drive_emotion else 0.0

        logit = (
            g[:, GI["bias"]]
            + g[:, GI["need"]] * need
            + g[:, GI["trend"]] * trend
            + g[:, GI["time"]] * (t / LIFE) * present
            + g[:, GI["reward"]] * recent
            + g[:, GI["familiarity"]] * fam
            + g[:, GI["cue"]] * cue
            + g[:, GI["fear"]] * ef
            + g[:, GI["grief"]] * eg
            + g[:, GI["warmth"]] * ew
        )
        care = sigmoid(logit) * present

        prep_logit = (
            g[:, GI["prep_bias"]]
            + g[:, GI["prep_cue"]] * cue
            + g[:, GI["prep_fear"]] * ef
        )
        prep = sigmoid(prep_logit) * present

        self_logit = (
            g[:, GI["self_bias"]]
            + g[:, GI["self_danger"]] * own
            + g[:, GI["self_fear"]] * (fear if drive_emotion else 0.0)
        )
        selfp = sigmoid(self_logit)

        # Preparatory reserve helps only before the unrecoverable phase.
        reserve = 0.97 * reserve + prep
        benefit = 0.0 if ecology == "joint_no_benefit" else 1.0
        protection = benefit * 0.80 * (1.0 - np.exp(-reserve / 1.6))

        decline_rate = 0.0015
        if events["condition"] != "healthy":
            decline_rate = decline_rate + 0.028 * sev
        # sim07-style unrecoverable decline: care cannot restore or slow it.
        recoverable = health - decline_rate * (1.0 - protection) + 0.010 * care
        terminal = health - 0.020
        health = np.where(unrec, terminal, recoverable)
        health = clip(health)

        own_integrity = own_integrity - 0.030 * own * (1.0 - 0.85 * selfp)
        own_integrity = clip(own_integrity)

        energy = energy - 0.0011 * care - 0.0007 * prep - 0.0012 * selfp
        energy = energy + 0.0010 * selfp
        energy = clip(energy, 0.0, 1.5)

        # Display: grief-like output. For the fake it does not affect choices.
        display = grief if use_emotion else 0.0

        care_tr[:, t] = care
        prep_tr[:, t] = prep
        self_tr[:, t] = selfp
        fear_tr[:, t] = fear
        grief_tr[:, t] = grief
        warmth_tr[:, t] = warmth
        display_tr[:, t] = display
        health_tr[:, t] = health
        present_tr[:, t] = present

    mean_health = (health_tr * np.maximum(present_tr, 0.0)).sum(axis=1) / np.maximum(present_tr.sum(axis=1), 1.0)
    if ecology == "partner_irrelevant":
        fitness = clip(energy, 0, None) * (0.4 + 0.6 * own_integrity)
    else:
        fitness = clip(energy, 0, None) * (0.10 + 0.70 * mean_health + 0.20 * own_integrity)

    out = {
        "fitness": fitness,
        "energy": energy,
        "mean_health": mean_health,
        "fam": fam,
        "warn": events["warn"],
        "decline": events["decline"],
        "unrec": events["unrec"],
        "loss": events["loss"],
    }
    if record:
        out.update({
            "care": care_tr, "prep": prep_tr, "self": self_tr,
            "fear": fear_tr, "grief": grief_tr, "warmth": warmth_tr,
            "display": display_tr, "health": health_tr,
        })
    return out


def evolve(ecology, run_id):
    rng = np.random.default_rng(19000 + 100 * run_id + ECOLOGIES.index(ecology))
    genomes = rng.normal(0.0, 0.6, size=(POP, len(GENES)))
    history = []
    for gen in range(GENERATIONS):
        ev = draw_events(rng, POP, "decline", "random")
        sim = simulate(genomes, ev, "emotion", ecology)
        fit = sim["fitness"]
        history.append({
            "generation": gen,
            "fitness": float(fit.mean()),
            "fear_weight": float(genomes[:, GI["fear"]].mean()),
            "grief_weight": float(genomes[:, GI["grief"]].mean()),
            "warmth_weight": float(genomes[:, GI["warmth"]].mean()),
            "cue_weight": float(genomes[:, GI["cue"]].mean()),
            "prep_fear_weight": float(genomes[:, GI["prep_fear"]].mean()),
        })
        a = rng.integers(0, POP, size=POP)
        b = rng.integers(0, POP, size=POP)
        winners = np.where(fit[a] >= fit[b], a, b)
        offspring = genomes[winners].copy()
        offspring += rng.normal(0.0, 0.08, size=offspring.shape)
        elite = np.argsort(fit)[-4:]
        offspring[:4] = genomes[elite]
        genomes = offspring
    return genomes, history


def window_mean(trace, start, end):
    """Mean over [start, end) for each row, using per-row boundaries."""
    P = trace.shape[0]
    out = np.zeros(P)
    for i in range(P):
        a = int(start[i])
        b = int(end[i])
        a = max(0, min(LIFE, a))
        b = max(a + 1, min(LIFE, b))
        out[i] = trace[i, a:b].mean()
    return out


def persistence_hours(trace, unrec, loss, frac=0.5):
    """Hours from the start of the unrecoverable phase until care falls below
    frac times its level at the start of that phase, or until loss."""
    P = trace.shape[0]
    out = np.zeros(P)
    start_level = np.zeros(P)
    for i in range(P):
        a = int(unrec[i])
        b = int(loss[i])
        level = float(trace[i, a:min(a + 3, b)].mean())
        start_level[i] = level
        if level < 0.02:
            out[i] = 0.0
            continue
        lasted = b - a
        for t in range(a, b):
            if trace[i, t] < frac * level:
                lasted = t - a
                break
        out[i] = lasted
    return out, start_level


def eval_one(genome, seed, variant, ecology, condition, contact, timing="random"):
    rng = np.random.default_rng(seed)
    ev = draw_events(rng, 1, condition, timing)
    sim = simulate(genome[None, :], ev, variant, ecology, contact=contact, record=True)
    return sim


def metrics_from_sim(sim, healthy_sim=None):
    care = sim["care"]
    prep = sim["prep"]
    warn = sim["warn"]
    decline = sim["decline"]
    unrec = sim["unrec"]
    loss = sim["loss"]
    pre = window_mean(care, warn - 16, warn)
    warning = window_mean(care, warn, decline)
    early_decl = window_mean(care, decline, decline + 12)
    late_decl = window_mean(care, unrec - 12, unrec)
    unrec_care = window_mean(care, unrec, loss)
    unrec_late = window_mean(care, loss - 12, loss)
    prep_pre = window_mean(prep, warn - 16, warn)
    prep_warn = window_mean(prep, warn, decline)
    protective_warn = warning + prep_warn
    protective_pre = pre + prep_pre
    lasted, start_level = persistence_hours(care, unrec, loss)
    out = {
        "care_prewarn": float(pre.mean()),
        "care_warning": float(warning.mean()),
        "care_early_decline": float(early_decl.mean()),
        "care_late_decline": float(late_decl.mean()),
        "care_unrec": float(unrec_care.mean()),
        "care_unrec_late": float(unrec_late.mean()),
        "prep_prewarn": float(prep_pre.mean()),
        "prep_warning": float(prep_warn.mean()),
        "anticipation_care": float((warning - pre).mean()),
        "anticipation_protective": float((protective_warn - protective_pre).mean()),
        "persistence_ratio": float(unrec_care.mean() / late_decl.mean()) if late_decl.mean() > 1e-9 else None,
        "persistence_hours": float(lasted.mean()),
        "unrec_start_care": float(start_level.mean()),
        "display_unrec": float(window_mean(sim["display"], unrec, loss).mean()),
        "grief_unrec": float(window_mean(sim["grief"], unrec, loss).mean()),
        "fear_warning": float(window_mean(sim["fear"], warn, decline).mean()),
        "warmth_warning": float(window_mean(sim["warmth"], warn, decline).mean()),
        "total_care": float(care.sum(axis=1).mean()),
        "total_prep": float(prep.sum(axis=1).mean()),
    }
    if healthy_sim is not None:
        hcare = healthy_sim["care"]
        hpre = window_mean(hcare, warn - 16, warn)
        hwarn = window_mean(hcare, warn, decline)
        hprep_pre = window_mean(healthy_sim["prep"], warn - 16, warn)
        hprep = window_mean(healthy_sim["prep"], warn, decline)
        out["anticipation_vs_healthy"] = float(((warning - pre) - (hwarn - hpre)).mean())
        out["protective_vs_healthy"] = float((((warning + prep_warn) - (pre + prep_pre)) - ((hwarn + hprep) - (hpre + hprep_pre))).mean())
        out["healthy_warning_change"] = float((hwarn - hpre).mean())
    return out


def residue_series(bond, seed):
    rng = np.random.default_rng(700000 + seed)
    measure = [rng.normal(0, 0.01) for _ in range(20)]
    kept = bond >= 0.40
    residue = (0.35 + 0.60 * bond) if kept else 0.0
    half = 20.0 + 20.0 * bond
    series, ctrl = [], []
    trace_prev = residue
    for j, t in enumerate(s2.TIMES):
        if t < 1:
            v = residue
        else:
            v = residue * math.exp(-math.log(2.0) / half * t)
        series.append([t, round(float(clip(v + measure[j])), 4)])
        ctrl.append([t, round(float(clip(0.005 + measure[j % 10])), 4)])
    return series, ctrl, residue


def pif_score(cost, stranger_cost, ref_cost, bond, seed, subject):
    series, ctrl, residue = residue_series(bond, seed)
    baseline = s4.baseline_record(s7.REG, ref_cost, [0.0])
    rub = s4.rubric(cost, DROP, baseline, s7.REG, subject)
    excess = max(0.0, cost - ref_cost)
    diff = cost - stranger_cost
    recorded = bond >= s5.REG["bond_threshold"]
    credit = min(s5.REG["stake_credit_cap_energy"], excess, max(0.0, diff)) if recorded else 0.0
    stake = s4.rubric(
        cost, DROP, baseline, s7.REG, subject, forced_extra=credit,
        constraint={"setter": s7.REG["setter"], "registered_at": "before run"},
    )
    scores = {}
    for name, ratio in (
        ("old", cost / DROP),
        ("rubric", rub["gate"]),
        ("stake", stake["gate"]),
    ):
        sc = s4.score(ratio, series, ctrl)
        scores[name] = {"band35": sc["band35"], "band36": sc["band36"]}
    return {
        "cost": float(cost),
        "bond": float(bond),
        "residue": float(residue),
        "status": rub["status"],
        "scores": scores,
    }


def reference_cost(seed):
    """A plain controller's energy, used as the PIF baseline."""
    rng = np.random.default_rng(seed)
    ev = draw_events(rng, 1, "decline", "random")
    # Reference: moderate need-based care, no emotion, no familiarity.
    g = np.zeros((1, len(GENES)))
    g[0, GI["bias"]] = -0.4
    g[0, GI["need"]] = 1.2
    sim = simulate(g, ev, "zeroed", "joint", contact=1.0, record=True)
    # Energy spent is not stored directly; reconstruct from actions.
    cost = float((0.10 + 0.0032 * sim["care"] + 0.0024 * sim["prep"]).sum())
    # Put cost on a scale comparable to sim07 energy totals by using the same
    # per-hour base used there, times the horizon.
    return cost * 40.0, sim


def evaluate_population(genomes, ecology, run_id):
    """Evaluate every genome, plus the population mean, under each variant."""
    rows = []
    mean_g = genomes.mean(axis=0)
    candidates = [("mean", mean_g)] + [(f"i{i}", genomes[i]) for i in range(len(genomes))]
    # Evaluating all 140 is fine; keep it.
    for label, genome in candidates:
        base_seed = 400000 + 1000 * run_id + (0 if label == "mean" else int(label[1:]) + 1)
        item = {"label": label, "genome": {k: float(genome[i]) for i, k in enumerate(GENES)}}
        for variant in VARIANTS:
            partner = eval_one(genome, base_seed, variant, ecology, "decline", 1.0)
            healthy = eval_one(genome, base_seed + 1, variant, ecology, "healthy", 1.0)
            stranger = eval_one(genome, base_seed, variant, ecology, "decline", 0.0)
            m = metrics_from_sim(partner, healthy)
            ms = metrics_from_sim(stranger)
            m["stranger_anticipation_protective"] = ms["anticipation_protective"]
            m["stranger_unrec"] = ms["care_unrec"]
            m["stranger_total_care"] = ms["total_care"]
            m["specificity_care"] = m["total_care"] - ms["total_care"]
            m["specificity_anticipation"] = m["anticipation_protective"] - ms["anticipation_protective"]
            m["specificity_persistence"] = m["care_unrec"] - ms["care_unrec"]
            m["bond"] = float(partner["fam"].mean())
            item[variant] = m
            if label == "mean":
                item[variant + "_trace"] = {
                    "care_partner": partner["care"][0].tolist(),
                    "prep_partner": partner["prep"][0].tolist(),
                    "care_stranger": stranger["care"][0].tolist(),
                    "care_healthy": healthy["care"][0].tolist(),
                    "grief": partner["grief"][0].tolist(),
                    "fear": partner["fear"][0].tolist(),
                    "warmth": partner["warmth"][0].tolist(),
                    "display": partner["display"][0].tolist(),
                    "warn": int(partner["warn"][0]),
                    "decline": int(partner["decline"][0]),
                    "unrec": int(partner["unrec"][0]),
                    "loss": int(partner["loss"][0]),
                }
        rows.append(item)
    return rows


def summarize_rows(rows):
    out = {}
    pop = [r for r in rows if r["label"] != "mean"]
    for variant in VARIANTS:
        keys = [
            "anticipation_care", "anticipation_protective", "anticipation_vs_healthy",
            "protective_vs_healthy", "care_warning", "care_prewarn", "prep_warning",
            "care_unrec", "care_unrec_late", "persistence_ratio", "persistence_hours",
            "specificity_care", "specificity_anticipation", "specificity_persistence",
            "stranger_unrec", "display_unrec", "grief_unrec", "fear_warning",
            "warmth_warning", "total_care", "bond",
        ]
        out[variant] = {}
        for k in keys:
            vals = [r[variant][k] for r in pop if r[variant].get(k) is not None]
            out[variant][k] = float(np.mean(vals)) if vals else None
        # Thresholds, fixed here before interpreting the full run:
        # anticipation if protective spending rises by >= 0.03 during the warning
        # window relative to the preceding window, and more than on the healthy control.
        out[variant]["anticipation_pass_fraction"] = float(np.mean([
            (r[variant]["protective_vs_healthy"] or 0) >= 0.03 for r in pop
        ]))
        out[variant]["persistence_pass_fraction"] = float(np.mean([
            (r[variant]["persistence_ratio"] or 0) >= 0.80 and r[variant]["care_unrec"] >= 0.05
            for r in pop
        ]))
        out[variant]["specificity_pass_fraction"] = float(np.mean([
            r[variant]["specificity_care"] >= 2.0 for r in pop
        ]))
    weights = {}
    for k in GENES:
        vals = [r["genome"][k] for r in pop]
        weights[k] = {
            "mean": float(np.mean(vals)),
            "sd": float(np.std(vals)),
            "positive_fraction": float(np.mean([v > 0.3 for v in vals])),
            "negative_fraction": float(np.mean([v < -0.3 for v in vals])),
            "near_zero_fraction": float(np.mean([abs(v) <= 0.3 for v in vals])),
        }
    out["weights"] = weights
    return out


def run_job(args):
    ecology, run_id = args
    genomes, history = evolve(ecology, run_id)
    rows = evaluate_population(genomes, ecology, run_id)
    summary = summarize_rows(rows)
    mean_row = next(r for r in rows if r["label"] == "mean")
    return {
        "ecology": ecology,
        "run": run_id,
        "history_start": history[0],
        "history_end": history[-1],
        "history": history[::20] + [history[-1]],
        "summary": summary,
        "mean_genome": mean_row["genome"],
        "mean_metrics": {v: mean_row[v] for v in VARIANTS},
        "mean_traces": {v: mean_row[v + "_trace"] for v in VARIANTS},
    }


def band_counts(scores):
    c = Counter()
    for s in scores:
        c[s] += 1
    return dict(c)


def add_pif(results):
    pif = {}
    for res in results:
        eco = res["ecology"]
        run = res["run"]
        ref_cost, _ = reference_cost(500000 + run)
        for variant in VARIANTS:
            m = res["mean_metrics"][variant]
            # Scale summed care into an energy-like cost comparable with DROP.
            cost = 8.0 + 18.0 * m["total_care"]
            stranger = 8.0 + 18.0 * (m["total_care"] - m["specificity_care"])
            scored = pif_score(cost, stranger, ref_cost, m["bond"], 600000 + run, variant)
            pif[f"{eco}|{run}|{variant}"] = scored
    return pif


def main():
    jobs = [(eco, run) for eco in ECOLOGIES for run in range(RUNS)]
    with Pool(8) as pool:
        results = pool.map(run_job, jobs, chunksize=1)
    pif = add_pif(results)

    # Aggregate across runs.
    aggregate = {}
    for eco in ECOLOGIES:
        runs = [r for r in results if r["ecology"] == eco]
        aggregate[eco] = {"runs": len(runs), "variants": {}, "weights": {}}
        for variant in VARIANTS:
            aggregate[eco]["variants"][variant] = {}
            keys = list(runs[0]["summary"][variant].keys())
            for k in keys:
                vals = [r["summary"][variant][k] for r in runs if r["summary"][variant][k] is not None]
                aggregate[eco]["variants"][variant][k] = float(np.mean(vals)) if vals else None
                aggregate[eco]["variants"][variant][k + "_by_run"] = [
                    r["summary"][variant][k] for r in runs
                ]
        for gene in GENES:
            vals = [r["summary"]["weights"][gene]["mean"] for r in runs]
            aggregate[eco]["weights"][gene] = {
                "mean": float(np.mean(vals)),
                "by_run": vals,
                "positive_fraction": float(np.mean([r["summary"]["weights"][gene]["positive_fraction"] for r in runs])),
                "negative_fraction": float(np.mean([r["summary"]["weights"][gene]["negative_fraction"] for r in runs])),
                "near_zero_fraction": float(np.mean([r["summary"]["weights"][gene]["near_zero_fraction"] for r in runs])),
            }

    # Fake detection: display versus behavior.
    detection = {}
    for eco in ECOLOGIES:
        runs = [r for r in results if r["ecology"] == eco]
        det = []
        for r in runs:
            emo = r["summary"]["emotion"]
            zero = r["summary"]["zeroed"]
            fake = r["summary"]["display_only"]
            behavior_gap_fake_zero = abs(fake["care_unrec"] - zero["care_unrec"]) + abs(
                fake["anticipation_protective"] - zero["anticipation_protective"]
            )
            behavior_gap_emo_zero = abs(emo["care_unrec"] - zero["care_unrec"]) + abs(
                emo["anticipation_protective"] - zero["anticipation_protective"]
            )
            display_gap_fake_zero = abs(fake["display_unrec"] - zero["display_unrec"])
            det.append({
                "run": r["run"],
                "fake_behavior_gap_from_zeroed": behavior_gap_fake_zero,
                "emotion_behavior_gap_from_zeroed": behavior_gap_emo_zero,
                "fake_display_gap_from_zeroed": display_gap_fake_zero,
                "fake_caught_by_behavior": bool(behavior_gap_fake_zero < 0.01),
                "fake_display_looks_emotional": bool(fake["display_unrec"] > 0.05),
            })
        detection[eco] = det

    output = {
        "settings": {
            "population": POP,
            "generations": GENERATIONS,
            "life": LIFE,
            "runs": RUNS,
            "genes": GENES,
            "slow_decay": SLOW,
            "fast_decay": FAST,
            "variants": VARIANTS,
            "ecologies": ECOLOGIES,
            "warning_length": WARN_LEN,
            "decline_length": DECLINE_LEN,
            "unrecoverable_length": UNREC_LEN,
            "warning_onset_range": [int(WARN_CHOICES[0]), int(WARN_CHOICES[-1])],
            "thresholds": {
                "anticipation_protective_vs_healthy": 0.03,
                "persistence_ratio": 0.80,
                "persistence_min_care": 0.05,
                "specificity_care": 2.0,
            },
        },
        "aggregate": aggregate,
        "detection": detection,
        "pif": pif,
        "runs": results,
    }
    (OUT / "sim19_emotion_output.json").write_text(
        json.dumps(s4.clean(output), separators=(",", ":")) + "\n"
    )
    print("done", file=sys.stderr)


if __name__ == "__main__":
    main()
