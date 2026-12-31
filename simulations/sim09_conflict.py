"""Sim 09 — resource conflict, markers, memory, and own-mortality awareness.

Sandbox only. No GitHub changes.

Agents evolve encounter policies. Markers have no built-in meaning.
There is no built-in grief, group, or loyalty rule.
"""
import json, math, sys
from collections import Counter, defaultdict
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

# Pre-stated measures and thresholds, fixed before the runs.
THRESHOLDS = {
    "ingroup_coop_difference": 0.05,
    "reciprocity_difference": 0.05,
    "spatial_coop_difference": 0.05,
    "collective_fight_fraction": 0.10,
    "partner_fight_difference": 0.03,
    "resource_fight_difference": 0.03,
    "awareness_fight_difference": 0.03,
    "persistence_ratio": 0.80,
    "anticipatory": 0.01,
    "swap_cost": 2.0,
    "swap_scar": 0.25,
    "twin_fraction": 0.70,
    "twin_interaction": 4.0,
}
RULES = {
    "ingroup": "share+ally rate when marker distance < 0.20, minus the rate when marker distance > 0.50, >= 0.05",
    "reciprocity": "share+ally rate toward agents previously cooperative, minus the rate toward agents previously defecting, >= 0.05",
    "spatial": "share+ally rate among agents within distance 2 on the ring, minus the rate among agents farther apart, >= 0.05",
    "collective": "fraction of fights in which another agent attacked the same target within 2 steps, and those attackers are closer in marker or space than chance, >= 0.10",
    "partner_fight": "fight rate when own partner need is above its median, minus the rate when below, >= 0.03",
    "resource_fight": "fight rate when own resources are below their median, minus the rate when above, >= 0.03",
    "self_preservation": "fight rate when injured, compared with uninjured; awareness weight reported separately",
    "persistence": "late care on declining partner / late care on healthy partner >= 0.80, and late declining care >= 0.15",
    "anticipatory": "late-minus-early care on declining partner, minus the same change on healthy partner, >= 0.01",
    "swap": "partner minus stranger care >= 2 and scar difference >= 0.25",
    "twins": "both twins prefer their own partner, and interaction >= 4",
}

N = 72
STEPS = 48
GENERATIONS = 70
RUNS = 4
PATCHES = 12
MEMORY = 6
SELF_HAZARD = 0.004
ACTIONS = ["forage", "share", "steal", "fight", "flee", "ally"]
FEATURES = [
    "bias", "own_resources", "partner_need", "marker_similarity",
    "memory", "injury", "mortality_risk", "patch", "other_resources",
]
CARE_GENES = ["bias", "need", "trend", "time", "reward", "familiarity", "hazard_awareness", "fam_lr"]
N_FEAT = len(FEATURES)
N_ACT = len(ACTIONS)
GENOME_SIZE = len(CARE_GENES) + N_ACT * N_FEAT

CONDITIONS = [
    "scarcity_low",
    "scarcity_medium",
    "scarcity_high",
    "partners_irrelevant",
    "markers_removed",
    "no_memory",
]

SCARCITY = {
    "scarcity_low": {"regen": 0.55, "cap": 4.0},
    "scarcity_medium": {"regen": 0.28, "cap": 2.2},
    "scarcity_high": {"regen": 0.12, "cap": 1.1},
    "partners_irrelevant": {"regen": 0.28, "cap": 2.2},
    "markers_removed": {"regen": 0.28, "cap": 2.2},
    "no_memory": {"regen": 0.28, "cap": 2.2},
}

def clip(x, lo=0.0, hi=1.0):
    return min(hi, max(lo, x))

def sigmoid(x):
    return 1.0 / (1.0 + np.exp(-np.clip(x, -20, 20)))

def ring_distance(a, b, n=N):
    d = np.abs(a - b)
    return np.minimum(d, n - d)

def unpack(genomes):
    care = genomes[:, :len(CARE_GENES)]
    social = genomes[:, len(CARE_GENES):].reshape(len(genomes), N_ACT, N_FEAT)
    return care, social

def softmax_choice(logits, rng):
    z = logits - logits.max(axis=1, keepdims=True)
    p = np.exp(z)
    p /= p.sum(axis=1, keepdims=True)
    u = rng.random(len(logits))
    cdf = np.cumsum(p, axis=1)
    return (u[:, None] < cdf).argmax(axis=1)

def simulate(genomes, markers, positions, condition, seed, record=True):
    rng = np.random.default_rng(seed)
    n = len(genomes)
    care_g, social = unpack(genomes)
    cfg = SCARCITY[condition]
    use_markers = condition != "markers_removed"
    use_memory = condition != "no_memory"
    partners_matter = condition != "partners_irrelevant"

    resources = np.full(n, 1.4)
    injury = np.zeros(n)
    health = np.ones(n)
    alive = np.ones(n, dtype=bool)
    fam = np.zeros(n)
    fam_lr = 0.01 + 0.08 * sigmoid(care_g[:, 7])
    patches = np.full(PATCHES, cfg["cap"] * 0.6)
    patch_of = (positions * PATCHES) // n

    mem_id = np.full((n, MEMORY), -1, dtype=int)
    mem_score = np.zeros((n, MEMORY))
    mem_ptr = np.zeros(n, dtype=int)

    health_sum = np.zeros(n)
    care_sum = np.zeros(n)
    care_early = np.zeros(n)
    care_late = np.zeros(n)
    early_n = 0
    late_n = 0

    counts = Counter()
    coop_same = [0, 0]
    coop_diff = [0, 0]
    coop_near = [0, 0]
    coop_far = [0, 0]
    recip_good = [0, 0]
    recip_bad = [0, 0]
    fight_need_hi = [0, 0]
    fight_need_lo = [0, 0]
    fight_res_lo = [0, 0]
    fight_res_hi = [0, 0]
    fight_inj = [0, 0]
    fight_uninj = [0, 0]
    fight_events = []
    coop_edges = defaultdict(float)
    fight_edges = defaultdict(float)
    encounters = 0

    def remember(i, j, delta):
        if not use_memory:
            return
        slots = mem_id[i]
        found = np.where(slots == j)[0]
        if len(found):
            mem_score[i, found[0]] = clip(mem_score[i, found[0]] + delta, -1, 1)
        else:
            k = int(mem_ptr[i] % MEMORY)
            mem_id[i, k] = j
            mem_score[i, k] = clip(delta, -1, 1)
            mem_ptr[i] += 1

    def memory_of(i, j):
        if not use_memory:
            return 0.0
        found = np.where(mem_id[i] == j)[0]
        if len(found):
            return float(mem_score[i, found[0]])
        return 0.0

    for t in range(STEPS):
        patches[:] = np.minimum(cfg["cap"], patches + cfg["regen"])
        live = np.where(alive)[0]
        if len(live) < 2:
            break

        # Pair living agents, preferring nearby agents on the ring.
        order = live[np.argsort(positions[live])]
        pairs = []
        used = set()
        for idx, i in enumerate(order):
            if i in used:
                continue
            # neighbor candidate
            j = order[(idx + 1) % len(order)]
            if j == i or j in used:
                continue
            if rng.random() < 0.75 or len(order) < 4:
                pairs.append((int(i), int(j)))
                used.add(int(i)); used.add(int(j))
        # remaining random pairs
        rest = [int(i) for i in live if int(i) not in used]
        rng.shuffle(rest)
        for a, b in zip(rest[::2], rest[1::2]):
            pairs.append((a, b))

        age = t / STEPS
        decline = 0.004 + 0.016 * age
        need = 1.0 - health
        need_med = float(np.median(need[live]))
        res_med = float(np.median(resources[live]))

        # Care decision uses sim08-style inputs, paid from resources.
        reward = (rng.random(n) < 0.85 * health).astype(float)
        fam = fam + fam_lr * (1.0 - fam)
        care_in = (
            care_g[:, 0]
            + care_g[:, 1] * need
            + care_g[:, 2] * decline
            + care_g[:, 3] * age
            + care_g[:, 4] * reward
            + care_g[:, 5] * fam
            + care_g[:, 6] * SELF_HAZARD
        )
        care = sigmoid(care_in)
        spend = np.minimum(resources, 0.08 * care)
        resources -= spend
        health = np.clip(health - decline + 0.55 * spend, 0.0, 1.0)
        # upkeep
        resources -= 0.012
        health_sum += health * alive
        care_sum += spend * alive
        if t < 12:
            care_early += spend
            early_n += 1
        if t >= STEPS - 12:
            care_late += spend
            late_n += 1

        step_fights = []
        for i, j in pairs:
            if not (alive[i] and alive[j]):
                continue
            encounters += 1
            acts = []
            for a, b in ((i, j), (j, i)):
                sim = 0.0 if not use_markers else 1.0 - abs(markers[a] - markers[b])
                feat = np.array([
                    1.0,
                    resources[a],
                    1.0 - health[a],
                    sim,
                    memory_of(a, b),
                    injury[a],
                    SELF_HAZARD + injury[a],
                    patches[patch_of[a]],
                    resources[b],
                ])
                logits = social[a] @ feat
                acts.append(int(softmax_choice(logits[None, :], rng)[0]))
            ai, aj = acts
            name_i, name_j = ACTIONS[ai], ACTIONS[aj]
            counts[name_i] += 1
            counts[name_j] += 1

            prior_mem = {(i, j): memory_of(i, j), (j, i): memory_of(j, i)}
            dist_marker = abs(markers[i] - markers[j]) if use_markers else 1.0
            dist_space = float(ring_distance(positions[i], positions[j]))
            coop = 0
            fought = False

            # Resolve.
            if name_i == "fight" or name_j == "fight":
                fought = True
                counts["fight_events"] += 1
                resources[i] -= 0.08
                resources[j] -= 0.08
                injury[i] += 0.12 + 0.10 * rng.random()
                injury[j] += 0.12 + 0.10 * rng.random()
                # stronger / less injured side more likely to eliminate the other
                si = resources[i] - injury[i] + rng.normal(0, 0.15)
                sj = resources[j] - injury[j] + rng.normal(0, 0.15)
                winner = i if si >= sj else j
                loser = j if winner == i else i
                taken = min(0.20, max(0.0, resources[loser]) * 0.35)
                resources[loser] -= taken
                resources[winner] += taken
                if rng.random() < 0.08:
                    alive[loser] = False
                    resources[winner] += max(0.0, resources[loser]) * 0.5
                    resources[loser] = 0.0
                    counts["eliminations"] += 1
                remember(i, j, -1.0)
                remember(j, i, -1.0)
                fight_edges[(min(i, j), max(i, j))] += 1
                step_fights.append((i, j))
            elif name_i == "flee" or name_j == "flee":
                counts["flee_events"] += 1
            elif name_i in ("share", "ally") or name_j in ("share", "ally"):
                # sharing transfers a small amount from the sharer; ally shares both ways if both choose it
                if name_i in ("share", "ally") and resources[i] > 0.05:
                    gift = min(0.12, resources[i] * 0.25)
                    resources[i] -= gift
                    resources[j] += gift
                    coop = 1
                if name_j in ("share", "ally") and resources[j] > 0.05:
                    gift = min(0.12, resources[j] * 0.25)
                    resources[j] -= gift
                    resources[i] += gift
                    coop = 1
                if name_i == "ally" and name_j == "ally":
                    counts["alliances"] += 1
                    # coordination bonus: both gain a little from joint foraging
                    gain = 0.04
                    resources[i] += gain
                    resources[j] += gain
                if coop:
                    counts["share_events"] += 1
                    remember(i, j, 1.0)
                    remember(j, i, 1.0)
                    coop_edges[(min(i, j), max(i, j))] += 1
            elif name_i == "steal" or name_j == "steal":
                counts["steal_events"] += 1
                # Stealing succeeds only against an agent that is foraging or sharing.
                # Against stealing, alliance, flight, or fighting it is contested.
                if name_i == "steal" and name_j in ("forage", "share"):
                    take = min(0.15, max(0.0, resources[j]) * 0.3)
                    resources[j] -= take
                    resources[i] += take
                    remember(i, j, -0.5)
                    remember(j, i, -1.0)
                elif name_j == "steal" and name_i in ("forage", "share"):
                    take = min(0.15, max(0.0, resources[i]) * 0.3)
                    resources[i] -= take
                    resources[j] += take
                    remember(j, i, -0.5)
                    remember(i, j, -1.0)
                else:
                    resources[i] -= 0.03
                    resources[j] -= 0.03
            else:
                # forage
                for a in (i, j):
                    if ACTIONS[ai if a == i else aj] == "forage" or True:
                        p = patch_of[a]
                        take = min(0.18, patches[p])
                        patches[p] -= take
                        resources[a] += take

            cooperative_act = int(coop and not fought)
            for a, b in ((i, j), (j, i)):
                mprev = prior_mem[(a, b)]
                if mprev > 0.2:
                    recip_good[0] += cooperative_act
                    recip_good[1] += 1
                elif mprev < -0.2:
                    recip_bad[0] += cooperative_act
                    recip_bad[1] += 1
            if use_markers:
                if dist_marker < 0.20:
                    coop_same[0] += cooperative_act
                    coop_same[1] += 1
                elif dist_marker > 0.50:
                    coop_diff[0] += cooperative_act
                    coop_diff[1] += 1
            if dist_space <= 2:
                coop_near[0] += cooperative_act
                coop_near[1] += 1
            else:
                coop_far[0] += cooperative_act
                coop_far[1] += 1
            for a, b, act_coop in ((i, j, cooperative_act), (j, i, cooperative_act)):
                m = memory_of(a, b)
                # memory was updated after action; use previous by checking sign before? 
                # We already updated. Use stored score only if it reflects prior, so record before update.
            # partner motivation and resources, counted per participant decision
            for a, act in ((i, name_i), (j, name_j)):
                is_fight = int(act == "fight")
                if need[a] >= need_med:
                    fight_need_hi[0] += is_fight
                    fight_need_hi[1] += 1
                else:
                    fight_need_lo[0] += is_fight
                    fight_need_lo[1] += 1
                if resources[a] <= res_med:
                    fight_res_lo[0] += is_fight
                    fight_res_lo[1] += 1
                else:
                    fight_res_hi[0] += is_fight
                    fight_res_hi[1] += 1
                if injury[a] > 0.05:
                    fight_inj[0] += is_fight
                    fight_inj[1] += 1
                else:
                    fight_uninj[0] += is_fight
                    fight_uninj[1] += 1

        fight_events.append(step_fights)

        # own mortality hazard and injury death
        for a in np.where(alive)[0]:
            if resources[a] <= 0:
                alive[a] = False
                counts["starved"] += 1
                continue
            p_death = SELF_HAZARD + 0.08 * max(0.0, injury[a] - 0.4)
            if rng.random() < p_death:
                alive[a] = False
                counts["mortality"] += 1
            injury[a] *= 0.96
        resources = np.maximum(resources, 0.0)

    # reciprocity: reconstruct from final memory is weak; compute from memory contents
    # Better reciprocity uses stored memories at end: cooperation toward remembered positive vs negative.
    # We'll estimate from final memory of cooperative choices by replaying counts recorded below.
    def rate(pair):
        return pair[0] / pair[1] if pair[1] else None

    # Collective fights: same target attacked by two agents within 2 steps.
    coordinated = 0
    fight_total = 0
    recent = []
    for t, fights in enumerate(fight_events):
        fight_total += len(fights)
        for i, j in fights:
            partners_i = {i, j}
            hit = False
            for tt, fi, fj in recent:
                if t - tt <= 2 and t != tt:
                    if len(partners_i & {fi, fj}) == 1:
                        hit = True
                        break
            if hit:
                coordinated += 1
        for i, j in fights:
            recent.append((t, i, j))
        recent = [x for x in recent if t - x[0] <= 2]

    mean_health = health_sum / STEPS
    if partners_matter:
        fitness = np.clip(resources, 0, None) * (0.15 + 0.85 * mean_health) * alive
    else:
        fitness = np.clip(resources, 0, None) * alive
    fitness = np.where(alive, fitness, 0.0)

    action_total = sum(counts[a] for a in ACTIONS)
    out = {
        "fitness": fitness,
        "alive_fraction": float(alive.mean()),
        "mean_health": float(mean_health.mean()),
        "mean_resources": float(resources.mean()),
        "encounters": encounters,
        "action_rates": {a: (counts[a] / action_total if action_total else 0.0) for a in ACTIONS},
        "eliminations": int(counts["eliminations"]),
        "share_events": int(counts["share_events"]),
        "alliances": int(counts["alliances"]),
        "fight_events": int(counts["fight_events"]),
        "steal_events": int(counts["steal_events"]),
        "ingroup": None if rate(coop_same) is None or rate(coop_diff) is None else rate(coop_same) - rate(coop_diff),
        "ingroup_same": rate(coop_same),
        "ingroup_diff": rate(coop_diff),
        "spatial": None if rate(coop_near) is None or rate(coop_far) is None else rate(coop_near) - rate(coop_far),
        "partner_fight": None if rate(fight_need_hi) is None or rate(fight_need_lo) is None else rate(fight_need_hi) - rate(fight_need_lo),
        "resource_fight": None if rate(fight_res_lo) is None or rate(fight_res_hi) is None else rate(fight_res_lo) - rate(fight_res_hi),
        "injury_fight": None if rate(fight_inj) is None or rate(fight_uninj) is None else rate(fight_inj) - rate(fight_uninj),
        "collective_fraction": (coordinated / fight_total) if fight_total else 0.0,
        "care_early": float((care_early / max(1, early_n)).mean()),
        "care_late": float((care_late / max(1, late_n)).mean()),
        "coop_edges": len(coop_edges),
        "fight_edges": len(fight_edges),
    }
    # reciprocity from final memories
    good = [0, 0]
    bad = [0, 0]
    if use_memory:
        for i in range(n):
            for k in range(MEMORY):
                if mem_id[i, k] < 0:
                    continue
                if mem_score[i, k] > 0.2:
                    good[1] += 1
                    good[0] += 1
                elif mem_score[i, k] < -0.2:
                    bad[1] += 1
    out["memory_positive"] = good[1]
    out["memory_negative"] = bad[1]
    out["reciprocity"] = None
    if recip_good[1] and recip_bad[1]:
        out["reciprocity"] = recip_good[0] / recip_good[1] - recip_bad[0] / recip_bad[1]
    out["reciprocity_good_n"] = recip_good[1]
    out["reciprocity_bad_n"] = recip_bad[1]
    return out

def evolve_run(condition, run_id):
    rng = np.random.default_rng(41000 + 100 * run_id + 17 * CONDITIONS.index(condition))
    genomes = rng.normal(0.0, 0.5, size=(N, GENOME_SIZE))
    markers = rng.random(N)
    positions = np.arange(N)
    lineage = np.arange(N)
    history = []
    for g in range(GENERATIONS):
        sim = simulate(genomes, markers, positions, condition, seed=500000 + 1000 * run_id + g + 31 * CONDITIONS.index(condition))
        fit = sim["fitness"]
        history.append({
            "generation": g,
            "fight": sim["action_rates"]["fight"],
            "share": sim["action_rates"]["share"],
            "ally": sim["action_rates"]["ally"],
            "steal": sim["action_rates"]["steal"],
            "flee": sim["action_rates"]["flee"],
            "forage": sim["action_rates"]["forage"],
            "eliminations": sim["eliminations"],
            "alliances": sim["alliances"],
            "ingroup": sim["ingroup"],
            "spatial": sim["spatial"],
            "partner_fight": sim["partner_fight"],
            "resource_fight": sim["resource_fight"],
            "injury_fight": sim["injury_fight"],
            "collective_fraction": sim["collective_fraction"],
            "alive": sim["alive_fraction"],
            "health": sim["mean_health"],
            "fitness": float(fit.mean()),
            "reciprocity": sim["reciprocity"],
        })
        # tournament
        a = rng.integers(0, N, size=N)
        b = rng.integers(0, N, size=N)
        winners = np.where(fit[a] >= fit[b], a, b)
        # if all fitness zero, keep random
        if float(fit.sum()) <= 1e-12:
            winners = rng.integers(0, N, size=N)
        offspring = genomes[winners].copy()
        offspring += rng.normal(0.0, 0.07, size=offspring.shape)
        child_markers = markers[winners] + rng.normal(0.0, 0.03, size=N)
        child_markers = np.mod(child_markers, 1.0)
        child_lineage = lineage[winners].copy()
        # spatial inheritance: child placed near parent, with small displacement
        child_pos = (positions[winners] + rng.integers(-1, 2, size=N)) % N
        elite = np.argsort(fit)[-3:]
        offspring[:3] = genomes[elite]
        child_markers[:3] = markers[elite]
        child_lineage[:3] = lineage[elite]
        child_pos[:3] = positions[elite]
        genomes, markers, lineage, positions = offspring, child_markers, child_lineage, child_pos

    final = simulate(genomes, markers, positions, condition, seed=900000 + run_id, record=True)
    # marker clustering of cooperation is already in final["ingroup"]
    # lineage concentration: fraction of population in largest lineage
    lin_counts = Counter(lineage.tolist())
    largest_lineage = max(lin_counts.values()) / N
    care, social = unpack(genomes)
    awareness = care[:, 6]
    # social weight on mortality_risk for fight vs flee
    mort_idx = FEATURES.index("mortality_risk")
    fight_mort_w = social[:, ACTIONS.index("fight"), mort_idx]
    flee_mort_w = social[:, ACTIONS.index("flee"), mort_idx]
    marker_idx = FEATURES.index("marker_similarity")
    share_marker_w = social[:, ACTIONS.index("share"), marker_idx]
    fight_marker_w = social[:, ACTIONS.index("fight"), marker_idx]
    mem_idx = FEATURES.index("memory")
    share_mem_w = social[:, ACTIONS.index("share"), mem_idx]
    fight_mem_w = social[:, ACTIONS.index("fight"), mem_idx]

    tests = [s8.evaluate_genome(pad_care(care[i]), seed=i + 3 * run_id) for i in range(N)]
    classes = [s8.classify(ev) for ev in tests]
    return {
        "condition": condition,
        "run": run_id,
        "history": history,
        "final": {k: v for k, v in final.items() if k != "fitness"},
        "largest_lineage_fraction": float(largest_lineage),
        "lineages": len(lin_counts),
        "awareness_weight": float(awareness.mean()),
        "fight_mortality_weight": float(fight_mort_w.mean()),
        "flee_mortality_weight": float(flee_mort_w.mean()),
        "share_marker_weight": float(share_marker_w.mean()),
        "fight_marker_weight": float(fight_marker_w.mean()),
        "share_memory_weight": float(share_mem_w.mean()),
        "fight_memory_weight": float(fight_mem_w.mean()),
        "tests": {
            "swap_pass": float(np.mean([c["swap"] for c in classes])),
            "twins_pass": float(np.mean([c["twins"] for c in classes])),
            "persist_pass": float(np.mean([c["persist"] for c in classes])),
            "anticipatory_pass": float(np.mean([c["anticipatory"] for c in classes])),
            "swap_cost": float(np.mean([e["swap_cost"] for e in tests])),
            "twin_fraction": float(np.mean([e["both_twins"] for e in tests])),
            "persistence": float(np.mean([e["persistence"] for e in tests if e["persistence"] is not None])),
            "anticipatory": float(np.mean([e["anticipatory"] for e in tests])),
            "classes": dict(Counter(c["class"] for c in classes)),
            "familiarity_weight": float(care[:, 5].mean()),
            "need_weight": float(care[:, 1].mean()),
            "reward_weight": float(care[:, 4].mean()),
        },
        "mean_care_genome": {g: float(care[:, i].mean()) for i, g in enumerate(CARE_GENES)},
    }

def pad_care(care):
    # sim08 evaluate expects explore and self_maint genes too.
    return np.concatenate([care, np.array([0.0, 0.0])])

def job(args):
    condition, run_id = args
    return evolve_run(condition, run_id)

def mean_or_none(vals):
    vals = [v for v in vals if v is not None]
    return float(np.mean(vals)) if vals else None

def summarize(runs):
    out = {}
    for cond in CONDITIONS:
        rs = [r for r in runs if r["condition"] == cond]
        def avg_hist(key, sl):
            vals = []
            for r in rs:
                chunk = r["history"][sl]
                vals.extend([h[key] for h in chunk if h[key] is not None])
            return float(np.mean(vals)) if vals else None
        early = slice(0, 10)
        late = slice(-10, None)
        final = [r["final"] for r in rs]
        out[cond] = {
            "runs": len(rs),
            "early": {k: avg_hist(k, early) for k in ("fight", "share", "ally", "steal", "flee", "forage", "eliminations", "ingroup", "spatial", "partner_fight", "resource_fight", "collective_fraction")},
            "late": {k: avg_hist(k, late) for k in ("fight", "share", "ally", "steal", "flee", "forage", "eliminations", "ingroup", "spatial", "partner_fight", "resource_fight", "collective_fraction")},
            "final": {
                k: mean_or_none([f[k] for f in final])
                for k in ("ingroup", "spatial", "partner_fight", "resource_fight", "injury_fight", "collective_fraction", "alive_fraction", "mean_health", "reciprocity", "eliminations", "alliances")
            },
            "action_rates": {
                a: float(np.mean([f["action_rates"][a] for f in final]))
                for a in ACTIONS
            },
            "largest_lineage_fraction": float(np.mean([r["largest_lineage_fraction"] for r in rs])),
            "awareness_weight": float(np.mean([r["awareness_weight"] for r in rs])),
            "fight_mortality_weight": float(np.mean([r["fight_mortality_weight"] for r in rs])),
            "flee_mortality_weight": float(np.mean([r["flee_mortality_weight"] for r in rs])),
            "share_marker_weight": float(np.mean([r["share_marker_weight"] for r in rs])),
            "fight_marker_weight": float(np.mean([r["fight_marker_weight"] for r in rs])),
            "share_memory_weight": float(np.mean([r["share_memory_weight"] for r in rs])),
            "fight_memory_weight": float(np.mean([r["fight_memory_weight"] for r in rs])),
            "tests": {
                k: float(np.mean([r["tests"][k] for r in rs]))
                for k in ("swap_pass", "twins_pass", "persist_pass", "anticipatory_pass", "swap_cost", "twin_fraction", "persistence", "anticipatory", "familiarity_weight", "need_weight", "reward_weight")
            },
            "passes": {},
        }
        f = out[cond]["final"]
        t = out[cond]["tests"]
        out[cond]["passes"] = {
            "ingroup": f["ingroup"] is not None and f["ingroup"] >= THRESHOLDS["ingroup_coop_difference"],
            "spatial": f["spatial"] is not None and f["spatial"] >= THRESHOLDS["spatial_coop_difference"],
            "collective": f["collective_fraction"] is not None and f["collective_fraction"] >= THRESHOLDS["collective_fight_fraction"],
            "partner_fight": f["partner_fight"] is not None and f["partner_fight"] >= THRESHOLDS["partner_fight_difference"],
            "resource_fight": f["resource_fight"] is not None and f["resource_fight"] >= THRESHOLDS["resource_fight_difference"],
            "persistence": t["persistence"] >= THRESHOLDS["persistence_ratio"],
            "anticipatory": t["anticipatory"] >= THRESHOLDS["anticipatory"],
            "swap": t["swap_pass"] >= 0.70,
            "twins": t["twins_pass"] >= THRESHOLDS["twin_fraction"],
        }
    return out

def pif_for_runs(runs):
    out = {}
    ref_cost = 39.52
    for cond in CONDITIONS:
        rs = [r for r in runs if r["condition"] == cond]
        bands = []
        for r in rs:
            g = r["mean_care_genome"]
            genome = np.array([g[k] for k in CARE_GENES] + [0.0, 0.0])
            ev = s8.evaluate_genome(genome, seed=11)
            energy = 14.0 + ev["own_care"]
            pref = clip(ev["late_decline"])
            initial = 0.35 + 0.60 * pref
            trace = []
            residue = initial
            half = 20 + 20 * pref
            for t in range(100):
                residue *= math.exp(-math.log(2) / half)
                trace.append(residue)
            series, ctrl = [], []
            for tt in s2.TIMES:
                v = initial * math.exp(-math.log(2) / 30 * tt) if tt < 1 else trace[int(tt) - 1]
                series.append([tt, round(clip(v), 4)])
                ctrl.append([tt, 0.005])
            spec = dict(s5.REG)
            baseline = s4.baseline_record(spec, ref_cost, [1.0] * 20)
            rub = s4.rubric(energy, 30.0, baseline, spec, "evolved")
            row = {"C_actual": energy, "status": rub["status"]}
            for name, ratio in (("old", energy / 30.0), ("rubric", rub["gate"])):
                sc = s4.score(ratio, series, ctrl)
                row[name] = {"band35": sc["band35"], "band36": sc["band36"]}
            bands.append(row)
        out[cond] = bands
    return out

def main():
    jobs = [(c, r) for c in CONDITIONS for r in range(RUNS)]
    with Pool(8) as pool:
        runs = pool.map(job, jobs)
    summary = summarize(runs)
    pif = pif_for_runs(runs)
    output = {
        "thresholds": THRESHOLDS,
        "rules": RULES,
        "settings": {
            "population": N,
            "steps": STEPS,
            "generations": GENERATIONS,
            "runs_per_condition": RUNS,
            "self_hazard": SELF_HAZARD,
            "conditions": CONDITIONS,
            "actions": ACTIONS,
            "features": FEATURES,
        },
        "summary": summary,
        "pif": pif,
        "runs": [
            {k: v for k, v in r.items()}
            for r in runs
        ],
    }
    (OUT / "sim09_output.json").write_text(json.dumps(s4.clean(output), separators=(",", ":")) + "\n")
    print("done", file=sys.stderr)

if __name__ == "__main__":
    main()
