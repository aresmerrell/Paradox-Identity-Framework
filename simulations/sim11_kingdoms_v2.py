"""Sim 11 — kingdom v2: inherited roles and land, plus actionable reputation.

Sandbox only. No GitHub changes.
Baseline reshuffles roles as in sim10. Inherited conditions keep roles and plots.
Reputation adds noisy local information and evolvable responses, not fixed rules.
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
import sim10_kingdoms as s10

THRESHOLDS = dict(s10.THRESHOLDS)
THRESHOLDS.update({
    "withhold_difference": 0.05,
    "selective_guard_difference": 0.05,
    "culture_distance_ratio": 1.25,
})
RULES = dict(s10.RULES)
RULES.update({
    "withholding": "tribute rate toward forces with bad recent reputation minus tribute toward forces with good reputation <= -0.05, i.e. withholding targets extorters",
    "selective_guard": "guarding received by farmers who paid minus guarding received by farmers who did not >= 0.05",
    "culture": "mean within-run distance between the two kingdoms, divided by between-run spread of kingdom behavior, >= 1.25",
    "target_specific": "a PATIENT is retained only if partner-minus-stranger care >= 2 and the twin check passes",
})

PER_KINGDOM = s10.PER_KINGDOM
FORCE_FRACTION = s10.FORCE_FRACTION
STEPS = s10.STEPS
GENERATIONS = 150
RUNS = 3
SELF_HAZARD = s10.SELF_HAZARD
COLLAPSE = s10.COLLAPSE
FARMER_ACTIONS = list(s10.FARMER_ACTIONS)
FORCE_ACTIONS = list(s10.FORCE_ACTIONS)
ENCOUNTER_ACTIONS = list(s10.ENCOUNTER_ACTIONS)
CARE_GENES = list(s10.CARE_GENES)
BASE_FEATURES = list(s10.FEATURES)
REP_FEATURES = ["force_reputation", "payer_signal"]
CONDITIONS = ["baseline", "inherited", "reputation"]

def clip(x, lo=0.0, hi=1.0):
    return float(min(hi, max(lo, x)))

def sigmoid(x):
    return 1.0 / (1.0 + np.exp(-np.clip(x, -20, 20)))

def genome_size(reputation):
    nf = len(BASE_FEATURES) + (len(REP_FEATURES) if reputation else 0)
    return len(CARE_GENES) + (len(FARMER_ACTIONS) + len(FORCE_ACTIONS) + len(ENCOUNTER_ACTIONS)) * nf

def split(genomes, reputation):
    nf = len(BASE_FEATURES) + (len(REP_FEATURES) if reputation else 0)
    i = 0
    care = genomes[:, i:i+len(CARE_GENES)]; i += len(CARE_GENES)
    farmer = genomes[:, i:i+len(FARMER_ACTIONS)*nf].reshape(len(genomes), len(FARMER_ACTIONS), nf); i += len(FARMER_ACTIONS)*nf
    force = genomes[:, i:i+len(FORCE_ACTIONS)*nf].reshape(len(genomes), len(FORCE_ACTIONS), nf); i += len(FORCE_ACTIONS)*nf
    enc = genomes[:, i:i+len(ENCOUNTER_ACTIONS)*nf].reshape(len(genomes), len(ENCOUNTER_ACTIONS), nf)
    return care, farmer, force, enc, nf

def choose(logits, rng):
    z = logits - np.max(logits)
    p = np.exp(np.clip(z, -30, 30))
    p /= p.sum()
    return int(rng.choice(len(p), p=p))

def assign_initial(rng):
    kingdoms = np.array([0]*PER_KINGDOM + [1]*PER_KINGDOM)
    roles = np.array(["farmer"] * (2*PER_KINGDOM), dtype=object)
    n_force = max(1, int(round(PER_KINGDOM * FORCE_FRACTION)))
    for k in (0, 1):
        idx = np.where(kingdoms == k)[0]
        roles[rng.choice(idx, size=n_force, replace=False)] = "force"
    plots = np.arange(2*PER_KINGDOM)
    return kingdoms, roles, plots

def tie_plots(kingdoms, roles, plots):
    """Each force post is tied to a fixed set of farmer plots in its kingdom."""
    tied = {}
    for k in (0, 1):
        forces = np.where((kingdoms == k) & (roles == "force"))[0]
        farmers = np.where((kingdoms == k) & (roles == "farmer"))[0]
        if not len(forces):
            continue
        for j, f in enumerate(forces):
            tied[int(plots[f])] = [int(plots[x]) for x in farmers[j::len(forces)]]
    return tied

def occupants(plots):
    where = {}
    for i, p in enumerate(plots):
        where[int(p)] = i
    return where

def tied_agents(tied_by_plot, plots):
    where = occupants(plots)
    tied = {}
    for i, p in enumerate(plots):
        if int(p) in tied_by_plot:
            tied[i] = [where[q] for q in tied_by_plot[int(p)] if q in where]
    return tied

def simulate(genomes, kingdoms, roles, plots, condition, seed, tied_by_plot=None):
    reputation = condition == "reputation"
    inherited = condition in ("inherited", "reputation")
    rng = np.random.default_rng(seed)
    n = len(genomes)
    care_g, farmer_w, force_w, enc_w, nf = split(genomes, reputation)
    resources = np.full(n, 1.2)
    health = np.ones(n)
    injury = np.zeros(n)
    alive = np.ones(n, dtype=bool)
    partner_alive = np.ones(n, dtype=bool)
    fam = np.zeros(n)
    fam_lr = 0.01 + 0.08 * sigmoid(care_g[:, 7])
    castle = np.array([1.0, 1.0])
    memory = {}
    force_rep = np.zeros(n)
    paid = np.zeros(n)
    if tied_by_plot is None:
        tied_by_plot = tie_plots(kingdoms, roles, plots)
    tied = tied_agents(tied_by_plot, plots)

    farmer_choices = 0
    tribute = 0
    force_choices = 0
    guard = 0
    prey = 0
    raids = 0
    coordinated = 0
    coop_same = [0, 0]
    coop_diff = [0, 0]
    force_deaths = 0
    guard_deaths = 0
    tribute_bad = [0, 0]   # gifts to bad forces, bad forces available
    tribute_good = [0, 0]
    guard_payer = [0.0, 0]
    guard_nonpayer = [0.0, 0]
    context_bad = [0, 0]   # tribute choices, farmer choices, when local force gossip is bad
    context_good = [0, 0]
    kingdom_stats = {0: Counter(), 1: Counter()}

    for t in range(STEPS):
        age = t / STEPS
        decline = 0.006 + 0.018 * age
        season = 1.0 + 0.25 * math.sin(2 * math.pi * t / 12)
        for i in range(n):
            if not alive[i]:
                continue
            if roles[i] == "farmer":
                resources[i] += 0.16 * season
            else:
                resources[i] += 0.01
            resources[i] -= 0.025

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

        guarded = np.zeros(n)
        guarded_kingdom = np.zeros(2)
        raid_forces = [[], []]
        fled = np.zeros(n, dtype=bool)

        # gossip: noisy kingdom average of force reputation
        gossip = np.zeros(2)
        for k in (0, 1):
            fs = np.where((kingdoms == k) & (roles == "force"))[0]
            gossip[k] = float(force_rep[fs].mean()) if len(fs) else 0.0
            gossip[k] += rng.normal(0, 0.05)

        for i in range(n):
            if not alive[i]:
                continue
            base = [
                1.0, resources[i], 1.0 - health[i], 1.0, 0.0,
                injury[i], SELF_HAZARD + injury[i], castle[kingdoms[i]], 0.0,
            ]
            if reputation:
                if roles[i] == "farmer":
                    base += [gossip[kingdoms[i]], 0.0]
                else:
                    tied_ids = tied.get(i, [])
                    payer = float(np.mean(paid[tied_ids])) if tied_ids else 0.0
                    base += [force_rep[i], payer]
            feat = np.array(base)
            k = int(kingdoms[i])
            if roles[i] == "force":
                act = FORCE_ACTIONS[choose(force_w[i] @ feat, rng)]
                force_choices += 1
                kingdom_stats[k]["force"] += 1
                if act in ("guard_plots", "guard_castle"):
                    guard += 1
                    kingdom_stats[k]["guard"] += 1
                    resources[i] -= 0.03
                    guarded_kingdom[k] += 1
                    targets = tied.get(i, []) if inherited else list(np.where((kingdoms == k) & (roles == "farmer"))[0])
                    for v in targets:
                        weight = 1.0
                        if reputation:
                            # evolvable selectivity: last weight on payer signal for this guard action
                            wsel = force_w[i, FORCE_ACTIONS.index(act), -1]
                            weight = float(sigmoid(wsel * (paid[v] - 0.5) * 2))
                            weight = 0.25 + 1.5 * weight
                        guarded[v] += weight
                        if paid[v] > 0.2:
                            guard_payer[0] += weight
                            guard_payer[1] += 1
                        else:
                            guard_nonpayer[0] += weight
                            guard_nonpayer[1] += 1
                    force_rep[i] = clip(0.9 * force_rep[i] + 0.2, -1, 1)
                elif act == "raid":
                    raids += 1
                    kingdom_stats[k]["raid"] += 1
                    raid_forces[k].append(i)
                    resources[i] -= 0.04
                    force_rep[i] = clip(0.9 * force_rep[i] - 0.15, -1, 1)
                elif act in ("extort", "steal_own"):
                    prey += 1
                    kingdom_stats[k]["prey"] += 1
                    farmers = tied.get(i, []) if inherited else list(np.where(alive & (kingdoms == k) & (roles == "farmer"))[0])
                    farmers = [v for v in farmers if alive[v]]
                    if farmers:
                        v = int(rng.choice(farmers))
                        take = min(0.12, max(0.0, resources[v]) * 0.25)
                        resources[v] -= take
                        resources[i] += take
                        if act == "extort":
                            injury[v] += 0.03
                    force_rep[i] = clip(0.9 * force_rep[i] - 0.25, -1, 1)
            else:
                act = FARMER_ACTIONS[choose(farmer_w[i] @ feat, rng)]
                farmer_choices += 1
                kingdom_stats[k]["farmer"] += 1
                if reputation:
                    paid_now = act in ("give_castle", "give_forces")
                    if gossip[k] < -0.05:
                        context_bad[0] += int(paid_now)
                        context_bad[1] += 1
                    elif gossip[k] > 0.05:
                        context_good[0] += int(paid_now)
                        context_good[1] += 1
                if act in ("give_castle", "give_forces"):
                    tribute += 1
                    kingdom_stats[k]["tribute"] += 1
                    gift = min(0.10, max(0.0, resources[i]) * 0.2)
                    if act == "give_castle":
                        resources[i] -= gift
                        castle[k] += gift
                        paid[i] = clip(0.85 * paid[i] + 0.3, 0, 1)
                    else:
                        forces = np.where(alive & (kingdoms == k) & (roles == "force"))[0]
                        if len(forces):
                            if reputation:
                                reps = force_rep[forces] + rng.normal(0, 0.05, size=len(forces))
                                wsel = farmer_w[i, FARMER_ACTIONS.index("give_forces"), -2]
                                logits = wsel * reps
                                logits = logits - logits.max()
                                p = np.exp(np.clip(logits, -20, 20))
                                p /= p.sum()
                                target = int(rng.choice(forces, p=p))
                                tribute_bad[1] += int(np.sum(force_rep[forces] < -0.05))
                                tribute_good[1] += int(np.sum(force_rep[forces] > 0.05))
                                if force_rep[target] < -0.05:
                                    tribute_bad[0] += 1
                                elif force_rep[target] > 0.05:
                                    tribute_good[0] += 1
                            else:
                                target = int(rng.choice(forces))
                            resources[i] -= gift
                            resources[target] += gift
                            paid[i] = clip(0.85 * paid[i] + 0.3, 0, 1)
                elif act == "hide":
                    resources[i] = max(0.0, resources[i] - 0.01)
                    paid[i] *= 0.9
                elif act == "flee":
                    fled[i] = True
                elif act == "steal":
                    others = np.where(alive & (np.arange(n) != i) & (kingdoms == k))[0]
                    if len(others):
                        v = int(rng.choice(others))
                        take = min(0.08, max(0.0, resources[v]) * 0.2)
                        resources[v] -= take
                        resources[i] += take
                elif act == "share":
                    others = np.where(alive & (np.arange(n) != i) & (kingdoms == k))[0]
                    if len(others) and resources[i] > 0.05:
                        v = int(rng.choice(others))
                        gift = min(0.08, resources[i] * 0.15)
                        resources[i] -= gift
                        resources[v] += gift
                else:
                    paid[i] *= 0.95

        for k in (0, 1):
            attackers = raid_forces[k]
            if len(attackers) >= 2:
                coordinated += len(attackers)
            target_k = 1 - k
            victims = np.where(alive & (kingdoms == target_k))[0]
            for a in attackers:
                if not len(victims):
                    continue
                v = int(rng.choice(victims))
                defense = guarded_kingdom[target_k] + guarded[v]
                if fled[v]:
                    defense += guarded_kingdom[target_k]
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

        live = np.where(alive)[0]
        rng.shuffle(live)
        for a, b in zip(live[::2], live[1::2]):
            a = int(a); b = int(b)
            same = 1.0 if kingdoms[a] == kingdoms[b] else 0.0
            acts = []
            for x, y in ((a, b), (b, a)):
                mem = memory.get((x, y), 0.0)
                base = [
                    1.0, resources[x], 1.0 - health[x], same, mem,
                    injury[x], SELF_HAZARD + injury[x], castle[kingdoms[x]],
                    1.0 if roles[y] == "force" else 0.0,
                ]
                if reputation:
                    base += [force_rep[y] if roles[y] == "force" else 0.0, paid[y]]
                feat = np.array(base)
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
                    take = min(0.08, max(0.0, resources[b]) * 0.2)
                    resources[b] -= take
                    resources[a] += take
                if acts[1] == "steal":
                    take = min(0.08, max(0.0, resources[a]) * 0.2)
                    resources[a] -= take
                    resources[b] += take
            bucket = coop_same if kingdoms[a] == kingdoms[b] else coop_diff
            bucket[0] += coop
            bucket[1] += 1

        for k in (0, 1):
            forces = np.where(alive & (kingdoms == k) & (roles == "force"))[0]
            if len(forces) and castle[k] > 0:
                give = min(castle[k], 0.04 * len(forces))
                castle[k] -= give
                resources[forces] += give / len(forces)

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
    if inherited:
        for f, farmers in tied.items():
            if not len(farmers):
                continue
            future = float(np.mean([fitness[v] for v in farmers]))
            fitness[f] = fitness[f] + 0.5 * future

    kingdom_score = []
    kingdom_behavior = []
    for k in (0, 1):
        idx = kingdoms == k
        kingdom_score.append(float(fitness[idx].mean()))
        st = kingdom_stats[k]
        trib = st["tribute"] / st["farmer"] if st["farmer"] else 0.0
        prot = (st["guard"] - st["prey"]) / st["force"] if st["force"] else 0.0
        raid = st["raid"] / st["force"] if st["force"] else 0.0
        kingdom_behavior.append([trib, prot, raid])

    def rate(pair):
        return pair[0] / pair[1] if pair[1] else None

    same_rate = rate(coop_same)
    diff_rate = rate(coop_diff)
    bad_rate = tribute_bad[0] / tribute_bad[1] if tribute_bad[1] else None
    good_rate = tribute_good[0] / tribute_good[1] if tribute_good[1] else None
    withhold = None if bad_rate is None or good_rate is None else bad_rate - good_rate
    ctx_bad = context_bad[0] / context_bad[1] if context_bad[1] else None
    ctx_good = context_good[0] / context_good[1] if context_good[1] else None
    withhold_context = None if ctx_bad is None or ctx_good is None else ctx_bad - ctx_good
    pay_guard = guard_payer[0] / guard_payer[1] if guard_payer[1] else None
    non_guard = guard_nonpayer[0] / guard_nonpayer[1] if guard_nonpayer[1] else None
    selective = None if pay_guard is None or non_guard is None else pay_guard - non_guard
    return {
        "fitness": fitness,
        "kingdom_score": kingdom_score,
        "kingdom_behavior": kingdom_behavior,
        "tribute_rate": tribute / farmer_choices if farmer_choices else 0.0,
        "guard_rate": guard / force_choices if force_choices else 0.0,
        "prey_rate": prey / force_choices if force_choices else 0.0,
        "protection_difference": (guard - prey) / force_choices if force_choices else 0.0,
        "raid_rate": raids / force_choices if force_choices else 0.0,
        "coordination": coordinated / raids if raids else 0.0,
        "ingroup": None if same_rate is None or diff_rate is None else same_rate - diff_rate,
        "force_deaths": force_deaths,
        "guard_deaths": guard_deaths,
        "sacrifice_rate": guard_deaths / force_deaths if force_deaths else 0.0,
        "alive_fraction": float(alive.mean()),
        "partner_alive_fraction": float(partner_alive.mean()),
        "withhold_difference": withhold,
        "withhold_context": withhold_context,
        "selective_guard_difference": selective,
        "tribute_bad": tribute_bad,
        "tribute_good": tribute_good,
        "productivity": float(np.mean(health[partner_alive])) if partner_alive.any() else 0.0,
    }

def evolve_custom(condition, run_id):
    rng = np.random.default_rng(81000 + 31 * run_id + 7 * CONDITIONS.index(condition))
    n = 2 * PER_KINGDOM
    reputation = condition == "reputation"
    genomes = rng.normal(0, 0.5, size=(n, genome_size(reputation)))
    kingdoms, roles, plots = assign_initial(rng)
    tied_by_plot = tie_plots(kingdoms, roles, plots)
    history = []
    replacements = 0
    for g in range(GENERATIONS):
        sim = simulate(genomes, kingdoms, roles, plots, condition, seed=900000 + 1000*run_id + g + 13*CONDITIONS.index(condition), tied_by_plot=tied_by_plot)
        fit = sim["fitness"]
        kb = sim["kingdom_behavior"]
        dist = float(np.linalg.norm(np.array(kb[0]) - np.array(kb[1])))
        replaced = False
        new_genomes = genomes.copy()
        for k in (0, 1):
            idx = np.where(kingdoms == k)[0]
            other = 1 - k
            alive_frac = float(np.mean(fit[idx] > 0))
            collapse = alive_frac < COLLAPSE and sim["kingdom_score"][other] > sim["kingdom_score"][k]
            if collapse:
                replaced = True
                replacements += 1
            # Slots keep their role and plot. Offspring inherit that post.
            # Parents are drawn from the same role, so the 85/15 split cannot drift away.
            for role in ("farmer", "force"):
                slots = idx[roles[idx] == role]
                if not len(slots):
                    continue
                if collapse:
                    pool = np.where((kingdoms == other) & (roles == role))[0]
                else:
                    pool = idx[roles[idx] == role]
                if not len(pool):
                    pool = slots
                local_fit = fit[pool]
                if local_fit.sum() <= 1e-12:
                    pick = rng.choice(pool, size=len(slots))
                else:
                    pick = rng.choice(pool, size=len(slots), p=local_fit/local_fit.sum())
                new_genomes[slots] = genomes[pick] + rng.normal(0, 0.06, size=(len(slots), genomes.shape[1]))
        genomes = new_genomes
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
            "kingdom_behavior": kb,
            "culture_distance": dist,
            "replaced": replaced,
            "productivity": sim["productivity"],
            "withhold_difference": sim["withhold_difference"],
            "withhold_context": sim["withhold_context"],
            "selective_guard_difference": sim["selective_guard_difference"],
            "force_count": int(np.sum(roles == "force")),
        })
    final = simulate(genomes, kingdoms, roles, plots, condition, seed=990000 + run_id, tied_by_plot=tied_by_plot)
    care = split(genomes, reputation)[0]
    packed = package(condition, run_id, history, final, care, replacements, kingdoms, roles)
    packed["agent_tests"] = packed.pop("_agent_tests")
    return packed

def package(condition, run_id, history, final, care, replacements, kingdoms, roles):
    n = len(care)
    tests = []
    for i in range(n):
        ev = s8.evaluate_genome(np.concatenate([care[i], [0.0, 0.0]]), seed=i + 5*run_id)
        tests.append(ev)
    classes = [s8.classify(ev) for ev in tests]
    # target-specific: partner care advantage and twin preference
    specific = []
    agent_tests = []
    for ev in tests:
        swap_ok = ev["swap_cost"] >= 2.0 and ev["swap_scar"] >= 0.25
        twin_ok = ev["both_twins"] == 1
        specific.append(swap_ok and twin_ok)
        agent_tests.append({
            "own_care": ev["own_care"],
            "swap_cost": ev["swap_cost"],
            "swap_scar": ev["swap_scar"],
            "both_twins": ev["both_twins"],
            "swap_ok": swap_ok,
            "twin_ok": twin_ok,
        })
    return {
        "condition": condition,
        "run": run_id,
        "history": history,
        "replacements": replacements,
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
            "target_specific_fraction": float(np.mean(specific)),
            "swap_scar": float(np.mean([e["swap_scar"] for e in tests])),
        },
        "mean_care_genome": {name: float(care[:, i].mean()) for i, name in enumerate(CARE_GENES)},
        "role_counts": dict(Counter(roles.tolist())),
        "_agent_tests": agent_tests,
    }

_S10I = None

def instrumented_sim10():
    global _S10I
    if _S10I is not None:
        return _S10I
    import types
    src = (HERE / "sim10_kingdoms.py").read_text()
    src = src.replace("    counts = Counter()\n", "    counts = Counter()\n    kingdom_stats = {0: Counter(), 1: Counter()}\n", 1)
    src = src.replace(
        '''                counts["force_" + act] += 1
                if act in ("guard_plots", "guard_castle"):
                    guard += 1
''',
        '''                counts["force_" + act] += 1
                kingdom_stats[int(kingdoms[i])]["force"] += 1
                if act in ("guard_plots", "guard_castle"):
                    guard += 1
                    kingdom_stats[int(kingdoms[i])]["guard"] += 1
''', 1)
    src = src.replace(
        '''                elif act == "raid" and not isolated:
                    raids += 1
''',
        '''                elif act == "raid" and not isolated:
                    raids += 1
                    kingdom_stats[int(kingdoms[i])]["raid"] += 1
''', 1)
    src = src.replace(
        '''                elif act in ("extort", "steal_own"):
                    prey += 1
''',
        '''                elif act in ("extort", "steal_own"):
                    prey += 1
                    kingdom_stats[int(kingdoms[i])]["prey"] += 1
''', 1)
    src = src.replace(
        '''                counts["farmer_" + act] += 1
''',
        '''                counts["farmer_" + act] += 1
                kingdom_stats[int(kingdoms[i])]["farmer"] += 1
''', 1)
    src = src.replace(
        '''                    castle[kingdoms[i]] += gift
                    tribute += 1
''',
        '''                    castle[kingdoms[i]] += gift
                    tribute += 1
                    kingdom_stats[int(kingdoms[i])]["tribute"] += 1
''', 1)
    src = src.replace(
        '''                        resources[int(rng.choice(forces))] += gift
                        tribute += 1
''',
        '''                        resources[int(rng.choice(forces))] += gift
                        tribute += 1
                        kingdom_stats[int(kingdoms[i])]["tribute"] += 1
''', 1)
    src = src.replace(
        '''        "counts": dict(counts),
    }
''',
        '''        "counts": dict(counts),
        "kingdom_behavior": [
            [
                (kingdom_stats[k]["tribute"] / kingdom_stats[k]["farmer"] if kingdom_stats[k]["farmer"] else 0.0),
                ((kingdom_stats[k]["guard"] - kingdom_stats[k]["prey"]) / kingdom_stats[k]["force"] if kingdom_stats[k]["force"] else 0.0),
                (kingdom_stats[k]["raid"] / kingdom_stats[k]["force"] if kingdom_stats[k]["force"] else 0.0),
            ]
            for k in (0, 1)
        ],
        "productivity": float(np.mean(health[partner_alive])) if partner_alive.any() else 0.0,
    }
''', 1)
    mod = types.ModuleType("sim10_instrumented")
    mod.__file__ = str(HERE / "sim10_kingdoms.py")
    exec(compile(src, str(HERE / "sim10_kingdoms.py"), "exec"), mod.__dict__)
    _S10I = mod
    return mod

def baseline_run(run_id):
    s = instrumented_sim10()
    condition = "competition"
    rng = np.random.default_rng(61000 + 31 * run_id + 7 * s.CONDITIONS.index(condition))
    n = 2 * PER_KINGDOM
    genomes = rng.normal(0, 0.5, size=(n, s.GSIZE))
    kingdoms, roles = s.assign_roles(condition, rng)
    history = []
    replacements = 0
    for g in range(GENERATIONS):
        sim = s.simulate(genomes, kingdoms, roles, condition, seed=700000 + 1000*run_id + g + 13*s.CONDITIONS.index(condition))
        fit = sim["fitness"]
        kb = sim["kingdom_behavior"]
        dist = float(np.linalg.norm(np.array(kb[0]) - np.array(kb[1])))
        replaced = False
        new_genomes = genomes.copy()
        for k in (0, 1):
            idx = np.where(kingdoms == k)[0]
            local_fit = fit[idx]
            other = 1 - k
            alive_frac = float(np.mean(fit[idx] > 0))
            if alive_frac < COLLAPSE and sim["kingdom_score"][other] > sim["kingdom_score"][k]:
                donors = np.where(kingdoms == other)[0]
                donor_fit = fit[donors]
                if donor_fit.sum() <= 0:
                    donor_fit = np.ones(len(donors))
                pick = rng.choice(donors, size=len(idx), p=donor_fit/donor_fit.sum())
                new_genomes[idx] = genomes[pick] + rng.normal(0, 0.06, size=(len(idx), s.GSIZE))
                replaced = True
                replacements += 1
                continue
            if local_fit.sum() <= 1e-12:
                pick = rng.choice(idx, size=len(idx))
            else:
                pick = rng.choice(idx, size=len(idx), p=local_fit/local_fit.sum())
            new_genomes[idx] = genomes[pick] + rng.normal(0, 0.06, size=(len(idx), s.GSIZE))
        genomes = new_genomes
        kingdoms, roles = s.assign_roles(condition, rng)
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
            "kingdom_behavior": kb,
            "culture_distance": dist,
            "replaced": replaced,
            "productivity": sim["productivity"],
        })
    final = s.simulate(genomes, kingdoms, roles, condition, seed=880000 + run_id)
    care = s.split_genome(genomes)[0]
    tests = [s8.evaluate_genome(np.concatenate([care[i], [0.0, 0.0]]), seed=i + 5*run_id) for i in range(n)]
    classes = [s8.classify(ev) for ev in tests]
    agent_tests = []
    specific = []
    for ev in tests:
        swap_ok = ev["swap_cost"] >= 2.0 and ev["swap_scar"] >= 0.25
        twin_ok = ev["both_twins"] == 1
        specific.append(swap_ok and twin_ok)
        agent_tests.append({
            "own_care": ev["own_care"],
            "swap_cost": ev["swap_cost"],
            "swap_scar": ev["swap_scar"],
            "both_twins": ev["both_twins"],
            "swap_ok": swap_ok,
            "twin_ok": twin_ok,
        })
    return {
        "condition": "baseline",
        "run": run_id,
        "history": history,
        "replacements": replacements,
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
            "target_specific_fraction": float(np.mean(specific)),
            "swap_scar": float(np.mean([e["swap_scar"] for e in tests])),
        },
        "mean_care_genome": {name: float(care[:, i].mean()) for i, name in enumerate(CARE_GENES)},
        "agent_tests": agent_tests,
        "note": "sim10 competition rerun with the same seeds; roles reshuffled each generation",
    }

def job(args):
    condition, run_id = args
    if condition == "baseline":
        return baseline_run(run_id)
    return evolve_custom(condition, run_id)

def avg(vals):
    vals = [v for v in vals if v is not None]
    return float(np.mean(vals)) if vals else None

def band_for(own_care):
    energy = 14.0 + own_care
    pref = clip(own_care / 80.0)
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
    row = {"C_actual": energy, "status": rub["status"]}
    for name, ratio in (("old", energy/30.0), ("rubric", gate)):
        sc = s4.score(ratio, series, ctrl)
        row[name] = {"band35": sc["band35"], "band36": sc["band36"]}
    return row

def culture_stats(rs):
    within_vals = []
    for r in rs:
        for h in r["history"]:
            if h.get("culture_distance") is not None:
                within_vals.append(h["culture_distance"])
    within = avg(within_vals)
    between_vals = []
    gens = len(rs[0]["history"])
    for g in range(gens):
        vecs = []
        for r in rs:
            kb = r["history"][g].get("kingdom_behavior")
            if kb is None:
                continue
            vecs.append(np.array(kb[0], dtype=float))
            vecs.append(np.array(kb[1], dtype=float))
        for i in range(len(rs)):
            for j in range(i+1, len(rs)):
                a0 = rs[i]["history"][g].get("kingdom_behavior")
                a1 = rs[j]["history"][g].get("kingdom_behavior")
                if a0 is None or a1 is None:
                    continue
                between_vals.append(float(np.linalg.norm(np.array(a0[0]) - np.array(a1[0]))))
                between_vals.append(float(np.linalg.norm(np.array(a0[1]) - np.array(a1[1]))))
    between = avg(between_vals)
    ratio = None if not between or between < 1e-9 else within / between
    windows = {}
    for name, sl in (("early", slice(0, 15)), ("mid", slice(60, 90)), ("late", slice(-15, None))):
        w = []
        for r in rs:
            for h in r["history"][sl]:
                if h.get("culture_distance") is not None:
                    w.append(h["culture_distance"])
        windows[name] = avg(w)
    # before any replacement in that run
    before = []
    after = []
    split_cultures = 0
    split_total = 0
    for r in rs:
        seen = False
        for h in r["history"]:
            if h.get("replaced"):
                seen = True
            if h.get("culture_distance") is None:
                continue
            (after if seen else before).append(h["culture_distance"])
            kb = h.get("kingdom_behavior")
            if kb is not None:
                split_total += 1
                p0, p1 = kb[0][1], kb[1][1]
                if (p0 >= 0.05 and p1 <= -0.05) or (p1 >= 0.05 and p0 <= -0.05):
                    split_cultures += 1
    return {
        "within": within,
        "between_run": between,
        "ratio": ratio,
        "windows": windows,
        "before_replacement": avg(before),
        "after_replacement": avg(after),
        "opposite_protection_fraction": (split_cultures / split_total) if split_total else None,
    }

def summarize(runs):
    out = {}
    keys = ["tribute_rate", "guard_rate", "prey_rate", "protection_difference", "raid_rate", "coordination", "ingroup", "sacrifice_rate", "culture_distance", "productivity", "withhold_difference", "withhold_context", "selective_guard_difference"]
    for cond in CONDITIONS:
        rs = [r for r in runs if r["condition"] == cond]
        def hist_avg(key, sl):
            vals = []
            for r in rs:
                for h in r["history"][sl]:
                    if key in h and h[key] is not None:
                        vals.append(h[key])
            return avg(vals)
        early = {k: hist_avg(k, slice(0, 15)) for k in keys}
        late = {k: hist_avg(k, slice(-15, None)) for k in keys}
        final = {}
        for k in ("tribute_rate", "guard_rate", "prey_rate", "protection_difference", "raid_rate", "coordination", "ingroup", "sacrifice_rate", "alive_fraction", "partner_alive_fraction", "productivity", "withhold_difference", "withhold_context", "selective_guard_difference"):
            final[k] = avg([r["final"].get(k) for r in rs])
        tests = {k: avg([r["tests"].get(k) for r in rs]) for k in rs[0]["tests"]}
        repl = avg([r["replacements"] for r in rs])
        cult = culture_stats(rs)
        out[cond] = {
            "runs": len(rs),
            "early": early,
            "late": late,
            "final": final,
            "tests": tests,
            "replacements": repl,
            "replacement_counts": [r["replacements"] for r in rs],
            "culture": cult,
            "role_counts": [r.get("role_counts") for r in rs],
        }
        f = final
        out[cond]["passes"] = {
            "tribute": f["tribute_rate"] is not None and f["tribute_rate"] >= THRESHOLDS["tribute_rate"],
            "protection": f["protection_difference"] is not None and f["protection_difference"] >= THRESHOLDS["protection_difference"],
            "raids": f["raid_rate"] is not None and f["raid_rate"] >= THRESHOLDS["raid_rate"],
            "coordination": f["coordination"] is not None and f["coordination"] >= THRESHOLDS["coordination"],
            "ingroup": f["ingroup"] is not None and f["ingroup"] >= THRESHOLDS["ingroup_difference"],
            "sacrifice": f["sacrifice_rate"] is not None and f["sacrifice_rate"] >= THRESHOLDS["sacrifice_rate"],
            "persistence": tests["persistence"] >= THRESHOLDS["persistence_ratio"],
            "anticipatory": tests["anticipatory"] >= THRESHOLDS["anticipatory"],
            "swap": tests["swap_pass"] >= 0.70,
            "twins": tests["twin_fraction"] >= THRESHOLDS["twin_fraction"],
            "withholding": f.get("withhold_difference") is not None and f["withhold_difference"] <= -THRESHOLDS["withhold_difference"],
            "selective_guard": f.get("selective_guard_difference") is not None and f["selective_guard_difference"] >= THRESHOLDS["selective_guard_difference"],
            "culture": cult["ratio"] is not None and cult["ratio"] >= THRESHOLDS["culture_distance_ratio"],
        }
    return out

def pif_scores(runs):
    out = {}
    for cond in CONDITIONS:
        reps = []
        agents = []
        for r in [x for x in runs if x["condition"] == cond]:
            row = band_for(r["tests"]["own_care"])
            row["run"] = r["run"]
            row["swap_cost"] = r["tests"].get("swap_cost")
            row["swap_scar"] = r["tests"].get("swap_scar")
            row["twin_fraction"] = r["tests"].get("twin_fraction")
            row["target_specific_fraction"] = r["tests"].get("target_specific_fraction")
            patient = row["rubric"]["band35"] == "PATIENT"
            # run representative retained only if the run's mean swap cost and scar pass and twins pass
            retained = bool(
                patient
                and (r["tests"].get("swap_cost") or 0) >= 2
                and (r["tests"].get("swap_scar") or 0) >= 0.25
                and (r["tests"].get("twin_fraction") or 0) >= 0.70
            )
            row["patient_retained_after_target_check"] = retained
            row["false_patient_removed"] = bool(patient and not retained)
            reps.append(row)
            for i, ev in enumerate(r.get("agent_tests") or []):
                a = band_for(ev["own_care"])
                a["run"] = r["run"]
                a["agent"] = i
                a["swap_cost"] = ev["swap_cost"]
                a["swap_scar"] = ev["swap_scar"]
                a["both_twins"] = ev["both_twins"]
                ap = a["rubric"]["band35"] == "PATIENT"
                ok = bool(ev["swap_ok"] and ev["twin_ok"])
                a["target_specific"] = ok
                a["patient_retained_after_target_check"] = bool(ap and ok)
                a["false_patient_removed"] = bool(ap and not ok)
                agents.append(a)
        def count(rows, key, value=True):
            return sum(1 for x in rows if x.get(key) == value)
        out[cond] = {
            "representatives": reps,
            "representative_patient": sum(1 for x in reps if x["rubric"]["band35"] == "PATIENT"),
            "representative_removed": count(reps, "false_patient_removed"),
            "representative_retained": count(reps, "patient_retained_after_target_check"),
            "agents": len(agents),
            "agent_patient": sum(1 for x in agents if x["rubric"]["band35"] == "PATIENT"),
            "agent_removed": count(agents, "false_patient_removed"),
            "agent_retained": count(agents, "patient_retained_after_target_check"),
            "agent_bands": {
                band: sum(1 for x in agents if x["rubric"]["band35"] == band)
                for band in sorted({x["rubric"]["band35"] for x in agents})
            },
            "agent_bands36": {
                band: sum(1 for x in agents if x["rubric"]["band36"] == band)
                for band in sorted({x["rubric"]["band36"] for x in agents})
            },
        }
    return out

def main():
    jobs = [(c, r) for c in CONDITIONS for r in range(RUNS)]
    with Pool(6) as pool:
        runs = pool.map(job, jobs)
    summary = summarize(runs)
    pif = pif_scores(runs)
    # drop bulky per-agent rows from stored runs? keep compact agent tests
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
        },
        "summary": summary,
        "pif": pif,
        "runs": runs,
    }
    (OUT / "sim11_output.json").write_text(json.dumps(s4.clean(output), separators=(",", ":")) + "\n")
    print("done", file=sys.stderr)

if __name__ == "__main__":
    main()
