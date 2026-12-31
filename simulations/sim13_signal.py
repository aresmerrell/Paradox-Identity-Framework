"""Sim 13 — one meaningless binary signal on the sim12 police-and-revolt kingdoms.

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
import sim11_kingdoms_v2 as s11
import sim12_police_revolt as s12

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
FARMER_ACTIONS_BASE = list(s10.FARMER_ACTIONS)
FORCE_ACTIONS_BASE = list(s10.FORCE_ACTIONS)
FARMER_ACTIONS = FARMER_ACTIONS_BASE + ["revolt"]
FORCE_ACTIONS = FORCE_ACTIONS_BASE + ["police"]
ENCOUNTER_ACTIONS = list(s10.ENCOUNTER_ACTIONS)
CARE_GENES = list(s10.CARE_GENES)
BASE_FEATURES = list(s10.FEATURES)
EXTRA_FEATURES = ["extortion_recent", "discontent", "punished_recent"]
TARGET_GENES = ["thief", "hoarder", "payer", "rich", "signaler"]
SIGNAL_FEATURES = ["farmer_signals_seen", "force_signals_seen"]
REP_FEATURES = ["force_reputation", "payer_signal"]
CONDITIONS = ["no_signal", "public", "private", "costly"]
SIGNAL_COST = {"no_signal": 0.0, "public": 0.0, "private": 0.0, "costly": 0.04}
NEIGHBOR_RADIUS = 6

# Balance parameters, set by the calibration described in the report.
BALANCE = {
    "farmer_power": 0.45,
    "force_power": 1.0,
    "revolt_injury": 0.10,
    "revolt_fail_death": 0.06,
    "revolt_success_death": 0.02,
    "force_injury": 0.10,
    "force_death_base": 0.04,
    "large_revolt": 6,
    "large_force_death": 0.18,
    "police_cost": 0.02,
    "police_fine": 0.08,
    "police_injury": 0.05,
}

def clip(x, lo=0.0, hi=1.0):
    return float(min(hi, max(lo, x)))

def sigmoid(x):
    return 1.0 / (1.0 + np.exp(-np.clip(x, -20, 20)))

def action_lists(police, revolt):
    farmers = FARMER_ACTIONS_BASE + (["revolt"] if revolt else [])
    forces = FORCE_ACTIONS_BASE + (["police"] if police else [])
    return farmers, forces

def feature_count(reputation):
    return len(BASE_FEATURES) + len(EXTRA_FEATURES) + len(SIGNAL_FEATURES) + (len(REP_FEATURES) if reputation else 0)

def genome_size(reputation, police, revolt):
    farmers, forces = action_lists(police, revolt)
    nf = feature_count(reputation)
    return len(CARE_GENES) + (len(farmers) + len(forces) + len(ENCOUNTER_ACTIONS)) * nf + len(TARGET_GENES) + nf

def split(genomes, reputation, police, revolt):
    farmers, forces = action_lists(police, revolt)
    nf = feature_count(reputation)
    i = 0
    care = genomes[:, i:i+len(CARE_GENES)]; i += len(CARE_GENES)
    farmer = genomes[:, i:i+len(farmers)*nf].reshape(len(genomes), len(farmers), nf); i += len(farmers)*nf
    force = genomes[:, i:i+len(forces)*nf].reshape(len(genomes), len(forces), nf); i += len(forces)*nf
    enc = genomes[:, i:i+len(ENCOUNTER_ACTIONS)*nf].reshape(len(genomes), len(ENCOUNTER_ACTIONS), nf); i += len(ENCOUNTER_ACTIONS)*nf
    target = genomes[:, i:i+len(TARGET_GENES)]; i += len(TARGET_GENES)
    send = genomes[:, i:i+nf]
    return care, farmer, force, enc, target, nf, farmers, forces, send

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


def mutual_info(pairs):
    if len(pairs) < 8:
        return None
    xs = np.array([p[0] for p in pairs])
    ys = np.array([p[1] for p in pairs])
    mi = 0.0
    for x in (0.0, 1.0):
        for y in (0.0, 1.0):
            pxy = float(np.mean((xs == x) & (ys == y)))
            px = float(np.mean(xs == x))
            py = float(np.mean(ys == y))
            if pxy > 0 and px > 0 and py > 0:
                mi += pxy * math.log(pxy / (px * py), 2)
    return float(mi)

def condition_flags(condition):
    # Every sim13 condition uses inherited posts, police, and revolt, without reputation.
    return False, True, True

def signal_flags(condition):
    on = condition in ("public", "private", "costly")
    forces_see_farmers = condition in ("public", "costly")
    forces_send = condition in ("public", "costly")
    cost = SIGNAL_COST.get(condition, 0.0)
    return on, forces_see_farmers, forces_send, cost

def simulate(genomes, kingdoms, roles, plots, condition, seed, tied_by_plot=None, forced=None):
    reputation, police_on, revolt_on = condition_flags(condition)
    inherited = True
    rng = np.random.default_rng(seed)
    n = len(genomes)
    care_g, farmer_w, force_w, enc_w, target_w, nf, farmer_actions, force_actions, send_w = split(genomes, reputation, police_on, revolt_on)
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
    signal_on, forces_see_farmers, forces_send, signal_cost = signal_flags(condition)
    neighbors = [[] for _ in range(n)]
    for i in range(n):
        for j in range(n):
            if i == j or kingdoms[i] != kingdoms[j]:
                continue
            if abs(int(plots[i]) - int(plots[j])) <= NEIGHBOR_RADIUS:
                neighbors[i].append(j)
    sent = np.zeros(n)
    prev_farmer_seen = np.zeros(n)
    prev_force_seen = np.zeros(n)
    farmer_seen = np.zeros(n)
    force_seen = np.zeros(n)
    sig_records = []  # sender role, signal, extorted, later revolt, later police victim
    cheap = [0, 0]
    signaler_police = [0, 0]
    nonsignaler_police = [0, 0]
    police_when_signaled = [0, 0]
    police_when_quiet = [0, 0]
    signal_sends = 0
    signal_opps = 0
    farmer_signal_sends = 0
    farmer_signal_opps = 0
    extorted = np.zeros(n)
    stole = np.zeros(n)
    hoarded = np.zeros(n)
    punished = np.zeros(n)
    last_revolt = np.zeros(2)
    police_hits = Counter()
    police_base = Counter()
    police_n = 0
    revolt_events = 0
    revolt_steps = 0
    revolt_sizes = []
    revolt_successes = 0
    revolt_after_extort = [0, 0]
    revolt_no_extort = [0, 0]
    farmer_deaths_revolt = 0
    force_deaths_revolt = 0
    seized = 0.0
    extort_count = 0
    force_gain_extort = 0.0
    force_gain_raid = 0.0
    force_cost_extort = 0.0
    force_cost_raid = 0.0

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
        revolt_marks = []
        extorted *= 0.7
        stole *= 0.7
        hoarded *= 0.7
        punished *= 0.7

        # signals: one binary signal, observed by neighbors before actions
        sent[:] = 0.0
        if signal_on:
            for i in range(n):
                if not alive[i]:
                    continue
                if roles[i] == "force" and not forces_send:
                    continue
                sfeat = np.array([
                    1.0, resources[i], 1.0 - health[i], 1.0, 0.0,
                    injury[i], SELF_HAZARD + injury[i], castle[kingdoms[i]], 0.0,
                    float(extorted[i]), float(last_revolt[int(kingdoms[i])]), float(punished[i]),
                    float(prev_farmer_seen[i]), float(prev_force_seen[i]),
                ])
                p_send = float(sigmoid(float(send_w[i] @ sfeat)))
                sent[i] = 1.0 if rng.random() < p_send else 0.0
                signal_opps += 1
                signal_sends += int(sent[i])
                if roles[i] == "farmer":
                    farmer_signal_opps += 1
                    farmer_signal_sends += int(sent[i])
                if sent[i] and signal_cost:
                    resources[i] -= signal_cost
            for i in range(n):
                near = [j for j in neighbors[i] if alive[j]]
                fsig = [sent[j] for j in near if roles[j] == "farmer"]
                osig = [sent[j] for j in near if roles[j] == "force"]
                farmer_seen[i] = float(np.mean(fsig)) if fsig else 0.0
                force_seen[i] = float(np.mean(osig)) if osig else 0.0
                if roles[i] == "force" and not forces_see_farmers:
                    farmer_seen[i] = 0.0
            prev_farmer_seen = farmer_seen.copy()
            prev_force_seen = force_seen.copy()

        # gossip: noisy kingdom average of force reputation
        gossip = np.zeros(2)
        for k in (0, 1):
            fs = np.where((kingdoms == k) & (roles == "force"))[0]
            gossip[k] = float(force_rep[fs].mean()) if len(fs) else 0.0
            gossip[k] += rng.normal(0, 0.05)

        for i in range(n):
            if not alive[i]:
                continue
            k = int(kingdoms[i])
            farmers_k = np.where(alive & (kingdoms == k) & (roles == "farmer"))[0]
            discontent = float(np.mean(extorted[farmers_k])) if len(farmers_k) else 0.0
            discontent = clip(0.6 * discontent + 0.4 * last_revolt[k])
            base = [
                1.0, resources[i], 1.0 - health[i], 1.0, 0.0,
                injury[i], SELF_HAZARD + injury[i], castle[kingdoms[i]], 0.0,
                float(extorted[i]), discontent, float(punished[i]),
                float(farmer_seen[i]), float(force_seen[i]),
            ]
            if reputation:
                if roles[i] == "farmer":
                    base += [gossip[kingdoms[i]], 0.0]
                else:
                    tied_ids = tied.get(i, [])
                    payer = float(np.mean(paid[tied_ids])) if tied_ids else 0.0
                    base += [force_rep[i], payer]
            feat = np.array(base)
            if roles[i] == "force":
                if forced and forced.get("force"):
                    act = forced["force"]
                else:
                    act = force_actions[choose(force_w[i] @ feat, rng)]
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
                elif act == "police" and police_on:
                    kingdom_stats[k]["police"] += 1
                    if signal_on and forces_see_farmers:
                        if farmer_seen[i] > 0.25:
                            police_when_signaled[0] += 1
                        else:
                            police_when_quiet[0] += 1
                    if signal_on:
                        police_when_signaled[1] += 1
                    resources[i] -= BALANCE["police_cost"]
                    farmers = [v for v in (tied.get(i, []) if inherited else list(np.where((kingdoms == k) & (roles == "farmer"))[0])) if alive[v]]
                    if farmers:
                        scores = []
                        for v in farmers:
                            scores.append(
                                target_w[i, 0] * stole[v]
                                + target_w[i, 1] * hoarded[v]
                                + target_w[i, 2] * paid[v]
                                + target_w[i, 3] * resources[v]
                                + (target_w[i, 4] * sent[v] if forces_see_farmers else 0.0)
                            )
                        scores = np.array(scores, dtype=float)
                        scores = scores - scores.max()
                        pr = np.exp(np.clip(scores, -20, 20))
                        pr /= pr.sum()
                        v = int(rng.choice(farmers, p=pr))
                        fine = min(BALANCE["police_fine"], max(0.0, resources[v]) * 0.25)
                        resources[v] -= fine
                        resources[i] += fine
                        injury[v] += BALANCE["police_injury"]
                        punished[v] = 1.0
                        police_n += 1
                        police_hits["thief"] += int(stole[v] > 0.2)
                        police_hits["hoarder"] += int(hoarded[v] > 0.2)
                        police_hits["payer"] += int(paid[v] > 0.2)
                        police_base["thief"] += float(np.mean([stole[x] > 0.2 for x in farmers]))
                        police_base["hoarder"] += float(np.mean([hoarded[x] > 0.2 for x in farmers]))
                        police_base["payer"] += float(np.mean([paid[x] > 0.2 for x in farmers]))
                        if sent[v] > 0.5:
                            signaler_police[0] += 1
                        else:
                            nonsignaler_police[0] += 1
                        signaler_police[1] += int(np.sum(sent[farmers] > 0.5))
                        nonsignaler_police[1] += int(np.sum(sent[farmers] <= 0.5))
                        police_hits["signaler"] += int(sent[v] > 0.5)
                        police_base["signaler"] += float(np.mean([sent[x] > 0.5 for x in farmers]))
                    force_rep[i] = clip(0.9 * force_rep[i] - 0.02, -1, 1)
                elif act in ("extort", "steal_own"):
                    prey += 1
                    kingdom_stats[k]["prey"] += 1
                    if act == "extort":
                        extort_count += 1
                    farmers = tied.get(i, []) if inherited else list(np.where(alive & (kingdoms == k) & (roles == "farmer"))[0])
                    farmers = [v for v in farmers if alive[v]]
                    if farmers:
                        v = int(rng.choice(farmers))
                        take = min(0.12, max(0.0, resources[v]) * 0.25)
                        resources[v] -= take
                        resources[i] += take
                        force_gain_extort += take
                        if act == "extort":
                            injury[v] += 0.03
                            extorted[v] = 1.0
                    force_rep[i] = clip(0.9 * force_rep[i] - 0.25, -1, 1)
            else:
                if forced and forced.get("farmer") == "revolt_prob":
                    act = "revolt" if (revolt_on and rng.random() < forced.get("p", 0.15)) else "keep"
                elif forced and forced.get("farmer") == "revolt_if_extorted":
                    q = forced.get("q", 0.6) if extorted[i] > 0.2 else forced.get("p", 0.02)
                    act = "revolt" if (revolt_on and rng.random() < q) else "keep"
                elif forced and forced.get("farmer"):
                    act = forced["farmer"]
                else:
                    act = farmer_actions[choose(farmer_w[i] @ feat, rng)]
                if signal_on and roles[i] == "farmer":
                    sig_records.append((float(sent[i]), float(extorted[i] > 0.2), float(act == "revolt"), float(farmer_seen[i])))
                    if sent[i] > 0.5:
                        cheap[1] += 1
                        if act != "revolt":
                            cheap[0] += 1
                if act == "revolt":
                    revolt_marks.append(i)
                    if extorted[i] > 0.2:
                        revolt_after_extort[0] += 1
                    else:
                        revolt_no_extort[0] += 1
                if extorted[i] > 0.2:
                    revolt_after_extort[1] += 1
                else:
                    revolt_no_extort[1] += 1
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
                    hoarded[i] = 1.0
                elif act == "flee":
                    fled[i] = True
                elif act == "steal":
                    others = np.where(alive & (np.arange(n) != i) & (kingdoms == k))[0]
                    if len(others):
                        v = int(rng.choice(others))
                        take = min(0.08, max(0.0, resources[v]) * 0.2)
                        resources[v] -= take
                        resources[i] += take
                        stole[i] = 1.0
                elif act == "share":
                    others = np.where(alive & (np.arange(n) != i) & (kingdoms == k))[0]
                    if len(others) and resources[i] > 0.05:
                        v = int(rng.choice(others))
                        gift = min(0.08, resources[i] * 0.15)
                        resources[i] -= gift
                        resources[v] += gift
                else:
                    paid[i] *= 0.95

        if revolt_on:
            revolt_steps += 1
            for k in (0, 1):
                rebels = [i for i in revolt_marks if alive[i] and kingdoms[i] == k]
                last_revolt[k] = len(rebels) / max(1, int(np.sum(alive & (kingdoms == k) & (roles == "farmer"))))
                if not rebels:
                    continue
                revolt_events += 1
                revolt_sizes.append(len(rebels))
                forces = list(np.where(alive & (kingdoms == k) & (roles == "force"))[0])
                fp = BALANCE["farmer_power"] * len(rebels)
                op = BALANCE["force_power"] * max(len(forces), 0.25)
                success_p = fp / (fp + op)
                success = rng.random() < success_p
                if success:
                    revolt_successes += 1
                for v in rebels:
                    injury[v] += BALANCE["revolt_injury"]
                    death_p = BALANCE["revolt_success_death"] if success else BALANCE["revolt_fail_death"]
                    if rng.random() < death_p:
                        alive[v] = False
                        farmer_deaths_revolt += 1
                for f in forces:
                    injury[f] += BALANCE["force_injury"] * (0.5 + 0.5 * success) * min(1.5, len(rebels) / max(1, len(forces)))
                    death_p = BALANCE["force_death_base"] * success_p * min(2.0, len(rebels) / max(1, len(forces)))
                    if len(rebels) >= BALANCE["large_revolt"] and success:
                        death_p += BALANCE["large_force_death"]
                    if rng.random() < min(0.8, death_p):
                        alive[f] = False
                        force_deaths += 1
                        force_deaths_revolt += 1
                if success and len(rebels) >= BALANCE["large_revolt"] and castle[k] > 0:
                    seized += float(castle[k])
                    share = castle[k] / len(rebels)
                    for v in rebels:
                        if alive[v]:
                            resources[v] += share
                    castle[k] = 0.0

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
                    force_gain_raid += take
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
                    float(extorted[x]), float(last_revolt[int(kingdoms[x])]), float(punished[x]),
                    float(farmer_seen[x]), float(force_seen[x]),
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
        "police_rate": (sum(kingdom_stats[k]["police"] for k in (0, 1)) / force_choices) if force_choices else 0.0,
        "extort_rate": extort_count / force_choices if force_choices else 0.0,
        "revolt_rate": (sum(revolt_sizes) / farmer_choices) if farmer_choices else 0.0,
        "revolt_events": revolt_events,
        "revolt_size": float(np.mean(revolt_sizes)) if revolt_sizes else 0.0,
        "revolt_success": revolt_successes / revolt_events if revolt_events else None,
        "revolt_trigger": None if not revolt_after_extort[1] or not revolt_no_extort[1] else (revolt_after_extort[0] / revolt_after_extort[1]) - (revolt_no_extort[0] / revolt_no_extort[1]),
        "farmer_deaths_revolt": farmer_deaths_revolt,
        "force_deaths_revolt": force_deaths_revolt,
        "seized": seized,
        "police_targets": {
            name: {
                "hit": (police_hits[name] / police_n) if police_n else None,
                "base": (police_base[name] / police_n) if police_n else None,
            }
            for name in ("thief", "hoarder", "payer")
        },
        "police_n": police_n,
        "force_gain_extort": force_gain_extort,
        "force_gain_raid": force_gain_raid,
        "min_alive_kingdom": float(min(np.mean(alive[kingdoms == 0]), np.mean(alive[kingdoms == 1]))),
        "signal_rate": signal_sends / signal_opps if signal_opps else None,
        "farmer_signal_rate": farmer_signal_sends / farmer_signal_opps if farmer_signal_opps else None,
        "cheap_talk": cheap[0] / cheap[1] if cheap[1] else None,
        "mi_signal_extortion": mutual_info([(r[0], r[1]) for r in sig_records]),
        "mi_signal_revolt": mutual_info([(r[0], r[2]) for r in sig_records]),
        "mi_seen_revolt": mutual_info([(1.0 if r[3] > 0.25 else 0.0, r[2]) for r in sig_records]),
        "signaler_police_rate": (signaler_police[0] / signaler_police[1]) if signaler_police[1] else None,
        "nonsignaler_police_rate": (nonsignaler_police[0] / nonsignaler_police[1]) if nonsignaler_police[1] else None,
        "police_signaler_excess": None if not signaler_police[1] or not nonsignaler_police[1] else (signaler_police[0] / signaler_police[1]) - (nonsignaler_police[0] / nonsignaler_police[1]),
        "police_when_signaled": police_when_signaled[0] / police_when_signaled[1] if police_when_signaled[1] else None,
        "police_n": police_n,
    }

def evolve_custom(condition, run_id):
    reputation, police_on, revolt_on = condition_flags(condition)
    base_index = 2 if reputation else 1
    rng = np.random.default_rng(81000 + 31 * run_id + 7 * base_index)
    n = 2 * PER_KINGDOM
    genomes = rng.normal(0, 0.5, size=(n, genome_size(reputation, police_on, revolt_on)))
    kingdoms, roles, plots = assign_initial(rng)
    tied_by_plot = tie_plots(kingdoms, roles, plots)
    history = []
    replacements = 0
    for g in range(GENERATIONS):
        sim = simulate(genomes, kingdoms, roles, plots, condition, seed=900000 + 1000*run_id + g + 13*base_index, tied_by_plot=tied_by_plot)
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
            "police_rate": sim["police_rate"],
            "extort_rate": sim["extort_rate"],
            "revolt_rate": sim["revolt_rate"],
            "revolt_size": sim["revolt_size"],
            "revolt_success": sim["revolt_success"],
            "revolt_trigger": sim["revolt_trigger"],
            "farmer_deaths_revolt": sim["farmer_deaths_revolt"],
            "force_deaths_revolt": sim["force_deaths_revolt"],
            "seized": sim["seized"],
            "police_targets": sim["police_targets"],
            "min_alive_kingdom": sim["min_alive_kingdom"],
            "signal_rate": sim["signal_rate"],
            "farmer_signal_rate": sim["farmer_signal_rate"],
            "cheap_talk": sim["cheap_talk"],
            "mi_signal_extortion": sim["mi_signal_extortion"],
            "mi_signal_revolt": sim["mi_signal_revolt"],
            "mi_seen_revolt": sim["mi_seen_revolt"],
            "police_signaler_excess": sim["police_signaler_excess"],
            "police_when_signaled": sim["police_when_signaled"],
        })
    final = simulate(genomes, kingdoms, roles, plots, condition, seed=990000 + run_id, tied_by_plot=tied_by_plot)
    care = split(genomes, reputation, police_on, revolt_on)[0]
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

def control_run(condition, run_id):
    raw = s12.evolve_custom("inherited_both", run_id)
    raw["condition"] = condition
    raw["note"] = "sim12 inherited_both rerun with the same seeds; no signal"
    for h in raw["history"]:
        h.setdefault("police_rate", 0.0)
        h.setdefault("extort_rate", None)
        h.setdefault("revolt_rate", 0.0)
        h.setdefault("revolt_size", 0.0)
        h.setdefault("revolt_trigger", None)
    return raw

def job(args):
    condition, run_id = args
    if condition == "no_signal":
        return control_run(condition, run_id)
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
    keys = ["tribute_rate", "guard_rate", "prey_rate", "protection_difference", "raid_rate", "coordination", "ingroup", "sacrifice_rate", "culture_distance", "productivity", "police_rate", "extort_rate", "revolt_rate", "revolt_size", "revolt_success", "revolt_trigger", "alive", "signal_rate", "farmer_signal_rate", "cheap_talk", "mi_signal_extortion", "mi_signal_revolt", "mi_seen_revolt", "police_signaler_excess", "police_when_signaled"]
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
        for k in ("tribute_rate", "guard_rate", "prey_rate", "protection_difference", "raid_rate", "coordination", "ingroup", "sacrifice_rate", "alive_fraction", "partner_alive_fraction", "productivity", "police_rate", "extort_rate", "revolt_rate", "revolt_size", "revolt_success", "revolt_trigger", "farmer_deaths_revolt", "force_deaths_revolt", "seized", "min_alive_kingdom", "signal_rate", "farmer_signal_rate", "cheap_talk", "mi_signal_extortion", "mi_signal_revolt", "mi_seen_revolt", "police_signaler_excess", "police_when_signaled"):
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
        # cycles versus stationary mutualism, from late history
        prey_series = []
        revolt_series = []
        for rr in rs:
            prey_series.append([h["prey_rate"] for h in rr["history"]])
            revolt_series.append([h.get("revolt_rate") or 0.0 for h in rr["history"]])
        lag_corr = []
        revolt_sd = []
        prey_sd = []
        for prey, rev in zip(prey_series, revolt_series):
            prey_sd.append(float(np.std(prey[-60:])))
            revolt_sd.append(float(np.std(rev[-60:])))
            if len(prey) > 5 and np.std(prey[:-1]) > 1e-9 and np.std(rev[1:]) > 1e-9:
                lag_corr.append(float(np.corrcoef(prey[:-1], rev[1:])[0, 1]))
        targets = {name: {"hit": [], "base": []} for name in ("thief", "hoarder", "payer")}
        for rr in rs:
            pt = rr["final"].get("police_targets") or {}
            for name in targets:
                item = pt.get(name) or {}
                if item.get("hit") is not None:
                    targets[name]["hit"].append(item["hit"])
                    targets[name]["base"].append(item["base"])
        target_summary = {}
        for name, vals in targets.items():
            hit = avg(vals["hit"])
            base = avg(vals["base"])
            target_summary[name] = {"hit": hit, "base": base, "excess": None if hit is None or base is None else hit - base}
        late_trib = late["tribute_rate"]
        late_prot = late["protection_difference"]
        late_rev = late["revolt_rate"] or 0.0
        stationary = bool(late_trib is not None and late_trib >= 0.08 and late_prot is not None and late_prot >= 0.05 and late_rev < 0.03)
        out[cond]["dynamics"] = {
            "late_revolt_sd": avg(revolt_sd),
            "late_prey_sd": avg(prey_sd),
            "prey_to_next_revolt_corr": avg(lag_corr),
            "stationary_mutualism": stationary,
            "police_targets": target_summary,
        }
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

def calibration():
    """Forced-policy probe. Not an evolutionary outcome.

    Forces always extort or always raid. Farmers revolt with probability 0.35
    if they were recently extorted, otherwise 0.02. Compare mean force fitness.
    """
    def trial(force_act, seeds=16):
        cond = "inherited_both"
        rep, pol, rev = condition_flags(cond)
        rows = []
        for seed in range(seeds):
            rng = np.random.default_rng(4000 + seed)
            n = 2 * PER_KINGDOM
            g = rng.normal(0, 0.5, size=(n, genome_size(rep, pol, rev)))
            k, roles, plots = assign_initial(rng)
            tied = tie_plots(k, roles, plots)
            sim = simulate(g, k, roles, plots, cond, 9000 + seed, tied, forced={"force": force_act, "farmer": "revolt_if_extorted", "q": 0.35, "p": 0.02})
            forces = roles == "force"
            rows.append({
                "force_fitness": float(np.mean(sim["fitness"][forces])),
                "alive": sim["alive_fraction"],
                "min_alive_kingdom": sim["min_alive_kingdom"],
                "revolt_rate": sim["revolt_rate"],
                "revolt_size": sim["revolt_size"],
                "force_deaths_revolt": sim["force_deaths_revolt"],
                "farmer_deaths_revolt": sim["farmer_deaths_revolt"],
                "productivity": sim["productivity"],
                "gain_extort": sim["force_gain_extort"],
                "gain_raid": sim["force_gain_raid"],
            })
        return {key: float(np.mean([row[key] for row in rows])) for key in rows[0]}
    extort = trial("extort")
    raid = trial("raid")
    # random initial genomes, evolved choice, one generation
    random_revolt = []
    cond = "inherited_both"
    rep, pol, rev = condition_flags(cond)
    for seed in range(12):
        rng = np.random.default_rng(5000 + seed)
        n = 2 * PER_KINGDOM
        g = rng.normal(0, 0.5, size=(n, genome_size(rep, pol, rev)))
        k, roles, plots = assign_initial(rng)
        tied = tie_plots(k, roles, plots)
        sim = simulate(g, k, roles, plots, cond, 12000 + seed, tied)
        random_revolt.append(sim["revolt_rate"])
    return {
        "parameters": BALANCE,
        "probe": "forces fixed to extort or raid; farmers revolt with p=0.35 if recently extorted, else 0.02",
        "extort": extort,
        "raid": raid,
        "force_fitness_extort_minus_raid": extort["force_fitness"] - raid["force_fitness"],
        "random_genome_revolt_rate": float(np.mean(random_revolt)),
        "note": "The probe assumes farmers answer extortion with revolt. Evolution is free not to do that. Parameters were not chosen to produce mutualism.",
    }

def main():
    jobs = [(c, r) for c in CONDITIONS for r in range(RUNS)]
    with Pool(6) as pool:
        runs = pool.map(job, jobs)
    summary = summarize(runs)
    pif = pif_scores(runs)
    calib = calibration()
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
        "calibration": calib,
        "balance": BALANCE,
        "runs": runs,
    }
    (OUT / "sim13_output.json").write_text(json.dumps(s4.clean(output), separators=(",", ":")) + "\n")
    print("done", file=sys.stderr)

if __name__ == "__main__":
    main()
