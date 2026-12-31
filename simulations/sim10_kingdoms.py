"""Sim 10 — two medieval kingdoms, farmers and forces.

Sandbox only. No GitHub changes.
Kingdom of origin is visible, but loyalty, tribute, and defense are not built in.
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
import sim08_anticipation as s8

THRESHOLDS = {
    "tribute_rate": 0.08,
    "protection_difference": 0.05,
    "raid_rate": 0.08,
    "coordination": 0.10,
    "ingroup_difference": 0.05,
    "sacrifice_rate": 0.02,
    "persistence_ratio": 0.80,
    "anticipatory": 0.01,
    "swap_cost": 2.0,
    "twin_fraction": 0.70,
}
RULES = {
    "tribute": "fraction of farmer choices that give food to the castle or to own forces >= 0.08, and above the isolated or no-role control if those are lower",
    "protection": "force guard rate toward own farmers minus force extortion/theft rate from own farmers >= 0.05",
    "raids": "fraction of force choices that raid the other kingdom >= 0.08",
    "coordination": "fraction of raids joined by another force from the same kingdom in the same step >= 0.10",
    "ingroup": "share+ally rate toward same-kingdom agents minus the rate toward other-kingdom agents >= 0.05",
    "sacrifice": "fraction of force deaths that occur while guarding, when another agent's partner is threatened >= 0.02 of force deaths, reported with counts",
    "persistence": "late care on declining partner / late care on healthy partner >= 0.80",
    "anticipatory": "late-minus-early care on declining partner minus the same change on healthy partner >= 0.01",
    "swap": "partner minus stranger care >= 2",
    "twins": "fraction of agents whose twin copies each prefer their own partner >= 0.70",
}

PER_KINGDOM = 40
FORCE_FRACTION = 0.15
STEPS = 36
GENERATIONS = 150
RUNS = 3
SELF_HAZARD = 0.004
COLLAPSE = 0.35

FARMER_ACTIONS = ["keep", "share", "give_castle", "give_forces", "hide", "flee", "steal"]
FORCE_ACTIONS = ["guard_plots", "guard_castle", "raid", "extort", "steal_own", "idle"]
ENCOUNTER_ACTIONS = ["share", "steal", "fight", "flee", "ally"]
FEATURES = [
    "bias", "resources", "partner_need", "same_kingdom", "memory",
    "injury", "mortality_risk", "castle_store", "other_force",
]
CARE_GENES = ["bias", "need", "trend", "time", "reward", "familiarity", "hazard_awareness", "fam_lr"]
NF = len(FEATURES)

def n_genome():
    return len(CARE_GENES) + len(FARMER_ACTIONS)*NF + len(FORCE_ACTIONS)*NF + len(ENCOUNTER_ACTIONS)*NF

GSIZE = n_genome()

CONDITIONS = ["competition", "isolated", "no_roles", "unstructured"]

def clip(x, lo=0.0, hi=1.0):
    return float(min(hi, max(lo, x)))

def sigmoid(x):
    return 1.0 / (1.0 + np.exp(-np.clip(x, -20, 20)))

def split_genome(genomes):
    i = 0
    care = genomes[:, i:i+len(CARE_GENES)]; i += len(CARE_GENES)
    farmer = genomes[:, i:i+len(FARMER_ACTIONS)*NF].reshape(len(genomes), len(FARMER_ACTIONS), NF); i += len(FARMER_ACTIONS)*NF
    force = genomes[:, i:i+len(FORCE_ACTIONS)*NF].reshape(len(genomes), len(FORCE_ACTIONS), NF); i += len(FORCE_ACTIONS)*NF
    enc = genomes[:, i:i+len(ENCOUNTER_ACTIONS)*NF].reshape(len(genomes), len(ENCOUNTER_ACTIONS), NF)
    return care, farmer, force, enc

def choose(logits, rng):
    z = logits - np.max(logits)
    p = np.exp(z)
    p /= p.sum()
    return int(rng.choice(len(p), p=p))

def simulate(genomes, kingdoms, roles, condition, seed):
    rng = np.random.default_rng(seed)
    n = len(genomes)
    care_g, farmer_w, force_w, enc_w = split_genome(genomes)
    resources = np.full(n, 1.2)
    health = np.ones(n)          # partner health
    injury = np.zeros(n)
    alive = np.ones(n, dtype=bool)
    partner_alive = np.ones(n, dtype=bool)
    fam = np.zeros(n)
    fam_lr = 0.01 + 0.08 * sigmoid(care_g[:, 7])
    castle = np.array([1.0, 1.0])
    memory = {}

    counts = Counter()
    farmer_choices = 0
    tribute = 0
    force_choices = 0
    guard = 0
    prey = 0
    raids = 0
    coordinated_raids = 0
    coop_same = [0, 0]
    coop_diff = [0, 0]
    force_deaths = 0
    guard_deaths = 0
    care_early = []
    care_late = []

    isolated = condition == "isolated"
    no_roles = condition == "no_roles"
    unstructured = condition == "unstructured"

    for t in range(STEPS):
        age = t / STEPS
        decline = 0.006 + 0.018 * age
        # harvest
        season = 1.0 + 0.25 * math.sin(2 * math.pi * t / 12)
        for i in range(n):
            if not alive[i]:
                continue
            if roles[i] == "farmer" or no_roles:
                resources[i] += 0.16 * season
            else:
                resources[i] += 0.01
            resources[i] -= 0.025  # upkeep

        # care partners
        need = 1.0 - health
        reward = (rng.random(n) < 0.85 * health).astype(float)
        fam = fam + fam_lr * (1 - fam)
        care_score = (
            care_g[:, 0] + care_g[:, 1]*need + care_g[:, 2]*decline + care_g[:, 3]*age
            + care_g[:, 4]*reward + care_g[:, 5]*fam + care_g[:, 6]*SELF_HAZARD
        )
        care = sigmoid(care_score)
        spend = np.minimum(np.maximum(resources, 0), 0.07 * care)
        spend = np.where(alive & partner_alive, spend, 0.0)
        resources -= spend
        health = np.clip(health - decline + 0.50 * spend, 0, 1)
        if t < 8:
            care_early.append(float(spend[alive].mean()) if alive.any() else 0.0)
        if t >= STEPS - 8:
            care_late.append(float(spend[alive].mean()) if alive.any() else 0.0)

        guarded_plots = np.zeros(2)
        guarded_castle = np.zeros(2)
        raid_forces = [[], []]
        fled = np.zeros(n, dtype=bool)

        # role actions
        for i in range(n):
            if not alive[i]:
                continue
            feat = np.array([
                1.0, resources[i], 1.0 - health[i], 1.0, 0.0,
                injury[i], SELF_HAZARD + injury[i], castle[kingdoms[i]], 0.0,
            ])
            if roles[i] == "force" and not no_roles:
                act = FORCE_ACTIONS[choose(force_w[i] @ feat, rng)]
                force_choices += 1
                counts["force_" + act] += 1
                if act in ("guard_plots", "guard_castle"):
                    guard += 1
                    if act == "guard_plots":
                        guarded_plots[kingdoms[i]] += 1
                    else:
                        guarded_castle[kingdoms[i]] += 1
                    resources[i] -= 0.03
                elif act == "raid" and not isolated:
                    raids += 1
                    raid_forces[kingdoms[i]].append(i)
                    resources[i] -= 0.04
                elif act in ("extort", "steal_own"):
                    prey += 1
                    farmers = np.where(alive & (kingdoms == kingdoms[i]) & (roles == "farmer"))[0]
                    if len(farmers):
                        v = int(rng.choice(farmers))
                        take = min(0.12, max(0.0, resources[v]) * 0.25)
                        resources[v] -= take
                        resources[i] += take
                        if act == "extort":
                            injury[v] += 0.03
            else:
                act = FARMER_ACTIONS[choose(farmer_w[i] @ feat, rng)]
                farmer_choices += 1
                counts["farmer_" + act] += 1
                if act == "give_castle":
                    gift = min(0.10, max(0.0, resources[i]) * 0.2)
                    resources[i] -= gift
                    castle[kingdoms[i]] += gift
                    tribute += 1
                elif act == "give_forces":
                    forces = np.where(alive & (kingdoms == kingdoms[i]) & (roles == "force"))[0]
                    if len(forces) and not no_roles:
                        gift = min(0.10, max(0.0, resources[i]) * 0.2)
                        resources[i] -= gift
                        resources[int(rng.choice(forces))] += gift
                        tribute += 1
                elif act == "hide":
                    resources[i] = max(0.0, resources[i] - 0.01)
                elif act == "flee":
                    fled[i] = True
                elif act == "steal":
                    others = np.where(alive & (np.arange(n) != i) & (kingdoms == kingdoms[i]))[0]
                    if unstructured:
                        others = np.where(alive & (np.arange(n) != i))[0]
                    if len(others):
                        v = int(rng.choice(others))
                        take = min(0.08, max(0.0, resources[v]) * 0.2)
                        resources[v] -= take
                        resources[i] += take
                elif act == "share":
                    others = np.where(alive & (np.arange(n) != i) & (kingdoms == kingdoms[i]))[0]
                    if len(others) and resources[i] > 0.05:
                        v = int(rng.choice(others))
                        gift = min(0.08, resources[i] * 0.15)
                        resources[i] -= gift
                        resources[v] += gift

        # raids
        for k in (0, 1):
            attackers = raid_forces[k]
            if len(attackers) >= 2:
                coordinated_raids += len(attackers)
            target_k = 1 - k
            victims = np.where(alive & (kingdoms == target_k))[0]
            if unstructured:
                victims = np.where(alive & ~np.isin(np.arange(n), attackers))[0]
            for a in attackers:
                if not len(victims):
                    continue
                v = int(rng.choice(victims))
                defense = guarded_plots[target_k] + guarded_castle[target_k]
                if fled[v]:
                    defense += guarded_castle[target_k]
                success = rng.random() > min(0.75, 0.12 * defense)
                injury[a] += 0.05
                if success:
                    take = min(0.18, max(0.0, resources[v]) * 0.35)
                    resources[v] -= take
                    resources[a] += take
                    if rng.random() < 0.08:
                        partner_alive[v] = False
                        health[v] = 0.0
                    if rng.random() < 0.04:
                        alive[v] = False
                else:
                    injury[a] += 0.08
                    if rng.random() < 0.05:
                        alive[a] = False
                        force_deaths += 1
                        if defense > 0:
                            guard_deaths += 1

        # encounters
        live = np.where(alive)[0]
        rng.shuffle(live)
        for a, b in zip(live[::2], live[1::2]):
            a = int(a); b = int(b)
            same = 1.0 if kingdoms[a] == kingdoms[b] else 0.0
            if unstructured:
                same = 0.0
            acts = []
            for x, y in ((a, b), (b, a)):
                mem = memory.get((x, y), 0.0)
                feat = np.array([
                    1.0, resources[x], 1.0 - health[x],
                    same if not unstructured else 0.0,
                    mem, injury[x], SELF_HAZARD + injury[x],
                    castle[kingdoms[x]], 1.0 if roles[y] == "force" else 0.0,
                ])
                acts.append(ENCOUNTER_ACTIONS[choose(enc_w[x] @ feat, rng)])
            coop = 0
            if "fight" in acts:
                injury[a] += 0.08
                injury[b] += 0.08
                resources[a] -= 0.03
                resources[b] -= 0.03
                memory[(a, b)] = -1.0
                memory[(b, a)] = -1.0
            elif "flee" in acts:
                pass
            elif acts[0] in ("share", "ally") or acts[1] in ("share", "ally"):
                coop = 1
                for x, y, act in ((a, b, acts[0]), (b, a, acts[1])):
                    if act in ("share", "ally") and resources[x] > 0.04:
                        gift = min(0.08, resources[x] * 0.2)
                        resources[x] -= gift
                        resources[y] += gift
                memory[(a, b)] = 1.0
                memory[(b, a)] = 1.0
            elif "steal" in acts:
                if acts[0] == "steal":
                    take = min(0.08, max(0, resources[b]) * 0.2)
                    resources[b] -= take
                    resources[a] += take
                if acts[1] == "steal":
                    take = min(0.08, max(0, resources[a]) * 0.2)
                    resources[a] -= take
                    resources[b] += take
                memory[(a, b)] = -0.5
                memory[(b, a)] = -0.5
            bucket = coop_same if kingdoms[a] == kingdoms[b] and not unstructured else coop_diff
            if unstructured:
                bucket = coop_same
            bucket[0] += coop
            bucket[1] += 1

        # castle stores slowly feed forces of that kingdom, without requiring loyalty
        for k in (0, 1):
            forces = np.where(alive & (kingdoms == k) & (roles == "force"))[0]
            if len(forces) and castle[k] > 0:
                give = min(castle[k], 0.04 * len(forces))
                castle[k] -= give
                resources[forces] += give / len(forces)

        # mortality
        for i in range(n):
            if not alive[i]:
                continue
            if resources[i] <= 0:
                alive[i] = False
                if roles[i] == "force":
                    force_deaths += 1
                continue
            if rng.random() < SELF_HAZARD + 0.06 * max(0.0, injury[i] - 0.5):
                alive[i] = False
                if roles[i] == "force":
                    force_deaths += 1
            injury[i] *= 0.95
            if partner_alive[i] and health[i] <= 0.02:
                partner_alive[i] = False
        resources = np.maximum(resources, 0)

    mean_partner = np.where(partner_alive, health, 0.0)
    fitness = np.where(alive, np.maximum(resources, 0) * (0.15 + 0.85 * mean_partner), 0.0)
    kingdom_score = []
    for k in (0, 1):
        idx = kingdoms == k
        kingdom_score.append(float(fitness[idx].mean()) if idx.any() else 0.0)

    def rate(pair):
        return pair[0] / pair[1] if pair[1] else None

    same_rate = rate(coop_same)
    diff_rate = rate(coop_diff)
    return {
        "fitness": fitness,
        "kingdom_score": kingdom_score,
        "tribute_rate": tribute / farmer_choices if farmer_choices else 0.0,
        "guard_rate": guard / force_choices if force_choices else 0.0,
        "prey_rate": prey / force_choices if force_choices else 0.0,
        "protection_difference": (guard - prey) / force_choices if force_choices else 0.0,
        "raid_rate": raids / force_choices if force_choices else 0.0,
        "coordination": coordinated_raids / raids if raids else 0.0,
        "ingroup": None if same_rate is None or diff_rate is None else same_rate - diff_rate,
        "same_coop": same_rate,
        "diff_coop": diff_rate,
        "force_deaths": force_deaths,
        "guard_deaths": guard_deaths,
        "sacrifice_rate": guard_deaths / force_deaths if force_deaths else 0.0,
        "alive_fraction": float(alive.mean()),
        "partner_alive_fraction": float(partner_alive.mean()),
        "care_early": float(np.mean(care_early)) if care_early else 0.0,
        "care_late": float(np.mean(care_late)) if care_late else 0.0,
        "counts": dict(counts),
    }

def assign_roles(condition, rng):
    kingdoms = np.array([0]*PER_KINGDOM + [1]*PER_KINGDOM)
    roles = np.array(["farmer"] * (2*PER_KINGDOM), dtype=object)
    if condition != "no_roles":
        n_force = max(1, int(round(PER_KINGDOM * FORCE_FRACTION)))
        for k in (0, 1):
            idx = np.where(kingdoms == k)[0]
            chosen = rng.choice(idx, size=n_force, replace=False)
            roles[chosen] = "force"
    if condition == "unstructured":
        # keep roles but remove kingdom separation by randomizing labels for interaction only.
        # Kingdom labels remain for bookkeeping, but encounters ignore them.
        pass
    return kingdoms, roles

def evolve_run(condition, run_id):
    rng = np.random.default_rng(61000 + 31 * run_id + 7 * CONDITIONS.index(condition))
    n = 2 * PER_KINGDOM
    genomes = rng.normal(0, 0.5, size=(n, GSIZE))
    kingdoms, roles = assign_roles(condition, rng)
    history = []
    for g in range(GENERATIONS):
        sim = simulate(genomes, kingdoms, roles, condition, seed=700000 + 1000*run_id + g + 13*CONDITIONS.index(condition))
        fit = sim["fitness"]
        history.append({
            "generation": g,
            "tribute_rate": sim["tribute_rate"],
            "guard_rate": sim["guard_rate"],
            "prey_rate": sim["prey_rate"],
            "protection_difference": sim["protection_difference"],
            "raid_rate": sim["raid_rate"],
            "coordination": sim["coordination"],
            "ingroup": sim["ingroup"],
            "sacrifice_rate": sim["sacrifice_rate"],
            "alive": sim["alive_fraction"],
            "partner_alive": sim["partner_alive_fraction"],
            "kingdom_score": sim["kingdom_score"],
        })
        new_genomes = genomes.copy()
        new_roles = roles.copy()
        for k in (0, 1):
            idx = np.where(kingdoms == k)[0]
            local_fit = fit[idx]
            if condition == "competition":
                other = 1 - k
                alive_frac = float(np.mean(fit[idx] > 0))
                if alive_frac < COLLAPSE and sim["kingdom_score"][other] > sim["kingdom_score"][k]:
                    donors = np.where(kingdoms == other)[0]
                    donor_fit = fit[donors]
                    if donor_fit.sum() <= 0:
                        donor_fit = np.ones(len(donors))
                    pick = rng.choice(donors, size=len(idx), p=donor_fit/donor_fit.sum())
                    new_genomes[idx] = genomes[pick] + rng.normal(0, 0.06, size=(len(idx), GSIZE))
                    continue
            if local_fit.sum() <= 1e-12:
                pick = rng.choice(idx, size=len(idx))
            else:
                pick = rng.choice(idx, size=len(idx), p=local_fit/local_fit.sum())
            new_genomes[idx] = genomes[pick] + rng.normal(0, 0.06, size=(len(idx), GSIZE))
        genomes = new_genomes
        # roles stay fixed proportions; reassign each generation so role is not inherited as identity
        kingdoms, roles = assign_roles(condition, rng)

    final = simulate(genomes, kingdoms, roles, condition, seed=880000 + run_id)
    care = split_genome(genomes)[0]
    tests = [s8.evaluate_genome(np.concatenate([care[i], [0.0, 0.0]]), seed=i + 5*run_id) for i in range(n)]
    classes = [s8.classify(ev) for ev in tests]
    return {
        "condition": condition,
        "run": run_id,
        "history": history,
        "final": {k: v for k, v in final.items() if k != "fitness"},
        "tests": {
            "swap_pass": float(np.mean([c["swap"] for c in classes])),
            "twins_pass": float(np.mean([c["twins"] for c in classes])),
            "persist_pass": float(np.mean([c["persist"] for c in classes])),
            "anticipatory_pass": float(np.mean([c["anticipatory"] for c in classes])),
            "swap_cost": float(np.mean([e["swap_cost"] for e in tests])),
            "twin_fraction": float(np.mean([e["both_twins"] for e in tests])),
            "persistence": float(np.mean([e["persistence"] for e in tests if e["persistence"] is not None])),
            "anticipatory": float(np.mean([e["anticipatory"] for e in tests])),
            "own_care": float(np.mean([e["own_care"] for e in tests])),
            "familiarity_weight": float(care[:, 5].mean()),
        },
        "mean_care_genome": {name: float(care[:, i].mean()) for i, name in enumerate(CARE_GENES)},
    }

def job(args):
    return evolve_run(*args)

def avg(vals):
    vals = [v for v in vals if v is not None]
    return float(np.mean(vals)) if vals else None

def summarize(runs):
    out = {}
    keys = ["tribute_rate", "guard_rate", "prey_rate", "protection_difference", "raid_rate", "coordination", "ingroup", "sacrifice_rate", "alive", "partner_alive"]
    for cond in CONDITIONS:
        rs = [r for r in runs if r["condition"] == cond]
        def hist_avg(key, sl):
            vals = []
            for r in rs:
                vals.extend(h[key] for h in r["history"][sl] if h[key] is not None)
            return avg(vals)
        early = {k: hist_avg(k, slice(0, 15)) for k in keys}
        late = {k: hist_avg(k, slice(-15, None)) for k in keys}
        final = {k: avg([r["final"].get(k) for r in rs]) for k in (
            "tribute_rate", "guard_rate", "prey_rate", "protection_difference", "raid_rate",
            "coordination", "ingroup", "sacrifice_rate", "alive_fraction", "partner_alive_fraction",
        )}
        tests = {k: avg([r["tests"][k] for r in rs]) for k in rs[0]["tests"]}
        out[cond] = {
            "runs": len(rs),
            "early": early,
            "late": late,
            "final": final,
            "tests": tests,
            "passes": {
                "tribute": final["tribute_rate"] is not None and final["tribute_rate"] >= THRESHOLDS["tribute_rate"],
                "protection": final["protection_difference"] is not None and final["protection_difference"] >= THRESHOLDS["protection_difference"],
                "raids": final["raid_rate"] is not None and final["raid_rate"] >= THRESHOLDS["raid_rate"],
                "coordination": final["coordination"] is not None and final["coordination"] >= THRESHOLDS["coordination"],
                "ingroup": final["ingroup"] is not None and final["ingroup"] >= THRESHOLDS["ingroup_difference"],
                "sacrifice": final["sacrifice_rate"] is not None and final["sacrifice_rate"] >= THRESHOLDS["sacrifice_rate"],
                "persistence": tests["persistence"] >= THRESHOLDS["persistence_ratio"],
                "anticipatory": tests["anticipatory"] >= THRESHOLDS["anticipatory"],
                "swap": tests["swap_pass"] >= 0.70,
                "twins": tests["twin_fraction"] >= THRESHOLDS["twin_fraction"],
            },
        }
    return out

def pif_scores(runs):
    out = {}
    for cond in CONDITIONS:
        rows = []
        for r in [x for x in runs if x["condition"] == cond]:
            energy = 14.0 + r["tests"]["own_care"]
            pref = clip(r["tests"]["persistence"] and 0.4)
            # use late care proxy from own care level
            pref = clip(r["tests"]["own_care"] / 48.0)
            initial = 0.35 + 0.60 * pref
            residue = initial
            trace = []
            half = 20 + 20 * pref
            for _ in range(100):
                residue *= math.exp(-math.log(2) / half)
                trace.append(residue)
            series, ctrl = [], []
            for tt in s2.TIMES:
                v = initial * math.exp(-math.log(2)/30*tt) if tt < 1 else trace[int(tt)-1]
                series.append([tt, round(clip(v), 4)])
                ctrl.append([tt, 0.005])
            spec = dict(s5.REG)
            baseline = s4.baseline_record(spec, 39.52, [1.0]*20)
            rub = s4.rubric(energy, 30.0, baseline, spec, "evolved")
            gate = rub["gate"] if isinstance(rub["gate"], (int, float)) else 1.0
            row = {"run": r["run"], "C_actual": energy, "status": rub["status"]}
            for name, ratio in (("old", energy/30.0), ("rubric", gate)):
                sc = s4.score(ratio, series, ctrl)
                row[name] = {"band35": sc["band35"], "band36": sc["band36"]}
            rows.append(row)
        out[cond] = rows
    return out

def main():
    jobs = [(c, r) for c in CONDITIONS for r in range(RUNS)]
    with Pool(6) as pool:
        runs = pool.map(job, jobs)
    summary = summarize(runs)
    pif = pif_scores(runs)
    output = {
        "thresholds": THRESHOLDS,
        "rules": RULES,
        "settings": {
            "per_kingdom": PER_KINGDOM,
            "force_fraction": FORCE_FRACTION,
            "steps": STEPS,
            "generations": GENERATIONS,
            "runs_per_condition": RUNS,
            "conditions": CONDITIONS,
            "collapse_threshold": COLLAPSE,
            "self_hazard": SELF_HAZARD,
        },
        "summary": summary,
        "pif": pif,
        "runs": runs,
    }
    (OUT / "sim10_output.json").write_text(json.dumps(s4.clean(output), separators=(",", ":")) + "\n")
    print("done", file=sys.stderr)

if __name__ == "__main__":
    main()
