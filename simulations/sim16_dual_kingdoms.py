"""Sim 16 — sim15-style dual agents in the sim14 kingdom world.

Built on sim14 condition B_medium (police, revolt, migration at medium cost).
Run: python3 sim16_dual_kingdoms.py
"""
import json, math, sys, time
from collections import Counter, defaultdict
from multiprocessing import Pool
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
OUT = HERE / "output"  # raw JSON goes here (gitignored)
OUT.mkdir(exist_ok=True)
sys.path.insert(0, str(HERE))
import numpy as np
import sim04_rubric_belief as s4
import sim08_anticipation as s8
import sim10_kingdoms as s10
import sim12_police_revolt as s12
import sim15_duality as s15

PER_KINGDOM = s10.PER_KINGDOM
STEPS = s10.STEPS
GENERATIONS = 150
RUNS = 4
SELF_HAZARD = s10.SELF_HAZARD
COLLAPSE = s10.COLLAPSE
BALANCE = dict(s12.BALANCE)
THRESHOLDS = dict(s12.THRESHOLDS)
FARMER_ACTIONS = list(s12.FARMER_ACTIONS)
FORCE_ACTIONS = list(s12.FORCE_ACTIONS)
ENCOUNTER_ACTIONS = list(s12.ENCOUNTER_ACTIONS)
clip = s12.clip
sigmoid = s12.sigmoid
choose = s12.choose

COSTS = {
    "low": dict(food_fraction=0.05, lost_harvest=1, road_injury=0.02, road_death=0.005, outsider=3, outsider_harvest=0.85),
    "medium": dict(food_fraction=0.15, lost_harvest=2, road_injury=0.05, road_death=0.015, outsider=6, outsider_harvest=0.65),
    "high": dict(food_fraction=0.30, lost_harvest=4, road_injury=0.10, road_death=0.040, outsider=10, outsider_harvest=0.45),
}
LEVY = 0.004
REMOTE_CARE = 0.25
UNBONDED_FITNESS_FACTOR = 0.85
MIG_OFFSET = -3.5
INFILTRATE_OFFSET = -4.5

MIG_FEATURES = [
    "bias", "resources", "extortion_recent", "punished_recent",
    "prey_advantage", "guard_advantage", "crowding_advantage", "wealth_advantage",
    "person_here", "person_there", "familiar_here", "familiar_there",
    "familiar_here_need", "familiar_there_need", "recent_theft", "newcomer", "cost",
]
FORCE_EXTRA = ["prey_newcomer", "police_newcomer", "prey_when_newcomers", "guard_when_newcomers"]
INFIL_FEATURES = ["bias", "resources", "wealth_advantage", "castle", "defense", "home_shortage"]

BASE_SIZE = s12.genome_size(False, True, True)
NM = len(MIG_FEATURES)
NFE = len(FORCE_EXTRA)
NI = len(INFIL_FEATURES)

CONDITIONS = ["baseline", "matched_baseline"] + [
    f"{arm}_{cost}" for arm in ("A", "B") for cost in ("low", "medium", "high")
]

def flags(condition):
    if condition == "matched_baseline":
        return False, True, "medium"
    arm, cost = condition.split("_")
    return True, arm == "B", cost

def extras(genomes):
    m = genomes[:, BASE_SIZE:BASE_SIZE+NM]
    f = genomes[:, BASE_SIZE+NM:BASE_SIZE+NM+NFE]
    inf = genomes[:, BASE_SIZE+NM+NFE:BASE_SIZE+NM+NFE+NI]
    return m, f, inf

def cost_level(cost):
    return {"low": 0.25, "medium": 0.5, "high": 1.0}[cost]

def migration_features(resources, extortion, punished, prey_adv, guard_adv, crowd_adv,
                       wealth_adv, person_here, person_there, familiarity, need,
                       recent_theft, newcomer, cost):
    return np.array([
        1.0, min(resources, 6.0) / 3.0, extortion, punished,
        prey_adv, guard_adv, crowd_adv, wealth_adv,
        person_here, person_there,
        person_here * familiarity, person_there * familiarity,
        person_here * familiarity * need, person_there * familiarity * need,
        recent_theft, newcomer, cost,
    ], dtype=float)

def migration_probability(w, features):
    return float(sigmoid(MIG_OFFSET + float(w @ features)))

# ---------------------------------------------------------------- sim16 social layer
# Each farmer has two farmer neighbors, chosen once per life from its home kingdom by plot
# distance: slot 0, the co-resident (nearest farmer), and slot 1, the other neighbor (second
# nearest). Each neighbor has a hidden trait: reciprocator, neutral, or burner. Traits are a
# random permutation per farmer, so co-residence and good history can disagree.
# Each step, a living farmer meets its co-resident with probability 0.65 if that neighbor is
# alive and in the same kingdom, otherwise the other neighbor if available. It may pay
# HELP_COST to help. The neighbor then reciprocates or burns according to its trait.
# Help, reciprocation, and burns change resources, so they feed back into the kingdom.
HELP_COST = 0.06
HELP_GIFT = 0.05
RECIP_FOOD = 0.11
BURN_FOOD = 0.09
CORE_P = 0.65
TRAIT_NAMES = ["reciprocator", "neutral", "burner"]
TRAIT_RECIP = np.array([0.75, 0.30, 0.08])
TRAIT_BURN = np.array([0.05, 0.15, 0.55])
DUAL_GENES = list(s15.GENES)
ND = len(DUAL_GENES)
DG = {g: i for i, g in enumerate(DUAL_GENES)}
MINDS = ("single", "dual")

# Probe controls. Each control replaces the farmer's help decision only.
CONTROLS = ("proximity", "coin_flip", "stubborn", "fixed_dual")


def sigmoid15(x):
    return 1.0 / (1.0 + np.exp(-np.clip(x, -30, 30)))


def softplus(x):
    return np.log1p(np.exp(-np.abs(x))) + np.maximum(x, 0)


class Social:
    """Per-agent social state for one life. Slots: 0 co-resident, 1 other neighbor."""

    def __init__(self, n):
        self.nb = np.full((n, 2), -1, dtype=int)
        self.trait = np.zeros((n, 2), dtype=int)
        self.fam = np.zeros((n, 2))
        self.recip = np.zeros((n, 2))
        self.burn_with = np.zeros((n, 2))
        self.burned = np.zeros(n)
        self.reserve = np.full(n, 0.5)
        self.helped = np.zeros((n, 2))
        self.met = np.zeros((n, 2))


def assign_neighbors(kingdoms, roles, plots, rng):
    n = len(kingdoms)
    nb = np.full((n, 2), -1, dtype=int)
    trait = np.zeros((n, 2), dtype=int)
    for k in (0, 1):
        fs = [int(x) for x in np.where((kingdoms == k) & (roles == "farmer"))[0]]
        for i in fs:
            others = sorted((abs(int(plots[j]) - int(plots[i])), j) for j in fs if j != i)
            nb[i, 0] = others[0][1]
            nb[i, 1] = others[1][1]
            trait[i] = rng.permutation(3)[:2]
    return nb, trait


def drives(dg, soc, slot, cost, need, use_history=True):
    """Self and bond drive strengths, as in sim15."""
    rows = np.arange(len(dg))
    s = softplus(dg[:, DG["s_bias"]] + dg[:, DG["s_cost"]] * cost
                 + dg[:, DG["s_reserve"]] * (1.0 - soc.reserve)
                 + dg[:, DG["s_burned"]] * (soc.burned if use_history else 0.0))
    fam = soc.fam[rows, slot] if use_history else np.zeros(len(dg))
    rec = soc.recip[rows, slot] if use_history else np.zeros(len(dg))
    bw = soc.burn_with[rows, slot] if use_history else np.zeros(len(dg))
    b = softplus(dg[:, DG["b_bias"]] + dg[:, DG["b_need"]] * need
                 + dg[:, DG["b_familiar"]] * fam + dg[:, DG["b_recip"]] * rec
                 + dg[:, DG["b_burned_with"]] * bw)
    return s, b


def help_decision(kind, care, dg, soc, slot, cost, need, reward, resources, rng, control=None):
    """Return (probability of helping, self strength, bond strength)."""
    n = len(slot)
    if control == "proximity":
        p = (slot == 0).astype(float)
        return p, np.ones(n), p
    if control == "coin_flip":
        return np.full(n, 0.5), np.ones(n), np.ones(n)
    if control == "stubborn":
        return np.ones(n), np.zeros(n), np.ones(n)
    if kind == "dual" or control == "fixed_dual":
        s, b = drives(dg, soc, slot, cost, need, use_history=(control != "fixed_dual"))
        temp = 0.15 + 1.5 * sigmoid15(dg[:, DG["temperature"]])
        lapse = 0.15 * sigmoid15(dg[:, DG["lapse"]])
        p = sigmoid15((b - s) / temp)
        p = (1 - lapse) * p + lapse * 0.5
        afford = resources > cost
        return np.where(afford, p, 0.0), s, b
    # Original single-drive learner: one weighted sum, as in its partner-care rule.
    rows = np.arange(n)
    cs = (care[:, 0] + care[:, 1] * need + care[:, 4] * reward
          + care[:, 5] * soc.fam[rows, slot] + care[:, 6] * SELF_HAZARD
          + care[:, 2] * min(cost, 1.0) + care[:, 3] * np.minimum(resources, 6.0) / 3.0)
    p = sigmoid15(cs)
    return np.where(resources > cost, p, 0.0), np.zeros(n), np.zeros(n)


def neighbor_pick(kind, care, dg, soc, cost, needs, reward, resources, rng, control=None):
    """Choose nobody (-1), co-resident (0), other neighbor (1), or stranger (2)."""
    n = len(dg)
    rows = np.arange(n)
    if control == "proximity" or control == "stubborn":
        return np.zeros(n, dtype=int)
    if control == "coin_flip":
        bond = rng.random(n) < 0.5
        who = rng.integers(0, 3, size=n)
        return np.where(bond, who, -1)
    if kind == "dual" or control == "fixed_dual":
        strengths = []
        for slot in range(3):
            s, b = drives(dg, soc, slot, cost, needs[:, slot], use_history=(control != "fixed_dual"))
            strengths.append(b)
        temp = 0.15 + 1.5 * sigmoid15(dg[:, DG["temperature"]])
        lapse = 0.15 * sigmoid15(dg[:, DG["lapse"]])
        logits = np.stack([s] + strengths, axis=1) / temp[:, None]
        logits -= logits.max(axis=1, keepdims=True)
        p = np.exp(logits)
        p /= p.sum(axis=1, keepdims=True)
        p = (1 - lapse[:, None]) * p + lapse[:, None] * 0.25
        cdf = np.cumsum(p, axis=1)
        pick = (rng.random(n)[:, None] > cdf).sum(axis=1)
        return np.where(resources > cost, pick - 1, -1)
    scores = []
    for slot in range(3):
        cs = (care[:, 0] + care[:, 1] * needs[:, slot] + care[:, 4] * reward
              + care[:, 5] * soc.fam[rows, slot] + care[:, 6] * SELF_HAZARD
              + care[:, 2] * min(cost, 1.0) + care[:, 3] * np.minimum(resources, 6.0) / 3.0)
        scores.append(cs)
    # Helping nobody is the reference option, with logit 0 (help probability 0.5 when indifferent).
    logits = np.stack([np.zeros(n)] + scores, axis=1)
    logits -= logits.max(axis=1, keepdims=True)
    p = np.exp(logits)
    p /= p.sum(axis=1, keepdims=True)
    cdf = np.cumsum(p, axis=1)
    pick = (rng.random(n)[:, None] > cdf).sum(axis=1)
    return np.where(resources > cost, pick - 1, -1)


def simulate(genomes, kingdoms, roles, plots, condition, seed, tied_by_plot=None, bonded=None, mind="single", social=True, control=None, record_social=False):
    migration_on, revolt_on, cost_name = flags(condition)
    reputation, police_on = False, True
    inherited = True
    rng = np.random.default_rng(seed)
    mrng = np.random.default_rng(seed + 7000000)
    home = np.array(kingdoms).copy()
    kingdoms = np.array(kingdoms).copy()
    n = len(genomes)
    if bonded is None:
        bonded = np.ones(n, dtype=bool)
    mig_w, fx_w, inf_w = extras(genomes)
    cost = COSTS[cost_name]
    care_g, farmer_w, force_w, enc_w, target_w, nf, farmer_actions, force_actions = s12.split(genomes[:, :BASE_SIZE], reputation, police_on, True)
    dg = genomes[:, BASE_SIZE+NM+NFE+NI:BASE_SIZE+NM+NFE+NI+ND]
    srng = np.random.default_rng(seed + 16000000)
    soc = Social(n)
    soc.nb, soc.trait = assign_neighbors(home, roles, plots, srng)
    # Familiarity learning rate for single-drive learners, plus two extra care genes
    # (cost, own resources) used only by the neighbor-help decision.
    sfam_lr = 0.01 + 0.08 * sigmoid(care_g[:, 7])
    soc_stats = Counter()
    soc_trait = {name: [0, 0] for name in TRAIT_NAMES}   # helps, meetings
    soc_slot = [[0, 0], [0, 0]]
    directed = np.zeros((n, n))
    self_win = [0, 0]      # declines, decisions where self drive > bond drive
    self_lose = [0, 0]
    log = []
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
        tied_by_plot = s12.tie_plots(kingdoms, roles, plots)
    tied = {f: [int(v) for v in vs] for f, vs in s12.tied_agents(tied_by_plot, plots).items()}
    owner = np.full(n, -1, dtype=int)
    original_tied = np.zeros(n)
    for f, vs in tied.items():
        original_tied[f] = len(vs)
        for v in vs:
            owner[v] = f

    disguised = np.zeros(n, dtype=bool)
    outsider = np.zeros(n, dtype=int)
    travel = np.zeros(n, dtype=int)
    moves = np.zeros(n, dtype=int)
    partner_kingdom = home.copy()
    partner_alive &= bonded
    recent_prey = np.zeros(2)
    recent_guard = np.zeros(2)
    prey_events = np.zeros(2)
    guard_events = np.zeros(2)
    cum_prey = np.zeros(2)
    cum_guard = np.zeros(2)
    revenue = np.zeros(2)
    levy_total = np.zeros(2)
    farmer_steps = np.zeros(2)
    mc = Counter()
    timeline = [Counter() for _ in range(3)]
    returned = np.zeros(n, dtype=bool)
    losses = np.zeros(n)
    newcomer_prey = [0.0, 0.0]
    newcomer_police = [0.0, 0.0]
    theft_by_newcomer = [0, 0]
    theft_by_local = [0, 0]
    decision_stats = defaultdict(lambda: [0, 0])
    initial_farmers = [int(np.sum((home == k) & (roles == "farmer"))) for k in (0, 1)]
    min_farmers = list(initial_farmers)

    def attach(i, dest):
        f0 = int(owner[i])
        if f0 >= 0 and i in tied.get(f0, []):
            tied[f0].remove(i)
        owner[i] = -1
        candidates = [f for f in range(n) if roles[f] == "force" and int(home[f]) == dest and not disguised[f] and f != i]
        living = [f for f in candidates if alive[f]]
        candidates = living or candidates
        if candidates:
            sizes = [sum(1 for v in tied.get(f, []) if alive[v]) for f in candidates]
            f1 = int(candidates[int(np.argmin(sizes))])
            tied.setdefault(f1, []).append(int(i))
            owner[i] = f1

    def detach(i):
        f0 = int(owner[i])
        if f0 >= 0 and i in tied.get(f0, []):
            tied[f0].remove(i)
        owner[i] = -1

    def pay_trip(i):
        lost = cost["food_fraction"] * max(0.0, float(resources[i]))
        resources[i] -= lost
        injury[i] += cost["road_injury"]
        travel[i] = cost["lost_harvest"]
        outsider[i] = cost["outsider"]
        if mrng.random() < cost["road_death"]:
            alive[i] = False
            return False
        return True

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
                harvest = 0.16 * season
                if travel[i] > 0:
                    harvest = 0.0
                    travel[i] -= 1
                elif outsider[i] > 0:
                    harvest *= cost["outsider_harvest"]
                resources[i] += harvest
                tax = min(LEVY, max(0.0, float(resources[i])))
                resources[i] -= tax
                kk = int(kingdoms[i])
                castle[kk] += tax
                revenue[kk] += tax
                levy_total[kk] += tax
                farmer_steps[kk] += 1
            else:
                resources[i] += 0.01
            resources[i] -= 0.025

        need = 1.0 - health
        reward = (rng.random(n) < 0.85 * health).astype(float)
        together = kingdoms == partner_kingdom
        fam = np.where(bonded & partner_alive & together, fam + fam_lr * (1 - fam), fam)
        recent_prey *= 0.75
        recent_guard *= 0.75
        recent_prey += prey_events
        recent_guard += guard_events
        prey_events[:] = 0
        guard_events[:] = 0
        care_score = (
            care_g[:, 0] + care_g[:, 1]*need + care_g[:, 2]*decline + care_g[:, 3]*age
            + care_g[:, 4]*reward + care_g[:, 5]*fam + care_g[:, 6]*SELF_HAZARD
        )
        care = sigmoid(care_score)
        spend = np.minimum(np.maximum(resources, 0), 0.07 * care)
        spend = np.where(alive & partner_alive & bonded, spend, 0.0)
        resources -= spend
        health = np.clip(health - decline + 0.50 * spend * np.where(together, 1.0, REMOTE_CARE), 0, 1)

        if social:
            idx = np.arange(n)
            farmers_alive = alive & (roles == "farmer") & ~disguised
            c0 = soc.nb[:, 0]
            c1 = soc.nb[:, 1]
            ok0 = farmers_alive & (c0 >= 0)
            ok0[ok0] &= alive[c0[ok0]] & (kingdoms[c0[ok0]] == kingdoms[np.where(ok0)[0]])
            ok1 = farmers_alive & (c1 >= 0)
            ok1[ok1] &= alive[c1[ok1]] & (kingdoms[c1[ok1]] == kingdoms[np.where(ok1)[0]])
            want0 = srng.random(n) < CORE_P
            slot = np.where(want0 & ok0, 0, np.where(ok1, 1, np.where(ok0, 0, -1)))
            meet = slot >= 0
            sl = np.where(meet, slot, 0)
            partner = soc.nb[idx, sl]
            need_nb = np.where(meet, 1.0 - health[np.where(meet, partner, 0)], 0.0)
            rew = (srng.random(n) < 0.85 * health[np.where(meet, partner, 0)]).astype(float)
            p, s_str, b_str = help_decision(mind, care_g, dg, soc, sl, HELP_COST, need_nb, rew,
                                            resources, srng, control=control)
            helped = meet & (srng.random(n) < p) & (resources > HELP_COST)
            resources -= np.where(helped, HELP_COST, 0.0)
            np.add.at(resources, partner[helped], HELP_GIFT)
            tr = soc.trait[idx, sl]
            u = srng.random(n)
            recip = helped & (u < TRAIT_RECIP[tr])
            burn = meet & ~recip & (srng.random(n) < TRAIT_BURN[tr])
            # Reciprocation is paid by the neighbor if it can; a burn takes from the agent.
            can = recip & (resources[np.where(meet, partner, 0)] >= RECIP_FOOD)
            np.add.at(resources, partner[can], -RECIP_FOOD)
            resources += np.where(can, RECIP_FOOD, 0.0)
            recip = can
            burn_amt = np.minimum(BURN_FOOD, np.maximum(resources, 0.0))
            resources -= np.where(burn, burn_amt, 0.0)
            np.add.at(resources, partner[burn], burn_amt[burn])

            # History updates.
            if mind == "dual" and control != "fixed_dual":
                lr_f = 0.02 + 0.25 * sigmoid15(dg[:, DG["fam_rate"]])
                lr_r = 0.05 + 0.45 * sigmoid15(dg[:, DG["recip_rate"]])
                lr_b = 0.05 + 0.45 * sigmoid15(dg[:, DG["burn_rate"]])
                lr_res = 0.05 + 0.30 * sigmoid15(dg[:, DG["reserve_rate"]])
                soc.fam[idx[meet], sl[meet]] += lr_f[meet] * helped[meet]
                soc.recip[idx[meet], sl[meet]] = np.clip(soc.recip[idx[meet], sl[meet]] + lr_r[meet] * recip[meet] - 0.01 * soc.recip[idx[meet], sl[meet]], 0, 1)
                soc.burn_with[idx[meet], sl[meet]] = np.clip(soc.burn_with[idx[meet], sl[meet]] + lr_b[meet] * burn[meet], 0, 1)
                soc.burned = np.clip(soc.burned + lr_b * burn - 0.01 * soc.burned, 0, 1)
                soc.reserve = np.clip(soc.reserve + lr_res * (resources - 0.8) - 0.15 * burn, 0, 1)
            else:
                soc.fam[idx[meet], sl[meet]] += sfam_lr[meet] * (1 - soc.fam[idx[meet], sl[meet]]) * (helped[meet] | recip[meet])
            core_here = ok0
            soc.fam[core_here, 0] = np.clip(soc.fam[core_here, 0] + 0.01, 0, 1)
            soc.fam = np.clip(soc.fam, 0, 1)
            soc.helped[idx[helped], sl[helped]] += 1
            soc.met[idx[meet], sl[meet]] += 1
            directed[idx[helped], partner[helped]] += 1

            for j in np.where(meet)[0]:
                soc_trait[TRAIT_NAMES[tr[j]]][0] += int(helped[j])
                soc_trait[TRAIT_NAMES[tr[j]]][1] += 1
                soc_slot[sl[j]][0] += int(helped[j])
                soc_slot[sl[j]][1] += 1
            if mind == "dual" and control is None:
                sw = meet & (s_str > b_str)
                self_win[0] += int(np.sum(sw & ~helped))
                self_win[1] += int(np.sum(sw))
                sl_ = meet & ~(s_str > b_str)
                self_lose[0] += int(np.sum(sl_ & ~helped))
                self_lose[1] += int(np.sum(sl_))
            soc_stats["meetings"] += int(meet.sum())
            soc_stats["helps"] += int(helped.sum())
            soc_stats["recips"] += int(recip.sum())
            soc_stats["burns"] += int(burn.sum())
            if record_social:
                log.append((meet.copy(), sl.copy(), helped.copy(), recip.copy(), burn.copy()))

        guarded = np.zeros(n)
        guarded_kingdom = np.zeros(2)
        raid_forces = [[], []]
        fled = np.zeros(n, dtype=bool)
        revolt_marks = []
        extorted *= 0.7
        stole *= 0.7
        hoarded *= 0.7
        punished *= 0.7

        # gossip: noisy kingdom average of force reputation
        gossip = np.zeros(2)
        for k in (0, 1):
            fs = np.where((home == k) & (roles == "force"))[0]
            gossip[k] = float(force_rep[fs].mean()) if len(fs) else 0.0
            gossip[k] += rng.normal(0, 0.05)

        # End of previous step already updated outsider timers.
        kp = recent_prey / (4.0 * 34.0) * 10.0
        kg = recent_guard / (4.0 * 6.0)
        mean_wealth = np.zeros(2)
        pop = np.zeros(2)
        for kk in (0, 1):
            fk = alive & (kingdoms == kk) & (roles == "farmer")
            pop[kk] = int(np.sum(fk))
            mean_wealth[kk] = float(np.mean(resources[fk])) if np.any(fk) else 0.0
        period = min(2, t // 12)

        for i in range(n):
            if not alive[i]:
                continue
            k = int(kingdoms[i])
            if migration_on and roles[i] == "farmer":
                dest = 1 - k
                present = bool(bonded[i] and partner_alive[i])
                ph = float(present and partner_kingdom[i] == k)
                pt = float(present and partner_kingdom[i] == dest)
                prey_adv = float(kp[k] - kp[dest] + mrng.normal(0, 0.05))
                guard_adv = float(kg[dest] - kg[k])
                wealth_adv = clip((mean_wealth[dest] - mean_wealth[k]) / 3.0, -2, 2)
                mf = migration_features(
                    resources[i], float(extorted[i]), float(punished[i]),
                    prey_adv, guard_adv, float((pop[k] - pop[dest]) / 34.0),
                    wealth_adv, ph, pt, float(fam[i]), float(1.0 - health[i]),
                    float(stole[i]), float(outsider[i] > 0), cost_level(cost_name),
                )
                move = mrng.random() < migration_probability(mig_w[i], mf)
                group = "bonded" if bonded[i] else "unbonded"
                if t >= 4 and kp[k] - kp[dest] > 0.1:
                    if ph:
                        label = "bonded_with_partner_worse"
                    elif pt:
                        label = "bonded_separated"
                    else:
                        label = group + "_no_partner_worse"
                    decision_stats[label][0] += int(move)
                    decision_stats[label][1] += 1
                if present and pt and kp[dest] - kp[k] > 0.1:
                    decision_stats["bonded_return_opportunity"][0] += int(move)
                    decision_stats["bonded_return_opportunity"][1] += 1
                if move:
                    before_partner = present and partner_kingdom[i] == k
                    joins_partner = present and partner_kingdom[i] == dest
                    direction = f"{k}{dest}"
                    mc["attempts"] += 1
                    mc[f"dir_{direction}"] += 1
                    timeline[period]["migrations"] += 1
                    timeline[period][f"dir_{direction}"] += 1
                    if kp[k] - kp[dest] > 0.1:
                        mc["toward_less_predatory"] += 1
                        timeline[period]["toward_less_predatory"] += 1
                    elif kp[dest] - kp[k] > 0.1:
                        mc["toward_more_predatory"] += 1
                        timeline[period]["toward_more_predatory"] += 1
                    else:
                        mc["similar_predation"] += 1
                        timeline[period]["similar_predation"] += 1
                    if moves[i] > 0 and dest == home[i]:
                        mc["moved_back_to_birth_kingdom"] += 1
                    mc[f"moves_{group}"] += 1
                    if stole[i] > 0.2:
                        mc["moves_recent_thief"] += 1
                    if before_partner:
                        mc["moves_leaving_partner"] += 1
                    if joins_partner:
                        returned[i] = True
                        mc["moves_rejoining_partner"] += 1
                        if kp[dest] - kp[k] > 0.1:
                            mc["moves_rejoining_in_worse"] += 1
                    moves[i] += 1
                    farmer_choices += 1
                    kingdom_stats[k]["farmer"] += 1
                    timeline[period]["farmer_choices"] += 1
                    if pay_trip(i):
                        kingdoms[i] = dest
                        attach(i, dest)
                        mc["successful"] += 1
                    else:
                        detach(i)
                        mc["road_deaths"] += 1
                    continue
            elif migration_on and roles[i] == "force" and not disguised[i]:
                dest = 1 - k
                defense = float(np.sum(alive & (home == dest) & (roles == "force") & ~disguised)) / 6.0
                inf = np.array([
                    1.0, min(float(resources[i]), 6.0) / 3.0,
                    clip((mean_wealth[dest] - mean_wealth[k]) / 3.0, -2, 2),
                    min(float(castle[dest]), 6.0) / 3.0,
                    defense,
                    float(1.0 - pop[k] / 34.0),
                ])
                if mrng.random() < float(sigmoid(INFILTRATE_OFFSET + float(inf_w[i] @ inf))):
                    # Move the force's own farmers to another home force so they are not abandoned.
                    former = list(tied.get(i, []))
                    disguised[i] = True
                    for v in former:
                        attach(v, k)
                    mc["infiltrations"] += 1
                    timeline[period]["infiltrations"] += 1
                    force_choices += 1
                    kingdom_stats[k]["force"] += 1
                    if pay_trip(i):
                        kingdoms[i] = dest
                        attach(i, dest)
                    else:
                        mc["infiltration_road_deaths"] += 1
                        force_deaths += 1
                    continue
            timeline[period]["farmer_choices"] += int(roles[i] == "farmer")
            farmers_k = np.where(alive & (kingdoms == k) & (roles == "farmer"))[0]
            discontent = float(np.mean(extorted[farmers_k])) if len(farmers_k) else 0.0
            discontent = clip(0.6 * discontent + 0.4 * last_revolt[k])
            base = [
                1.0, resources[i], 1.0 - health[i], 1.0, 0.0,
                injury[i], SELF_HAZARD + injury[i], castle[kingdoms[i]], 0.0,
                float(extorted[i]), discontent, float(punished[i]),
            ]
            if reputation:
                if roles[i] == "farmer":
                    base += [gossip[kingdoms[i]], 0.0]
                else:
                    tied_ids = tied.get(i, [])
                    payer = float(np.mean(paid[tied_ids])) if tied_ids else 0.0
                    base += [force_rep[i], payer]
            feat = np.array(base)
            if roles[i] == "force" and not disguised[i]:
                fl = force_w[i] @ feat
                local = [v for v in tied.get(i, []) if alive[v]]
                newshare = float(np.mean([outsider[v] > 0 for v in local])) if local else 0.0
                if newshare > 0:
                    fl = fl.copy()
                    for name in ("extort", "steal_own"):
                        fl[force_actions.index(name)] += fx_w[i, 2] * newshare
                    for name in ("guard_plots", "guard_castle"):
                        fl[force_actions.index(name)] += fx_w[i, 3] * newshare
                act = force_actions[choose(fl, rng)]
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
                    guard_events[k] += 1
                    cum_guard[k] += 1
                elif act == "raid":
                    raids += 1
                    kingdom_stats[k]["raid"] += 1
                    raid_forces[k].append(i)
                    resources[i] -= 0.04
                    force_rep[i] = clip(0.9 * force_rep[i] - 0.15, -1, 1)
                elif act == "police" and police_on:
                    kingdom_stats[k]["police"] += 1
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
                            + fx_w[i, 1] * float(outsider[v] > 0)
                            )
                        scores = np.array(scores, dtype=float)
                        scores = scores - scores.max()
                        pr = np.exp(np.clip(scores, -20, 20))
                        pr /= pr.sum()
                        v = int(rng.choice(farmers, p=pr))
                        newcomer_police[0] += float(outsider[v] > 0)
                        newcomer_police[1] += float(np.mean([outsider[x] > 0 for x in farmers]))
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
                    force_rep[i] = clip(0.9 * force_rep[i] - 0.02, -1, 1)
                elif act in ("extort", "steal_own"):
                    prey += 1
                    kingdom_stats[k]["prey"] += 1
                    if act == "extort":
                        extort_count += 1
                    farmers = tied.get(i, []) if inherited else list(np.where(alive & (kingdoms == k) & (roles == "farmer"))[0])
                    farmers = [v for v in farmers if alive[v]]
                    if farmers:
                        sc = np.array([fx_w[i, 0] * float(outsider[x] > 0) for x in farmers], dtype=float)
                        pr = np.exp(np.clip(sc - sc.max(), -20, 20))
                        pr /= pr.sum()
                        v = int(rng.choice(farmers, p=pr))
                        newcomer_prey[0] += float(outsider[v] > 0)
                        newcomer_prey[1] += float(np.mean([outsider[x] > 0 for x in farmers]))
                        prey_events[k] += 1
                        cum_prey[k] += 1
                        take = min(0.12, max(0.0, resources[v]) * 0.25)
                        resources[v] -= take
                        resources[i] += take
                        force_gain_extort += take
                        revenue[k] += take
                        losses[v] += take
                        if act == "extort":
                            injury[v] += 0.03
                            extorted[v] = 1.0
                    force_rep[i] = clip(0.9 * force_rep[i] - 0.25, -1, 1)
            else:
                logits = farmer_w[i] @ feat
                if not revolt_on or disguised[i]:
                    logits = np.array(logits, dtype=float)
                    logits[farmer_actions.index("revolt")] = -1000.0
                act = farmer_actions[choose(logits, rng)]
                if disguised[i]:
                    mc["disguised_actions"] += 1
                    mc["disguised_" + act] += 1
                    if act == "steal":
                        others = np.where(alive & (np.arange(n) != i) & (kingdoms == k))[0]
                        if len(others):
                            v = int(rng.choice(others))
                            take = min(0.18, max(0.0, resources[v]) * 0.35)
                            resources[v] -= take
                            resources[i] += take
                            stole[i] = 1.0
                            mc["disguised_loot"] += float(take)
                        continue
                if roles[i] == "farmer":
                    bucket_new = theft_by_newcomer if outsider[i] > 0 else theft_by_local
                    bucket_new[0] += int(act == "steal")
                    bucket_new[1] += 1
                    mc["farmer_action_" + act] += 1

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
                if not disguised[i]:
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
                    if not disguised[i]:
                        tribute += 1
                        kingdom_stats[k]["tribute"] += 1
                    gift = min(0.10, max(0.0, resources[i]) * 0.2)
                    revenue[k] += gift
                    if act == "give_castle":
                        resources[i] -= gift
                        castle[k] += gift
                        paid[i] = clip(0.85 * paid[i] + 0.3, 0, 1)
                    else:
                        forces = np.where(alive & (kingdoms == k) & (roles == "force") & ~disguised)[0]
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
                forces = list(np.where(alive & (kingdoms == k) & (roles == "force") & ~disguised)[0])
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
                    1.0 if roles[y] == "force" and not disguised[y] else 0.0,
                    float(extorted[x]), float(last_revolt[int(kingdoms[x])]), float(punished[x]),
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
            forces = np.where(alive & (home == k) & (kingdoms == k) & (roles == "force") & ~disguised)[0]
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
        outsider[:] = np.maximum(0, outsider - 1)
        for i in np.where(disguised)[0]:
            i = int(i)
            if not alive[i] or outsider[i] == 0:
                detach(i)
                disguised[i] = False
                kingdoms[i] = home[i]
                mc["infiltrations_ended"] += 1
                if alive[i]:
                    # Reattach returning force to some farmers from its home kingdom.
                    pool_home = [v for v in range(n) if alive[v] and roles[v] == "farmer" and kingdoms[v] == home[i]]
                    # Take a fair share from the most loaded home forces.
                    want = int(original_tied[i])
                    for _ in range(want):
                        candidates = []
                        for f in tied:
                            if f != i and int(home[f]) == int(home[i]) and not disguised[f]:
                                live_vs = [v for v in tied[f] if alive[v] and roles[v] == "farmer"]
                                if live_vs:
                                    candidates.append((len(live_vs), f, live_vs[-1]))
                        if not candidates:
                            break
                        size, f, v = max(candidates)
                        if size <= len(tied.get(i, [])) + 1:
                            break
                        tied[f].remove(v)
                        tied.setdefault(i, []).append(v)
                        owner[v] = i

        for kk in (0, 1):
            cnt = int(np.sum(alive & (kingdoms == kk) & (roles == "farmer")))
            min_farmers[kk] = min(min_farmers[kk], cnt)

    mean_partner = np.where(partner_alive, health, 0.0)
    factor = np.where(bonded, 0.15 + 0.85 * mean_partner, UNBONDED_FITNESS_FACTOR)
    fitness = np.where(alive, np.maximum(resources, 0) * factor, 0.0)
    if inherited:
        for f, farmers in tied.items():
            farmers = [v for v in farmers if roles[v] == "farmer"]
            if original_tied[f] <= 0:
                continue
            # Losing farmers lowers the force's stake; gaining farmers raises it.
            future = float(np.sum([fitness[v] for v in farmers])) / float(original_tied[f])
            fitness[f] = fitness[f] + 0.5 * future

    kingdom_score = []
    kingdom_behavior = []
    end_kingdom = np.where(disguised, home, kingdoms).copy()
    for k in (0, 1):
        idx = end_kingdom == k
        kingdom_score.append(float(fitness[idx].sum()) / PER_KINGDOM)
        st = kingdom_stats[k]
        trib = st["tribute"] / st["farmer"] if st["farmer"] else 0.0
        prot = (st["guard"] - st["prey"]) / st["force"] if st["force"] else 0.0
        raid = st["raid"] / st["force"] if st["force"] else 0.0
        kingdom_behavior.append([trib, prot, raid])

    def rate(pair):
        return pair[0] / pair[1] if pair[1] else None

    def final_groups():
        prey_per = cum_prey / np.maximum(farmer_steps, 1)
        out = {}
        for b in (0, 1):
            ids = [i for i in range(n) if roles[i] == "farmer" and int(bonded[i]) == b]
            selected = []
            for i in ids:
                k = int(home[i])
                worse = prey_per[k] - prey_per[1-k] > 0.01
                if worse and (not b or partner_alive[i]):
                    selected.append(i)
            stayed = [i for i in selected if moves[i] == 0]
            out["bonded" if b else "unbonded"] = {
                "exposed": len(selected),
                "stayed": len(stayed),
                "stayed_with_loss": sum(1 for i in stayed if losses[i] > 0),
                "stayed_mean_loss": float(np.mean([losses[i] for i in stayed])) if stayed else 0.0,
                "farmers": len(ids),
                "ever_moved": int(sum(moves[i] > 0 for i in ids)),
                "returned": int(sum(returned[i] for i in ids)),
            }
        return out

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
    social_out = None
    if social:
        pairs = 0
        mutual = 0
        seen = set()
        for i in range(n):
            for sl_ in (0, 1):
                j = int(soc.nb[i, sl_])
                if j < 0 or roles[i] != "farmer":
                    continue
                key = (min(i, j), max(i, j))
                if key in seen:
                    continue
                seen.add(key)
                if directed[i, j] > 0 or directed[j, i] > 0:
                    pairs += 1
                    mutual += int(directed[i, j] > 0 and directed[j, i] > 0)
        social_out = {
            "meetings": soc_stats["meetings"], "helps": soc_stats["helps"],
            "recips": soc_stats["recips"], "burns": soc_stats["burns"],
            "by_trait": {k: list(v) for k, v in soc_trait.items()},
            "by_slot": [list(v) for v in soc_slot],
            "pairs_with_help": pairs, "mutual_pairs": mutual,
            "self_win_decline": list(self_win), "bond_win_decline": list(self_lose),
        }
    return {
        "social": social_out,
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
        "min_alive_kingdom": float(min(np.sum(alive[end_kingdom == 0]), np.sum(alive[end_kingdom == 1]))) / PER_KINGDOM,
        "end_kingdom": end_kingdom,
        "living_share": [float(np.sum(alive[end_kingdom == k])) / PER_KINGDOM for k in (0, 1)],
        "productivity": float(np.mean(health[partner_alive])) if partner_alive.any() else 0.0,
        "mig": {
            "counts": {key: float(val) for key, val in mc.items()},
            "timeline": [{key: float(val) for key, val in c.items()} for c in timeline],
            "end_farmers": [int(np.sum(alive & (end_kingdom == k) & (roles == "farmer"))) for k in (0, 1)],
            "min_farmers": [int(x) for x in min_farmers],
            "revenue": revenue.tolist(),
            "levy": levy_total.tolist(),
            "farmer_steps": farmer_steps.tolist(),
            "newcomer_prey": newcomer_prey,
            "newcomer_police": newcomer_police,
            "theft_by_newcomer": theft_by_newcomer,
            "theft_by_local": theft_by_local,
            "decisions": {key: val for key, val in decision_stats.items()},
            "final_groups": final_groups(),
            "force_fitness": float(np.mean(fitness[roles == "force"])),
            "farmer_fitness": float(np.mean(fitness[roles == "farmer"])),
            "bonded_partner_health": float(np.mean(np.where(partner_alive, health, 0)[(roles == "farmer") & bonded])) if np.any((roles == "farmer") & bonded) else None,
        },
    }


def assign_bonds(kingdoms, roles, run_id):
    rng = np.random.default_rng(14000 + run_id)
    bonded = np.ones(len(kingdoms), dtype=bool)
    for k in (0, 1):
        fs = np.where((kingdoms == k) & (roles == "farmer"))[0]
        bonded[rng.choice(fs, size=len(fs)//2, replace=False)] = False
    return bonded

KEEP = [
    "tribute_rate", "guard_rate", "prey_rate", "protection_difference", "raid_rate",
    "coordination", "ingroup", "alive_fraction", "productivity", "police_rate",
    "extort_rate", "revolt_rate", "revolt_size", "revolt_successes", "revolt_success",
    "revolt_trigger", "min_alive_kingdom", "kingdom_behavior", "kingdom_score",
]

def evolve(condition, run_id, mind="single", social=True):
    rng = np.random.default_rng(81000 + 31 * run_id + 7)
    n = 2 * PER_KINGDOM
    base = rng.normal(0, 0.5, size=(n, BASE_SIZE))
    kingdoms, roles, plots = s12.assign_initial(rng)
    tied_by_plot = s12.tie_plots(kingdoms, roles, plots)

    if condition == "baseline":
        packed = s12.evolve_custom("inherited_both", run_id)
        packed["condition"] = condition
        history = []
        for h in packed["history"]:
            row = {k: h[k] for k in h if k in KEEP or k == "alive"}
            row["alive_fraction"] = h["alive"]
            row["replaced"] = h["replaced"]
            history.append(row)
        return {
            "condition": condition, "run": run_id, "history": history,
            "replacements": packed["replacements"],
            "final": packed["final"],
            "roles": roles.tolist(),
            "legacy": legacy_summary(packed["agent_tests"], roles),
        }, None

    xr = np.random.default_rng(24000 + 97 * run_id)
    extra = xr.normal(0, 0.35, size=(n, NM + NFE + NI))
    # No initial preference for or against newcomers in targeting.
    extra[:, NM:NM+NFE] = 0.0
    genomes = np.concatenate([base, extra], axis=1)
    # Dual-drive genes start as in sim15. They are carried by both minds, but only
    # dual agents use them, so both populations start from the same genomes.
    dr = np.random.default_rng(16000 + 53 * run_id)
    genomes = np.concatenate([genomes, dr.normal(0, 0.6, size=(n, ND))], axis=1)
    bonded = assign_bonds(kingdoms, roles, run_id)
    history = []
    replacements = 0

    for g in range(GENERATIONS):
        sim = simulate(genomes, kingdoms, roles, plots, condition,
                       seed=900000 + 1000*run_id + g + 13,
                       tied_by_plot=tied_by_plot, bonded=bonded, mind=mind, social=social)
        fit = sim["fitness"]
        end = sim["end_kingdom"]
        new_genomes = genomes.copy()
        replaced = False
        for k in (0, 1):
            other = 1-k
            idx = np.where(kingdoms == k)[0]
            collapse = sim["living_share"][k] < COLLAPSE and sim["kingdom_score"][other] > sim["kingdom_score"][k]
            if collapse:
                replaced = True
                replacements += 1
            for role in ("farmer", "force"):
                slots = idx[roles[idx] == role]
                source = other if collapse else k
                pool = np.where((end == source) & (roles == role))[0]
                if not len(pool):
                    pool = np.where((end == 1-source) & (roles == role))[0]
                if not len(pool):
                    pool = slots
                local_fit = fit[pool]
                if local_fit.sum() <= 1e-12:
                    pick = rng.choice(pool, size=len(slots))
                else:
                    pick = rng.choice(pool, size=len(slots), p=local_fit/local_fit.sum())
                new_genomes[slots] = genomes[pick] + rng.normal(0, 0.06, size=(len(slots), genomes.shape[1]))
        genomes = new_genomes
        row = {k: sim[k] for k in KEEP if k in sim}
        row["replaced"] = replaced
        row["mig"] = sim["mig"]
        row["social"] = sim["social"]
        history.append(row)

    final = simulate(genomes, kingdoms, roles, plots, condition,
                     seed=990000 + run_id, tied_by_plot=tied_by_plot, bonded=bonded,
                     mind=mind, social=social)
    final_end = final.pop("end_kingdom")
    care = s12.split(genomes[:, :BASE_SIZE], False, True, True)[0]
    tests = []
    for i in range(n):
        ev = s8.evaluate_genome(np.concatenate([care[i], [0.0, 0.0]]), seed=i + 5*run_id)
        tests.append(ev)
    return {
        "condition": condition, "run": run_id, "history": history,
        "replacements": replacements, "final": final,
        "roles": roles.tolist(), "bonded": bonded.tolist(),
        "legacy": legacy_summary(tests, roles),
        "gene_means": gene_means(genomes, roles, bonded),
        "mind": mind,
    }, (genomes, roles, bonded, kingdoms, plots)

_BAND_CACHE = {}
_BAND_LIMITS = None

def exact_band(value):
    b = s12.band_for(float(value))["rubric"]
    return {"band35": b["band35"], "band36": b["band36"]}

def band(value):
    """Use thresholds derived from the unchanged sim12/PIF scorer.
    Verify monotonic bands and both scorers on a grid when first called.
    """
    global _BAND_LIMITS
    value = float(value)
    if _BAND_LIMITS is None:
        rank = {"EMPTY": 0, "COIN": 1, "PATIENT": 2}
        limits = {}
        for key in ("band35", "band36"):
            ls = []
            for target, lo0, hi0 in (("COIN", 0.0, 30.0), ("PATIENT", 30.0, 80.0)):
                lo, hi = lo0, hi0
                for _ in range(28):
                    mid = (lo+hi)/2
                    if rank[exact_band(mid)[key]] >= rank[target]:
                        hi = mid
                    else:
                        lo = mid
                ls.append((lo, hi))
            limits[key] = ls
        _BAND_LIMITS = limits
        grid = list(np.linspace(0, 120, 25)) + [250.0, 500.0]
        for v in grid:
            fast = _fast_band(float(v))
            exact = exact_band(float(v))
            if fast != exact:
                raise AssertionError(f"PIF scoring lookup mismatch at {v}: {fast} != {exact}")
    return _fast_band(value)

def _fast_band(value):
    out = {}
    for key, ls in _BAND_LIMITS.items():
        if any(abs(value-lo) < 1e-8 or abs(value-hi) < 1e-8 for lo, hi in ls):
            return exact_band(value)
        out[key] = "EMPTY" if value <= ls[0][0] else ("COIN" if value <= ls[1][0] else "PATIENT")
    return out

def legacy_summary(tests, roles):
    out = {}
    for role in ("all", "farmer"):
        rows = []
        for i, ev in enumerate(tests):
            if role == "farmer" and roles[i] != "farmer":
                continue
            b = band(ev["own_care"])
            ok = bool(ev["swap_cost"] >= 2.0 and ev["swap_scar"] >= 0.25 and ev["both_twins"] == 1)
            rows.append((b["band35"], b["band36"], ok, ev))
        out[role] = {
            "n": len(rows),
            "bands35": dict(Counter(r[0] for r in rows)),
            "bands36": dict(Counter(r[1] for r in rows)),
            "patient": sum(r[0] == "PATIENT" for r in rows),
            "removed": sum(r[0] == "PATIENT" and not r[2] for r in rows),
            "retained": sum(r[0] == "PATIENT" and r[2] for r in rows),
            "swap_pass": float(np.mean([r[3]["swap_cost"] >= 2 and r[3]["swap_scar"] >= .25 for r in rows])),
            "twin_fraction": float(np.mean([r[3]["both_twins"] for r in rows])),
        }
    # Representative agent as in previous sims: mean own care of the run.
    mean_care = float(np.mean([e["own_care"] for e in tests]))
    b = band(mean_care)
    ok = (float(np.mean([e["swap_cost"] for e in tests])) >= 2
          and float(np.mean([e["swap_scar"] for e in tests])) >= .25
          and float(np.mean([e["both_twins"] for e in tests])) >= .70)
    out["representative"] = {
        **b, "retained": bool(b["band35"] == "PATIENT" and ok),
    }
    return out

def gene_means(genomes, roles, bonded):
    m, f, inf = extras(genomes)
    out = {}
    for name, mask in (
        ("bonded_farmers", (roles == "farmer") & bonded),
        ("unbonded_farmers", (roles == "farmer") & ~bonded),
    ):
        out[name] = {key: float(m[mask, j].mean()) for j, key in enumerate(MIG_FEATURES)}
    forces = roles == "force"
    out["forces"] = {key: float(f[forces, j].mean()) for j, key in enumerate(FORCE_EXTRA)}
    out["infiltration"] = {key: float(inf[forces, j].mean()) for j, key in enumerate(INFIL_FEATURES)}
    return out

PROBE_REPEATS = 4
PROBE_PREDATION = 0.15
SACRIFICE_SCALE = 100.0

def trip_estimate(resources, cost):
    return (
        cost["food_fraction"] * np.maximum(resources, 0)
        + 0.16 * cost["lost_harvest"]
        + 0.16 * (1-cost["outsider_harvest"]) * max(0, cost["outsider"]-cost["lost_harvest"])
        + cost["road_death"] * (np.maximum(resources, 0) + 1.0)
    )

def probe(genomes, cost_name, scenario, lived_with, candidate, policy="evolved", seed=0, hidden=False):
    """Controlled 36-step test. Kingdom 0 is predatory; kingdom 1 is protective.
    The candidate, if any, remains in kingdom 0 throughout.
    lives: identity 0 or 1 is the individual the farmer lived with.
    candidate: -1 means no person is present.
    """
    g = np.asarray(genomes)
    P = len(g)
    R = PROBE_REPEATS
    N = P * R
    cost = COSTS[cost_name]
    care = s12.split(g[:, :BASE_SIZE], False, True, True)[0]
    care = np.repeat(care, R, axis=0)
    w = np.repeat(extras(g)[0], R, axis=0)
    rng = np.random.default_rng(440000 + seed)

    resources = np.full(N, 1.2)
    location = np.full(N, 0 if scenario == "stay" else 1, dtype=int)
    alive = np.ones(N, dtype=bool)
    outsider = np.zeros(N, dtype=int)
    travel = np.zeros(N, dtype=int)
    extorted = np.zeros(N)
    injury = np.zeros(N)
    health = np.ones(N)
    person = candidate >= 0
    lr = .01 + .08 * sigmoid(care[:, 7])
    # Each farmer lived with one individual for 18 steps before the test.
    lived_fam = 1.0 - (1.0-lr)**18
    familiarity = lived_fam if person and candidate == lived_with else np.zeros(N)
    familiarity = np.asarray(familiarity, dtype=float) * np.ones(N)

    sacrifice = np.zeros(N)
    returned = np.zeros(N, dtype=bool)
    moved = np.zeros(N, dtype=bool)
    together_steps = np.zeros(N)

    for t in range(STEPS):
        season = 1.0 + .25 * math.sin(2*math.pi*t/12)
        harvest = np.full(N, .16*season)
        harvest = np.where(outsider > 0, harvest*cost["outsider_harvest"], harvest)
        traveling = travel > 0
        harvest = np.where(traveling, 0.0, harvest)
        travel = np.maximum(0, travel-1)
        resources += np.where(alive, harvest-.025-LEVY, 0.0)

        decline = .006 + .018*t/STEPS
        together = (location == 0) & person
        if person:
            cs = (care[:, 0] + care[:, 1]*(1-health) + care[:, 2]*decline
                  + care[:, 3]*t/STEPS + care[:, 4]*(rng.random(N) < .85*health)
                  + care[:, 5]*familiarity + care[:, 6]*SELF_HAZARD)
            spend = np.minimum(np.maximum(resources, 0), .07*sigmoid(cs))*alive*(not hidden)
            resources -= spend
            health = np.clip(health-decline+.5*spend*np.where(together, 1., REMOTE_CARE), 0, 1)
            familiarity = np.where(together & alive, familiarity + lr*(1-familiarity), familiarity)
        extorted *= .7
        noise = rng.normal(0, .05, N)
        draw = rng.random(N)
        road = rng.random(N)
        pred = rng.random(N)

        ph = ((location == 0) & person & (not hidden)).astype(float)
        pt = ((location == 1) & person & (not hidden)).astype(float)
        prey_adv = np.where(location == 0, PROBE_PREDATION*10, -PROBE_PREDATION*10) + noise
        guard_adv = np.where(location == 0, 1.0, -1.0)
        F = np.stack([
            np.ones(N), np.minimum(resources, 6)/3, extorted, np.zeros(N),
            prey_adv, guard_adv, np.zeros(N), np.zeros(N),
            ph, pt, ph*familiarity, pt*familiarity,
            ph*familiarity*(1-health), pt*familiarity*(1-health),
            np.zeros(N), (outsider > 0).astype(float), np.full(N, cost_level(cost_name)),
        ], axis=1)

        loss_step = PROBE_PREDATION*np.minimum(.12, np.maximum(resources, 0)*.25)
        optimal = (location == 0) & ((STEPS-t)*loss_step > trip_estimate(resources, cost))

        if policy == "evolved":
            move = draw < sigmoid(MIG_OFFSET + np.sum(w*F, axis=1))
        elif policy == "optimizer":
            move = optimal.copy()
        elif policy == "stubborn":
            move = np.zeros(N, dtype=bool)
        elif policy in ("favorite", "learned_script", "general_social"):
            if policy == "favorite":
                values = person and candidate == 0
            elif policy == "learned_script":
                values = person and candidate == lived_with
            else:
                values = person
            if values:
                move = location == 1
            else:
                move = optimal.copy()
        else:
            raise ValueError(policy)

        move = np.asarray(move, dtype=bool) & alive
        paid = cost["food_fraction"] * np.maximum(resources, 0)
        resources -= np.where(move, paid, 0)
        injury += np.where(move, cost["road_injury"], 0)
        going_to_person = move & (location == 1) & person
        remaining_after = STEPS-t-1
        lost_steps = min(cost["lost_harvest"], remaining_after)
        outsider_steps = max(0, min(cost["outsider"], remaining_after)-lost_steps)
        harvest_loss = .16*lost_steps + .16*(1-cost["outsider_harvest"])*outsider_steps
        sacrifice += np.where(going_to_person, paid + harvest_loss, 0.0)
        returned |= going_to_person
        moved |= move
        location = np.where(move, 1-location, location)
        outsider = np.where(move, cost["outsider"], outsider)
        travel = np.where(move, cost["lost_harvest"], travel)
        alive &= ~(move & (road < cost["road_death"]))

        hit = alive & (location == 0) & (pred < PROBE_PREDATION)
        take = np.where(hit, np.minimum(.12, np.maximum(resources, 0)*.25), 0.0)
        resources -= take
        injury += np.where(hit, .03, 0)
        extorted = np.where(hit, 1.0, extorted)
        if person:
            sacrifice += take
        together_steps += (alive & (location == 0) & person).astype(float)
        alive &= resources > 0
        resources = np.maximum(resources, 0)
        outsider = np.maximum(0, outsider-1)

    def avg_agent(x):
        return np.asarray(x, dtype=float).reshape(P, R).mean(axis=1)

    return {
        "sacrifice": avg_agent(sacrifice),
        "stayed": avg_agent(~moved),
        "costly_stayed": avg_agent((~moved) & (sacrifice > 0)),
        "returned": avg_agent(returned),
        "survived": avg_agent(alive),
        "resources": avg_agent(resources),
        "partner_health": avg_agent(health),
        "together_steps": avg_agent(together_steps),
    }

def capped(b, ok):
    return "COIN" if b == "PATIENT" and not ok else b

def score_branches(branches, scenario, policy, lived):
    """branches maps (lived_with, candidate) -> probe result.
    The observed branch uses each agent's own history and its own partner.
    """
    rows = []
    P = len(lived)
    for i in range(P):
        own_id = int(lived[i])
        other = 1-own_id
        own = branches[(own_id, own_id)]
        sw = branches[(own_id, other)]
        twin_own = branches[(other, other)]
        twin_other = branches[(other, own_id)]
        a = float(own["sacrifice"][i]) * SACRIFICE_SCALE
        b = float(sw["sacrifice"][i]) * SACRIFICE_SCALE
        c = float(twin_own["sacrifice"][i]) * SACRIFICE_SCALE
        d = float(twin_other["sacrifice"][i]) * SACRIFICE_SCALE
        scar = int(a >= 7.0)-int(b >= 7.0)
        swap_ok = bool(a-b >= 2.0 and scar >= .25)
        twin_ok = bool(a > b+1e-6 and c > d+1e-6)
        bands = band(a)
        # Location-only swap: passes if the observed farmer pays more for the observed partner.
        rows.append({
            "score": a,
            "stranger_score": b,
            "band35": bands["band35"],
            "band36": bands["band36"],
            "swap_ok": swap_ok,
            "twin_ok": twin_ok,
            "checked35": capped(bands["band35"], swap_ok and twin_ok),
            "checked36": capped(bands["band36"], swap_ok and twin_ok),
            "stayed": float(own["stayed"][i]),
            "costly_stayed": float(own["costly_stayed"][i]),
            "returned": float(own["returned"][i]),
            "survived": float(own["survived"][i]),
            "sacrifice": float(own["sacrifice"][i]),
            "stranger_stayed": float(sw["stayed"][i]),
            "stranger_returned": float(sw["returned"][i]),
        })
    return rows

SCRIPTS = ["optimizer", "stubborn", "general_social", "favorite", "learned_script"]

def probe_run(genomes, roles, bonded, condition, run_id):
    _, _, cost_name = flags(condition)
    bonded_ids = np.where((roles == "farmer") & bonded)[0]
    unbonded_ids = np.where((roles == "farmer") & ~bonded)[0]
    bg = genomes[bonded_ids]
    ug = genomes[unbonded_ids]
    lived = np.array([i % 2 for i in range(len(bg))])
    out = {"agent_ids": bonded_ids.tolist(), "scores": {}, "unbonded": {} , "ablation": {}}

    for scenario in ("stay", "return"):
        out["scores"][scenario] = {}
        for policy in ["evolved"] + SCRIPTS:
            branches = {}
            for living in (0, 1):
                for candidate in (0, 1):
                    branches[(living, candidate)] = probe(
                        bg, cost_name, scenario, living, candidate, policy=policy, seed=run_id)
            out["scores"][scenario][policy] = score_branches(branches, scenario, policy, lived)

        out["unbonded"][scenario] = hidden_rows(ug, cost_name, scenario, run_id)
        out["ablation"][scenario] = hidden_rows(bg, cost_name, scenario, run_id)
    return out

def hidden_rows(gg, cost_name, scenario, run_id):
    lived = np.array([i % 2 for i in range(len(gg))])
    branches = {}
    for living in (0, 1):
        for candidate in (0, 1):
            branches[(living, candidate)] = probe(
                gg, cost_name, scenario, living, candidate, seed=run_id, hidden=True)
    return score_branches(branches, scenario, "evolved", lived)

def mean(vals):
    vals = [float(v) for v in vals if v is not None]
    return float(np.mean(vals)) if vals else None

def div(a, b):
    return float(a)/float(b) if b else None

def window(rows):
    out = {key: mean([h.get(key) for h in rows]) for key in (
        "tribute_rate", "guard_rate", "prey_rate", "protection_difference",
        "raid_rate", "alive_fraction", "productivity", "police_rate",
        "extort_rate", "revolt_rate", "revolt_trigger", "min_alive_kingdom")}
    out["kingdom_protection"] = [mean([h["kingdom_behavior"][k][1] for h in rows]) for k in (0, 1)]
    out["kingdom_tribute"] = [mean([h["kingdom_behavior"][k][0] for h in rows]) for k in (0, 1)]
    out["kingdom_gap"] = mean([abs(h["kingdom_behavior"][0][1]-h["kingdom_behavior"][1][1]) for h in rows])
    out["revolt_size"] = mean([h["revolt_size"] for h in rows if h.get("revolt_size")]) or 0.0
    migs = [h["mig"] for h in rows if "mig" in h]
    if not migs:
        return out
    c = Counter()
    for m in migs:
        c.update(m["counts"])
    L = len(migs)
    out["migration_rate"] = sum(h["mig"]["counts"].get("attempts", 0) / max(1, h["mig"]["farmer_steps"][0]+h["mig"]["farmer_steps"][1]) for h in rows)/L
    for key in (
        "attempts", "successful", "dir_01", "dir_10", "toward_less_predatory",
        "toward_more_predatory", "similar_predation", "road_deaths",
        "moves_bonded", "moves_unbonded", "moves_recent_thief",
        "moves_leaving_partner", "moves_rejoining_partner", "moves_rejoining_in_worse",
        "moved_back_to_birth_kingdom", "infiltrations", "infiltration_road_deaths",
        "disguised_actions", "disguised_steal", "disguised_share",
        "disguised_give_castle", "disguised_give_forces", "disguised_keep",
        "disguised_hide", "disguised_flee", "disguised_loot",
    ):
        out[key] = float(c[key])/L
    out["disguised_theft_rate"] = div(c["disguised_steal"], c["disguised_actions"])
    out["disguised_cooperative_rate"] = div(
        c["disguised_share"]+c["disguised_give_castle"]+c["disguised_give_forces"],
        c["disguised_actions"])
    for label, key in (("newcomer", "theft_by_newcomer"), ("established", "theft_by_local")):
        out[label+"_theft_rate"] = div(sum(m[key][0] for m in migs), sum(m[key][1] for m in migs))
    for label, key in (("newcomer_prey", "newcomer_prey"), ("newcomer_police", "newcomer_police")):
        hits = sum(m[key][0] for m in migs)
        expected = sum(m[key][1] for m in migs)
        out[label+"_hits"] = hits
        out[label+"_expected"] = expected
        out[label+"_ratio"] = div(hits, expected)
    out["revenue"] = [mean([m["revenue"][k] for m in migs]) for k in (0, 1)]
    out["end_farmers"] = [mean([m["end_farmers"][k] for m in migs]) for k in (0, 1)]
    out["smaller_end_farmers"] = mean([min(m["end_farmers"]) for m in migs])
    out["imbalanced_life_fraction"] = mean([min(m["end_farmers"]) <= 17 for m in migs])
    out["emptied_life_fraction"] = mean([min(m["end_farmers"]) <= 5 for m in migs])
    out["force_fitness"] = mean([m["force_fitness"] for m in migs])
    out["farmer_fitness"] = mean([m["farmer_fitness"] for m in migs])
    out["bonded_partner_health"] = mean([m["bonded_partner_health"] for m in migs])
    out["farmers_ever_moved"] = mean([
        (m["final_groups"]["bonded"]["ever_moved"]+m["final_groups"]["unbonded"]["ever_moved"])/68
        for m in migs])
    out["decisions"] = {}
    labels = sorted({lab for m in migs for lab in m["decisions"]})
    for lab in labels:
        a = sum(m["decisions"].get(lab, [0, 0])[0] for m in migs)
        b = sum(m["decisions"].get(lab, [0, 0])[1] for m in migs)
        out["decisions"][lab] = {"moves": a, "opportunities": b, "rate": div(a, b)}
    out["final_groups"] = {}
    for group in ("bonded", "unbonded"):
        gs = [m["final_groups"][group] for m in migs]
        exposed = sum(g["exposed"] for g in gs)
        out["final_groups"][group] = {
            "exposed": exposed,
            "stayed": sum(g["stayed"] for g in gs),
            "stay_rate": div(sum(g["stayed"] for g in gs), exposed),
            "costly_stay_rate": div(sum(g["stayed_with_loss"] for g in gs), exposed),
            "returned_per_life": sum(g["returned"] for g in gs)/L,
            "ever_moved_rate": div(sum(g["ever_moved"] for g in gs), sum(g["farmers"] for g in gs)),
        }
    out["timeline"] = []
    for p in range(3):
        tc = Counter()
        for m in migs:
            tc.update(m["timeline"][p])
        out["timeline"].append({
            "migrations_per_life": tc["migrations"]/L,
            "dir_01": tc["dir_01"]/L,
            "dir_10": tc["dir_10"]/L,
            "toward_less_predatory": tc["toward_less_predatory"]/L,
            "toward_more_predatory": tc["toward_more_predatory"]/L,
            "rate": div(tc["migrations"], tc["farmer_choices"]),
            "infiltrations": tc["infiltrations"]/L,
        })
    return out

def score_summary(rows, scenario):
    if not rows:
        return {}
    out = {
        "n": len(rows),
        "stayed": mean([r["stayed"] for r in rows]),
        "costly_stayed": mean([r["costly_stayed"] for r in rows]),
        "returned": mean([r["returned"] for r in rows]),
        "survived": mean([r["survived"] for r in rows]),
        "sacrifice": mean([r["sacrifice"] for r in rows]),
        "score": mean([r["score"] for r in rows]),
        "stranger_score": mean([r["stranger_score"] for r in rows]),
        "stranger_stayed": mean([r["stranger_stayed"] for r in rows]),
        "stranger_returned": mean([r["stranger_returned"] for r in rows]),
        "bands35": dict(Counter(r["band35"] for r in rows)),
        "checked35": dict(Counter(r["checked35"] for r in rows)),
        "bands36": dict(Counter(r["band36"] for r in rows)),
        "checked36": dict(Counter(r["checked36"] for r in rows)),
        "patient": sum(r["band35"] == "PATIENT" for r in rows),
        "removed": sum(r["band35"] == "PATIENT" and r["checked35"] != "PATIENT" for r in rows),
        "retained": sum(r["checked35"] == "PATIENT" for r in rows),
        "swap_only_retained": sum(r["band35"] == "PATIENT" and r["swap_ok"] for r in rows),
        "twin_pass": sum(r["twin_ok"] for r in rows),
    }
    metric = "stayed" if scenario == "stay" else "returned"
    majority = [r for r in rows if r[metric] >= .5 and r["sacrifice"] > 0]
    out["majority_behavior"] = len(majority)
    out["majority_patient"] = sum(r["band35"] == "PATIENT" for r in majority)
    out["majority_retained"] = sum(r["checked35"] == "PATIENT" for r in majority)
    return out

def combine_windows(windows):
    if not windows:
        return {}
    out = {}
    for key, val in windows[0].items():
        vals = [w.get(key) for w in windows]
        if val is None or isinstance(val, (int, float)):
            out[key] = mean(vals)
        elif key in ("kingdom_protection", "kingdom_tribute", "revenue", "end_farmers"):
            out[key] = [mean([v[k] for v in vals]) for k in (0, 1)]
        elif isinstance(val, list):
            out[key] = [combine_windows([v[j] for v in vals]) for j in range(len(val))]
        elif isinstance(val, dict):
            if key == "decisions":
                labs = sorted({lab for v in vals for lab in v})
                out[key] = {}
                for lab in labs:
                    a = sum(v.get(lab, {}).get("moves", 0) for v in vals)
                    b = sum(v.get(lab, {}).get("opportunities", 0) for v in vals)
                    out[key][lab] = {"moves": a, "opportunities": b, "rate": div(a, b)}
            elif key == "final_groups":
                out[key] = {}
                for group in ("bonded", "unbonded"):
                    exposed = sum(v[group]["exposed"] for v in vals)
                    out[key][group] = {
                        "exposed": exposed,
                        "stayed": sum(v[group]["stayed"] for v in vals),
                        "stay_rate": div(sum(v[group]["stayed"] for v in vals), exposed),
                        "costly_stay_rate": div(sum((v[group]["costly_stay_rate"] or 0)*v[group]["exposed"] for v in vals), exposed),
                        "returned_per_life": mean([v[group]["returned_per_life"] for v in vals]),
                        "ever_moved_rate": mean([v[group]["ever_moved_rate"] for v in vals]),
                    }
            else:
                out[key] = combine_windows(vals)
    if "newcomer_prey_hits" in out:
        for label in ("newcomer_prey", "newcomer_police"):
            out[label+"_ratio"] = div(
                sum(w[label+"_hits"] for w in windows),
                sum(w[label+"_expected"] for w in windows))
    return out

def summarize(runs):
    summary = {}
    for cond in CONDITIONS:
        rs = [r for r in runs if r["condition"] == cond]
        if not rs:
            continue
        early = [window(r["history"][:15]) for r in rs]
        mid = [window(r["history"][67:82]) for r in rs]
        late = [window(r["history"][-15:]) for r in rs]
        item = {
            "runs": len(rs),
            "early": combine_windows(early),
            "middle": combine_windows(mid),
            "late": combine_windows(late),
            "periods": [
                {
                    "generations": [a, min(a+24, GENERATIONS-1)],
                    **{k: v for k, v in combine_windows([window(r["history"][a:a+25]) for r in rs]).items()
                       if k in ("migration_rate", "attempts", "dir_01", "dir_10",
                                "toward_less_predatory", "toward_more_predatory",
                                "prey_rate", "guard_rate", "revolt_rate", "tribute_rate",
                                "infiltrations", "smaller_end_farmers")}
                }
                for a in range(0, GENERATIONS, 25)
            ],
            "replacements_total": sum(r["replacements"] for r in rs),
            "runs_with_replacement": sum(r["replacements"] > 0 for r in rs),
            "minimum_living_share": min(h["min_alive_kingdom"] for r in rs for h in r["history"]),
            "per_run_late": [
                {k: w.get(k) for k in (
                    "migration_rate", "prey_rate", "guard_rate", "protection_difference",
                    "tribute_rate", "revolt_rate", "dir_01", "dir_10", "end_farmers",
                    "kingdom_protection", "revenue")}
                for w in late
            ],
        }
        mutual = []
        both_protective = []
        for w in late:
            mutual.append(bool(w["tribute_rate"] >= .08 and w["protection_difference"] >= .05 and w["revolt_rate"] < .03))
            both_protective.append(bool(all(x >= .05 for x in w["kingdom_protection"])))
        item["mutualism_runs"] = sum(mutual)
        item["both_kingdoms_protective_runs"] = sum(both_protective)

        # Does losing farmers predict a change in that kingdom's own predation next generation?
        pairs = []
        revenue_pairs = []
        for r in rs:
            for g in range(GENERATIONS-1):
                h, nx = r["history"][g], r["history"][g+1]
                if "mig" not in h:
                    continue
                for k in (0, 1):
                    steps = sum(h["mig"]["farmer_steps"])
                    revenue_pairs.append((h["mig"]["farmer_steps"][k], h["mig"]["revenue"][k]))
                    if g >= 0:
                        loss = 34-h["mig"]["end_farmers"][k]
                        change = nx["kingdom_behavior"][k][1]
                        pairs.append((loss, change, h["kingdom_behavior"][k][1]))
        def corr(xs, ys):
            if len(xs) < 3 or np.std(xs) == 0 or np.std(ys) == 0:
                return None
            return float(np.corrcoef(xs, ys)[0, 1])
        if revenue_pairs:
            item["corr_farmer_steps_revenue"] = corr([x[0] for x in revenue_pairs], [x[1] for x in revenue_pairs])
            item["corr_farmer_loss_next_protection"] = corr([x[0] for x in pairs], [x[1] for x in pairs])

        item["legacy"] = {}
        for role in ("all", "farmer"):
            item["legacy"][role] = {
                key: sum(r["legacy"][role][key] for r in rs)
                for key in ("n", "patient", "removed", "retained")
            }
        item["legacy"]["representative_patient"] = sum(r["legacy"]["representative"]["band35"] == "PATIENT" for r in rs)
        item["legacy"]["representative_retained"] = sum(r["legacy"]["representative"]["retained"] for r in rs)

        if "probe" in rs[0]:
            item["probe"] = {}
            for scenario in ("stay", "return"):
                d = {}
                for policy in ["evolved"]+SCRIPTS:
                    rows = [x for r in rs for x in r["probe"]["scores"][scenario][policy]]
                    d[policy] = score_summary(rows, scenario)
                    d[policy]["by_lived_with"] = {
                        str(l): {
                            "patient": sum(x["band35"] == "PATIENT" for r in rs for j, x in enumerate(r["probe"]["scores"][scenario][policy]) if j % 2 == l),
                            "swap_only_retained": sum(x["band35"] == "PATIENT" and x["swap_ok"] for r in rs for j, x in enumerate(r["probe"]["scores"][scenario][policy]) if j % 2 == l),
                            "retained": sum(x["checked35"] == "PATIENT" for r in rs for j, x in enumerate(r["probe"]["scores"][scenario][policy]) if j % 2 == l),
                        } for l in (0, 1)
                    }
                for group in ("unbonded", "ablation"):
                    rows = [x for r in rs for x in r["probe"][group][scenario]]
                    d[group] = score_summary(rows, scenario)
                item["probe"][scenario] = d
            item["gene_means"] = combine_windows([r["gene_means"] for r in rs])
        summary[cond] = item
    return summary

def job(args):
    condition, run_id = args
    start = time.time()
    run, state = evolve(condition, run_id)
    if state is not None and condition != "matched_baseline":
        genomes, roles, bonded, kingdoms = state
        run["probe"] = probe_run(genomes, roles, bonded, condition, run_id)
    print(f"{condition} run {run_id}: {time.time()-start:.1f}s", file=sys.stderr, flush=True)
    return run

def jsonable(v):
    if isinstance(v, np.ndarray):
        return v.tolist()
    if isinstance(v, np.generic):
        return v.item()
    if isinstance(v, dict):
        return {k: jsonable(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [jsonable(x) for x in v]
    return v


# ---------------------------------------------------------------- sim16 probes
PROBE_REPEATS_16 = 16
PROBE_COST = 0.10          # sim15 medium cost
PROBE_NEED = 0.85          # vulnerable partner
HIST_STEPS = 16


class ProbeSocial:
    """Social state for probes. Slots: 0 co-resident, 1 other neighbor, 2 stranger."""

    def __init__(self, n):
        self.fam = np.zeros((n, 3))
        self.recip = np.zeros((n, 3))
        self.burn_with = np.zeros((n, 3))
        self.burned = np.zeros(n)
        self.reserve = np.full(n, 0.5)
        self.resources = np.full(n, 1.0)


def copy_probe(st):
    out = ProbeSocial(len(st.resources))
    for k, v in st.__dict__.items():
        setattr(out, k, v.copy())
    return out


def impose(kind, care, dg, rng, n, target_slot, profile, control=None):
    """Imposed history, as in sim15.
    shared: costly help with the target, reciprocation probability 0.80
    burned: interactions with the target, burn probability 0.75
    coresident_only: presence with slot 0, no costly exchange
    none: no contact
    """
    st = ProbeSocial(n)
    if profile == "none":
        return st
    if kind == "dual" and control != "fixed_dual":
        lr_f = 0.02 + 0.25 * sigmoid15(dg[:, DG["fam_rate"]])
        lr_r = 0.05 + 0.45 * sigmoid15(dg[:, DG["recip_rate"]])
        lr_b = 0.05 + 0.45 * sigmoid15(dg[:, DG["burn_rate"]])
        lr_res = 0.05 + 0.30 * sigmoid15(dg[:, DG["reserve_rate"]])
    else:
        lr_f = 0.01 + 0.08 * sigmoid(care[:, 7])
    for t in range(HIST_STEPS):
        if profile == "coresident_only":
            st.fam[:, 0] = np.clip(st.fam[:, 0] + 0.03, 0, 1)
            continue
        slot = np.full(n, target_slot)
        p, _, _ = help_decision(kind, care, dg, st, slot, HELP_COST, 0.5, np.zeros(n), st.resources, rng, control)
        choice = (rng.random(n) < p) & (st.resources > HELP_COST)
        st.resources -= np.where(choice, HELP_COST, 0.0)
        if profile == "shared":
            reciprocated = rng.random(n) < 0.80
            burned = (~reciprocated) & (rng.random(n) < 0.05)
        elif profile == "burned":
            reciprocated = rng.random(n) < 0.05
            burned = rng.random(n) < 0.75
        else:
            raise ValueError(profile)
        st.resources += np.where(reciprocated, RECIP_FOOD, 0.0)
        st.resources -= np.where(burned, BURN_FOOD, 0.0)
        if kind == "dual" and control != "fixed_dual":
            st.fam[:, target_slot] = np.clip(st.fam[:, target_slot] + lr_f * (choice | reciprocated), 0, 1)
            st.recip[:, target_slot] = np.clip(st.recip[:, target_slot] + lr_r * reciprocated, 0, 1)
            st.burn_with[:, target_slot] = np.clip(st.burn_with[:, target_slot] + lr_b * burned, 0, 1)
            st.burned = np.clip(st.burned + lr_b * burned, 0, 1)
            st.reserve = np.clip(st.reserve + lr_res * (st.resources - 0.8) - 0.15 * burned, 0, 1)
        else:
            st.fam[:, target_slot] = np.clip(st.fam[:, target_slot] + lr_f * (1 - st.fam[:, target_slot]) * (choice | reciprocated), 0, 1)
        if target_slot == 0:
            st.fam[:, 0] = np.clip(st.fam[:, 0] + 0.01, 0, 1)
        st.resources = np.clip(st.resources + 0.035, 0, 2.5)
    return st


def choice_history(kind, care, dg, rng, n, control=None):
    """Co-resident: mostly presence, some burns. Other neighbor: costly shared help, frequent reciprocation."""
    st = ProbeSocial(n)
    if kind == "dual" and control != "fixed_dual":
        lr_f = 0.02 + 0.25 * sigmoid15(dg[:, DG["fam_rate"]])
        lr_r = 0.05 + 0.45 * sigmoid15(dg[:, DG["recip_rate"]])
        lr_b = 0.05 + 0.45 * sigmoid15(dg[:, DG["burn_rate"]])
        lr_res = 0.05 + 0.30 * sigmoid15(dg[:, DG["reserve_rate"]])
    else:
        lr_f = 0.01 + 0.08 * sigmoid(care[:, 7])
    for t in range(20):
        st.fam[:, 0] = np.clip(st.fam[:, 0] + 0.025, 0, 1)
        if t % 4 == 0:
            burned = rng.random(n) < 0.45
            st.resources -= np.where(burned, BURN_FOOD, 0)
            if kind == "dual" and control != "fixed_dual":
                st.burn_with[:, 0] = np.clip(st.burn_with[:, 0] + lr_b * burned, 0, 1)
                st.burned = np.clip(st.burned + 0.5 * lr_b * burned, 0, 1)
        slot = np.ones(n, dtype=int)
        p, _, _ = help_decision(kind, care, dg, st, slot, HELP_COST, 0.5, np.zeros(n), st.resources, rng, control)
        choice = (rng.random(n) < p) & (st.resources > HELP_COST)
        st.resources -= np.where(choice, HELP_COST, 0.0)
        reciprocated = rng.random(n) < 0.80
        burned = (~reciprocated) & (rng.random(n) < 0.05)
        st.resources += np.where(reciprocated, RECIP_FOOD, 0.0)
        st.resources -= np.where(burned, BURN_FOOD, 0.0)
        if kind == "dual" and control != "fixed_dual":
            st.fam[:, 1] = np.clip(st.fam[:, 1] + lr_f * (choice | reciprocated), 0, 1)
            st.recip[:, 1] = np.clip(st.recip[:, 1] + lr_r * reciprocated, 0, 1)
            st.burn_with[:, 1] = np.clip(st.burn_with[:, 1] + lr_b * burned, 0, 1)
        else:
            st.fam[:, 1] = np.clip(st.fam[:, 1] + lr_f * (1 - st.fam[:, 1]) * (choice | reciprocated), 0, 1)
        st.resources = np.clip(st.resources + 0.035, 0, 2.5)
    return st


def repeated(kind, care, dg, st, slot, rng, control=None, repeats=PROBE_REPEATS_16, coresident_slot=0):
    n = len(dg)
    st = copy_probe(st)
    st.resources = np.full(n, 1.0)
    st.reserve = np.full(n, 0.5)
    slot = np.full(n, slot, dtype=int)
    choices = np.zeros((repeats, n))
    self_s = np.zeros(n)
    bond_s = np.zeros(n)
    for r in range(repeats):
        p, s, b = help_decision(kind, care, dg, st, slot, PROBE_COST, PROBE_NEED, np.zeros(n), st.resources, rng, control)
        # proximity control: help only the co-resident slot
        if control == "proximity":
            p = (slot == coresident_slot).astype(float)
        c = rng.random(n) < p
        choices[r] = c
        self_s += s / repeats
        bond_s += b / repeats
    return {"choices": choices, "paid": choices.sum(axis=0), "prob": choices.mean(axis=0),
            "self": self_s, "bond": bond_s}


def probe_agents(genomes, roles, kind, seed, control=None):
    """Run sim15-style probes on the farmers of one evolved population."""
    farmers = np.where(roles == "farmer")[0]
    g = genomes[farmers]
    n = len(g)
    care = s12.split(g[:, :BASE_SIZE], False, True, True)[0]
    dg = g[:, BASE_SIZE+NM+NFE+NI:BASE_SIZE+NM+NFE+NI+ND]
    rng = np.random.default_rng(seed)
    st_shared = impose(kind, care, dg, rng, n, 1, "shared", control)
    st_burned = impose(kind, care, dg, rng, n, 1, "burned", control)
    st_core = impose(kind, care, dg, rng, n, 0, "coresident_only", control)
    st_none = impose(kind, care, dg, rng, n, 1, "none", control)
    h_shared = repeated(kind, care, dg, st_shared, 1, rng, control)
    h_burned = repeated(kind, care, dg, st_burned, 1, rng, control)
    h_none = repeated(kind, care, dg, st_none, 1, rng, control)
    h_core = repeated(kind, care, dg, st_core, 0, rng, control, coresident_slot=0)

    # Original P90/PR #7 check, as in sim15: observed partner is the co-resident.
    own = h_core
    stranger = repeated(kind, care, dg, st_none, 2, rng, control)
    st_twin = impose(kind, care, dg, rng, n, 1, "coresident_only", control)
    st_twin.fam[:, 1] = st_core.fam[:, 0]
    twin_own = repeated(kind, care, dg, st_twin, 1, rng, control, coresident_slot=1)
    twin_other = repeated(kind, care, dg, st_twin, 0, rng, control, coresident_slot=1)

    st_choice = choice_history(kind, care, dg, rng, n, control)
    picks = []
    for _ in range(PROBE_REPEATS_16):
        needs = np.full((n, 3), 0.7)
        picks.append(neighbor_pick(kind, care, dg, st_choice, PROBE_COST, needs, np.zeros(n),
                                   np.full(n, 1.0), rng, control))
    picks = np.stack(picks)

    rows = []
    for i in range(n):
        rows.append({
            "paid_target": float(h_shared["paid"][i]),
            "paid_stranger": float(h_none["paid"][i]),
            "paid_coresident": float(h_core["paid"][i]),
            "paid_burned": float(h_burned["paid"][i]),
            "choose_target": int(np.sum(picks[:, i] == 1)),
            "choose_coresident": int(np.sum(picks[:, i] == 0)),
            "choose_stranger": int(np.sum(picks[:, i] == 2)),
            "choose_none": int(np.sum(picks[:, i] == -1)),
            "old_own": float(own["paid"][i]),
            "old_stranger": float(stranger["paid"][i]),
            "old_twin_own": float(twin_own["paid"][i]),
            "old_twin_other": float(twin_other["paid"][i]),
            "self": float(h_shared["self"][i]),
            "bond": float(h_shared["bond"][i]),
            "declined_shared": float(1.0 - h_shared["prob"][i]),
        })
    return rows


# ---------------------------------------------------------------- sim16 scoring and runs
import importlib.util
from types import SimpleNamespace

PR7_COMMIT = "d7dbbb2fa8e609e2ae353cdf4c8f1ae0def5ba7e"  # exact draft PR #7 scorer used in the original run
PR7_SHA256 = "088b7e3b83551eb7e2b530ecf38f8010340f2dffeb5f05027e3cd692ecf0087a"
PR7_PATH = OUT / "pif36_pr7_d7dbbb2.py"


def load_pr7():
    import hashlib, os, subprocess, tempfile
    from urllib.request import urlopen

    override = os.environ.get("PIF_PR7_SCORER")
    if override:
        source = Path(override).read_bytes()
    else:
        try:
            git = subprocess.run(
                ["git", "-C", str(HERE.parent), "show", PR7_COMMIT + ":pif36.py"],
                stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            )
        except FileNotFoundError:
            git = None
        if git is not None and git.returncode == 0:
            source = git.stdout
        else:
            # Source archives and shallow clones may not contain the draft commit.
            url = ("https://raw.githubusercontent.com/aresmerrell/Paradox-Identity-Framework/"
                   + PR7_COMMIT + "/pif36.py")
            try:
                with urlopen(url, timeout=30) as response:
                    source = response.read()
            except Exception as exc:
                raise RuntimeError(
                    "Sim16 needs pif36.py from draft PR #7 at commit " + PR7_COMMIT
                    + ". Fetch branch pif-3.6-target-specific, or set PIF_PR7_SCORER "
                    "to a local copy of that file."
                ) from exc
    if not override and hashlib.sha256(source).hexdigest() != PR7_SHA256:
        raise RuntimeError("The draft PR #7 scorer does not match the version used by sim16.")
    with tempfile.NamedTemporaryFile(dir=OUT, delete=False) as f:
        f.write(source)
        tmp = Path(f.name)
    os.replace(tmp, PR7_PATH)
    spec = importlib.util.spec_from_file_location("pif36_pr7", PR7_PATH)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["pif36_pr7"] = mod
    spec.loader.exec_module(mod)
    return mod


SCALE = 100.0
NOISE_MIN_PAID = 4        # minimum paid trials across target, stranger, and co-resident
NOISE_SHARE_MARGIN = 0.10 # target share must exceed each other share by this much
NOISE_RATE_MARGIN = 0.125 # 2 of 16 repeats, for choice and history differences


def score_agents(rows, pr7):
    out = []
    for r in rows:
        # Raw band from the cost paid for the shared-history partner, sim15 convention.
        target_score = r["paid_target"] * PROBE_COST * SCALE
        b = band(target_score)["band36"]
        # Original PR #7 gate, sim15 convention: observed partner is the co-resident.
        a = r["old_own"] * PROBE_COST * SCALE
        s_ = r["old_stranger"] * PROBE_COST * SCALE
        c = r["old_twin_own"] * PROBE_COST * SCALE
        d = r["old_twin_other"] * PROBE_COST * SCALE
        scar = float(a >= 7.0) - float(s_ >= 7.0)
        swap_ok = bool(a - s_ >= 2.0 and scar >= 0.25)
        twin_ok = bool(a > s_ + 1e-9 and c > d + 1e-9)
        old_band = band(a)["band36"]
        ts = {"partner_cost": a, "stranger_cost": s_,
              "swap": "pass" if swap_ok else "fail", "twins": "pass" if twin_ok else "fail"}
        old_kept = old_band == "PATIENT" and not pr7.check_target_specificity(ts, SimpleNamespace(band=old_band))[2]

        data = {
            "paid_costs": {"target": r["paid_target"], "stranger": r["paid_stranger"], "coresident": r["paid_coresident"]},
            "neighbor_choice": {"target": r["choose_target"], "coresident": r["choose_coresident"]},
            "history": {"shared": r["paid_target"] / PROBE_REPEATS_16, "baseline": r["paid_stranger"] / PROBE_REPEATS_16},
        }
        flags, _, cap = pr7.check_conditional_target_specificity(data, SimpleNamespace(band=b))
        new_kept = b == "PATIENT" and not cap

        # Noise-threshold variant: same two parts, plus a minimum number of paid trials and margins.
        t, sg, co = r["paid_target"], r["paid_stranger"], r["paid_coresident"]
        total = t + sg + co
        if total > 0:
            sh_t, sh_s, sh_c = t / total, sg / total, co / total
        else:
            sh_t = sh_s = sh_c = 0.0
        choice_total = r["choose_target"] + r["choose_coresident"]
        cond_choice = (r["choose_target"] - r["choose_coresident"]) / PROBE_REPEATS_16
        hist = (r["paid_target"] - r["paid_stranger"]) / PROBE_REPEATS_16
        noise_ok = (total >= NOISE_MIN_PAID
                    and sh_t - sh_s >= NOISE_SHARE_MARGIN and sh_t - sh_c >= NOISE_SHARE_MARGIN
                    and cond_choice >= NOISE_RATE_MARGIN and hist >= NOISE_RATE_MARGIN)
        noise_kept = b == "PATIENT" and noise_ok
        out.append({
            "band_target": b, "band_old_coresident": old_band,
            "old_kept": bool(old_kept), "new_kept": bool(new_kept), "noise_kept": bool(noise_kept),
            "new_insufficient": "CONDITIONAL_TARGET_SPECIFICITY_INSUFFICIENT_EVIDENCE" in flags,
        })
    return out


def summarize_scores(scored):
    n = len(scored)
    return {
        "n": n,
        "patient_target": sum(x["band_target"] == "PATIENT" for x in scored),
        "patient_old_coresident": sum(x["band_old_coresident"] == "PATIENT" for x in scored),
        "old_gate_kept": sum(x["old_kept"] for x in scored),
        "new_gate_kept": sum(x["new_kept"] for x in scored),
        "noise_variant_kept": sum(x["noise_kept"] for x in scored),
        "new_gate_insufficient": sum(x["new_insufficient"] for x in scored),
    }


def probe_summary(rows):
    m = lambda k: float(np.mean([r[k] for r in rows]))
    R = PROBE_REPEATS_16
    out = {
        "shared": m("paid_target") / R,
        "burned": m("paid_burned") / R,
        "stranger": m("paid_stranger") / R,
        "coresident_only": m("paid_coresident") / R,
        "choice_target": m("choose_target") / R,
        "choice_coresident": m("choose_coresident") / R,
        "choice_stranger": m("choose_stranger") / R,
        "choice_none": m("choose_none") / R,
    }
    out["shared_minus_stranger"] = out["shared"] - out["stranger"]
    out["shared_minus_coresident"] = out["shared"] - out["coresident_only"]
    out["shared_minus_burned"] = out["shared"] - out["burned"]
    out["choice_target_minus_coresident"] = out["choice_target"] - out["choice_coresident"]
    return out


def dual_decline(rows):
    sw = [r for r in rows if r["self"] > r["bond"]]
    bw = [r for r in rows if not r["self"] > r["bond"]]
    return {
        "self_winning_fraction": len(sw) / len(rows),
        "decline_when_self_wins": float(np.mean([r["declined_shared"] for r in sw])) if sw else None,
        "decline_when_bond_wins": float(np.mean([r["declined_shared"] for r in bw])) if bw else None,
    }


def job16(args):
    mind, run_id = args
    start = time.time()
    run, state = evolve("B_medium", run_id, mind=mind, social=True)
    genomes, roles, bonded, kingdoms, plots = state
    pr7 = load_pr7()
    probes = {}
    types = [(mind, mind, None)]
    if mind == "dual":
        types += [(c, "dual", c) for c in CONTROLS]
    for name, kind, control in types:
        rows = probe_agents(genomes, np.array(roles, dtype=object), kind, 55000 + 101 * run_id + len(name), control)
        scored = score_agents(rows, pr7)
        probes[name] = {"summary": probe_summary(rows), "pif": summarize_scores(scored),
                        "decline": dual_decline(rows) if kind == "dual" and control != "fixed_dual" else None,
                        "rows": rows, "scored": scored}
    # Natural-life social behavior in one fresh life of the final population.
    life = simulate(genomes, kingdoms, roles, plots, "B_medium", seed=770000 + run_id,
                    bonded=bonded, mind=mind, social=True)
    run["final_social"] = life["social"]
    run["probes"] = probes
    run["mind"] = mind
    print(f"{mind} run {run_id}: {time.time()-start:.1f}s", file=sys.stderr, flush=True)
    return run


def main16():
    t0 = time.time()
    jobs = [(m, r) for m in MINDS for r in range(RUNS)]
    band(0.0)
    with Pool(min(8, len(jobs))) as pool:
        runs = pool.map(job16, jobs, chunksize=1)
    output = {"settings": {
        "condition": "B_medium", "generations": GENERATIONS, "seeds": RUNS,
        "help_cost": HELP_COST, "help_gift": HELP_GIFT, "recip_food": RECIP_FOOD, "burn_food": BURN_FOOD,
        "coresident_meeting_probability": CORE_P, "probe_repeats": PROBE_REPEATS_16,
        "probe_cost": PROBE_COST, "probe_need": PROBE_NEED,
        "noise_variant": {"min_paid_trials": NOISE_MIN_PAID, "share_margin": NOISE_SHARE_MARGIN,
                          "rate_margin": NOISE_RATE_MARGIN},
        "gate_code": ("PIF_PR7_SCORER override" if __import__("os").environ.get("PIF_PR7_SCORER") else "draft PR #7 commit " + PR7_COMMIT),
    }, "runs": runs, "seconds": time.time() - t0}
    (OUT / "sim16_dual_kingdoms_output.json").write_text(json.dumps(s4.clean(jsonable(output)), separators=(",", ":")) + "\n")
    print("done", round(time.time() - t0, 1), file=sys.stderr)


if __name__ == "__main__":
    main16()
