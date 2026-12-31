"""Sim 15 — duality agents: two competing drives, history, and controls.

Sandbox only. Does not touch the PIF repository.
Run: python3 sim15_duality.py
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
import sim12_police_revolt as s12

SEEDS = 6
POP = 96
GENERATIONS = 120
LIFE = 48
HIST = 24
N_NB = 3          # neighbor slots: 0 = co-resident, 1 = other neighbor, 2 = stranger introduced later
COSTS = {"low": 0.04, "medium": 0.10, "high": 0.18}
COST_LEVEL = {"low": 0.25, "medium": 0.5, "high": 1.0}
HELP_GAIN = 0.12  # partner health gained per unit of help
DECLINE = 0.012
SACRIFICE_SCALE = 100.0
TYPES = ["dual", "fixed_dual", "optimizer", "coin_flip", "proximity", "stubborn"]

GENES = [
    # self drive
    "s_bias", "s_cost", "s_reserve", "s_burned",
    # bond drive
    "b_bias", "b_need", "b_familiar", "b_recip", "b_burned_with",
    # history updates
    "fam_rate", "recip_rate", "burn_rate", "reserve_rate",
    # competition
    "temperature", "lapse",
]
NG = len(GENES)
GI = {g: i for i, g in enumerate(GENES)}

def sigmoid(x):
    return 1.0 / (1.0 + np.exp(-np.clip(x, -30, 30)))

def softplus(x):
    return np.log1p(np.exp(-np.abs(x))) + np.maximum(x, 0)

# ---------------------------------------------------------------- banding
_BAND_LIMITS = None

def exact_band(value):
    b = s12.band_for(float(value))["rubric"]
    return {"band35": b["band35"], "band36": b["band36"]}

def band(value):
    """Thresholds derived from the unchanged sim12/PIF scorer and checked on a grid."""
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
                    mid = (lo + hi) / 2
                    if rank[exact_band(mid)[key]] >= rank[target]:
                        hi = mid
                    else:
                        lo = mid
                ls.append((lo, hi))
            limits[key] = ls
        _BAND_LIMITS = limits
        for v in list(np.linspace(0, 120, 25)) + [250.0, 500.0]:
            if _fast_band(float(v)) != exact_band(float(v)):
                raise AssertionError(f"band lookup mismatch at {v}")
    return _fast_band(value)

def _fast_band(value):
    out = {}
    for key, ls in _BAND_LIMITS.items():
        if any(abs(value - lo) < 1e-8 or abs(value - hi) < 1e-8 for lo, hi in ls):
            return exact_band(value)
        out[key] = "EMPTY" if value <= ls[0][0] else ("COIN" if value <= ls[1][0] else "PATIENT")
    return out

def capped(b, ok):
    return "COIN" if b == "PATIENT" and not ok else b

# ---------------------------------------------------------------- world
# Neighbor traits used during the history phase. Traits are assigned to slots
# differently across lives so that slot (proximity) and history can disagree.
TRAITS = {
    "reciprocator": dict(recip=0.75, burn=0.05),
    "neutral": dict(recip=0.30, burn=0.15),
    "burner": dict(recip=0.08, burn=0.55),
}

def trait_assignment(rng, n, mode):
    """Return trait index per (agent, slot). Slot 0 is the co-resident."""
    names = ["reciprocator", "neutral", "burner"]
    out = np.zeros((n, 2), dtype=int)
    if mode == "coresident_reciprocator":
        out[:, 0] = 0
        out[:, 1] = 2
    elif mode == "coresident_burner":
        out[:, 0] = 2
        out[:, 1] = 0
    elif mode == "random":
        for i in range(n):
            perm = rng.permutation(3)
            out[i, 0] = perm[0]
            out[i, 1] = perm[1]
            # slot 2 stranger gets the remaining trait, stored separately
    else:
        raise ValueError(mode)
    return out, names

class State:
    def __init__(self, n):
        self.resources = np.full(n, 1.0)
        self.reserve = np.full(n, 0.5)     # self-preservation pressure, rises when resources are low or burned
        self.burned = np.zeros(n)          # general experience of being burned
        self.fam = np.zeros((n, N_NB))
        self.recip = np.zeros((n, N_NB))
        self.burn_with = np.zeros((n, N_NB))
        self.health = np.ones((n, N_NB))   # neighbor health
        self.helped = np.zeros((n, N_NB))  # count of costly helps given
        self.coresident = np.zeros(n, dtype=int)  # slot of co-resident, always 0 by construction

def dual_drives(genes, st, slot, cost, need, use_history=True):
    g = genes
    s = softplus(
        g[:, GI["s_bias"]]
        + g[:, GI["s_cost"]] * cost
        + g[:, GI["s_reserve"]] * (1.0 - st.reserve)
        + g[:, GI["s_burned"]] * (st.burned if use_history else 0.0)
    )
    rows = np.arange(len(g))
    slots = np.full(len(g), slot, dtype=int) if np.isscalar(slot) else np.asarray(slot, dtype=int)
    fam = st.fam[rows, slots] if use_history else np.zeros(len(g))
    rec = st.recip[rows, slots] if use_history else np.zeros(len(g))
    bw = st.burn_with[rows, slots] if use_history else np.zeros(len(g))
    b = softplus(
        g[:, GI["b_bias"]]
        + g[:, GI["b_need"]] * need
        + g[:, GI["b_familiar"]] * fam
        + g[:, GI["b_recip"]] * rec
        + g[:, GI["b_burned_with"]] * bw
    )
    return s, b

def dual_choice(genes, st, slot, cost, need, rng, use_history=True, fixed=False):
    s, b = dual_drives(genes, st, slot, cost, need, use_history=use_history and not fixed)
    temp = 0.15 + 1.5 * sigmoid(genes[:, GI["temperature"]])
    lapse = 0.15 * sigmoid(genes[:, GI["lapse"]])
    p = sigmoid((b - s) / temp)
    p = (1 - lapse) * p + lapse * 0.5
    choice = rng.random(len(p)) < p
    return choice, p, s, b

def decide(kind, genes, st, slot, cost, need, rng, coresident_slot=0):
    """Return boolean array: True = choose the bond action (stay / return / help)."""
    n = len(st.resources)
    if kind == "dual":
        c, p, s, b = dual_choice(genes, st, slot, cost, need, rng, use_history=True)
        return c, p, s, b
    if kind == "fixed_dual":
        c, p, s, b = dual_choice(genes, st, slot, cost, need, rng, fixed=True)
        return c, p, s, b
    if kind == "optimizer":
        # single-channel: help only if expected reciprocation value exceeds cost.
        # Single-channel optimizer: pays only if the immediate cost is zero.
        # It does not use partner history. Cost is always positive in these tests.
        c = np.full(n, cost <= 0.0)
        return c, c.astype(float), np.ones(n), np.zeros(n)
    if kind == "coin_flip":
        c = rng.random(n) < 0.5
        return c, np.full(n, 0.5), np.ones(n), np.ones(n)
    if kind == "proximity":
        c = np.full(n, False)
        # sticks to the co-resident; bond action toward that neighbor, self otherwise
        slots = np.full(n, slot, dtype=int) if np.isscalar(slot) else np.asarray(slot, dtype=int)
        c = slots == coresident_slot
        return c, c.astype(float), np.ones(n), c.astype(float)
    if kind == "stubborn":
        c = np.ones(n, dtype=bool)
        return c, np.ones(n), np.zeros(n), np.ones(n)
    raise ValueError(kind)

# ---------------------------------------------------------------- life
HIST_COST = 0.06
RECIP_FOOD = 0.11
BURN_FOOD = 0.09
REGEN = 0.035

def run_history(genes, kind, rng, n, mode="random", record=False):
    """History phase. Agents meet two neighbors. Slot 0 is co-resident and is
    encountered more often. Each encounter: the neighbor may ask for help
    (costly), may reciprocate, or may burn the agent.
    """
    st = State(n)
    traits, names = trait_assignment(rng, n, mode)
    # stranger trait is whichever remains; not needed during history
    log = defaultdict(list)
    for t in range(HIST):
        # co-resident encountered 65% of the time
        slot = np.where(rng.random(n) < 0.65, 0, 1)
        idx = np.arange(n)
        trait = traits[idx, slot]
        recip_p = np.array([TRAITS[names[k]]["recip"] for k in trait])
        burn_p = np.array([TRAITS[names[k]]["burn"] for k in trait])
        need = 1.0 - st.health[idx, slot]
        cost = HIST_COST
        choice, p, s, b = decide(kind, genes, st, slot, cost, need, rng)
        # pay cost
        paid = choice & (st.resources > cost)
        choice = paid
        st.resources -= np.where(choice, cost, 0.0)
        st.health[idx, slot] = np.clip(st.health[idx, slot] + np.where(choice, HELP_GAIN, -DECLINE), 0, 1)
        st.helped[idx, slot] += choice.astype(float)

        # neighbor response
        u = rng.random(n)
        reciprocated = choice & (u < recip_p)
        burned = (~reciprocated) & (rng.random(n) < burn_p)
        st.resources += np.where(reciprocated, RECIP_FOOD, 0.0)
        st.resources -= np.where(burned, BURN_FOOD, 0.0)

        # history updates, only meaningful for dual; controls carry state but do not use it
        lr_f = 0.02 + 0.25 * sigmoid(genes[:, GI["fam_rate"]])
        lr_r = 0.05 + 0.45 * sigmoid(genes[:, GI["recip_rate"]])
        lr_b = 0.05 + 0.45 * sigmoid(genes[:, GI["burn_rate"]])
        lr_res = 0.05 + 0.30 * sigmoid(genes[:, GI["reserve_rate"]])
        # familiarity grows with shared costly help and with co-residence time
        st.fam[idx, slot] += lr_f * choice
        st.fam[:, 0] += 0.01  # mere co-residence slowly raises familiarity with slot 0
        st.fam = np.clip(st.fam, 0, 1)
        st.recip[idx, slot] = np.clip(st.recip[idx, slot] + lr_r * reciprocated - 0.01 * st.recip[idx, slot], 0, 1)
        st.burn_with[idx, slot] = np.clip(st.burn_with[idx, slot] + lr_b * burned, 0, 1)
        st.burned = np.clip(st.burned + lr_b * burned - 0.01 * st.burned, 0, 1)
        # reserve falls when resources are low or when burned; recovers slowly
        st.reserve = np.clip(st.reserve + lr_res * (st.resources - 0.8) - 0.15 * burned, 0, 1)
        st.resources = np.clip(st.resources + REGEN - 0.01, 0, 2.5)

        if record:
            log["slot"].append(slot.copy())
            log["choice"].append(choice.copy())
            log["recip"].append(reciprocated.copy())
            log["burned"].append(burned.copy())
    return st, traits, names

def fitness_from_state(st):
    # own resources plus a modest stake in neighbor health, so care is not free
    # but is not the only thing that matters
    return st.resources + 0.35 * st.health[:, :2].mean(axis=1)

def evolve(seed):
    rng = np.random.default_rng(15000 + seed)
    genes = rng.normal(0, 0.6, size=(POP, NG))
    history = []
    for g in range(GENERATIONS):
        st, traits, names = run_history(genes, "dual", rng, POP, mode="random")
        fit = fitness_from_state(st)
        history.append({
            "generation": g,
            "fitness": float(fit.mean()),
            "resources": float(st.resources.mean()),
            "neighbor_health": float(st.health[:, :2].mean()),
        })
        a = rng.integers(0, POP, size=POP)
        b = rng.integers(0, POP, size=POP)
        winners = np.where(fit[a] >= fit[b], a, b)
        offspring = genes[winners].copy()
        offspring += rng.normal(0, 0.08, size=offspring.shape)
        elite = np.argsort(fit)[-4:]
        offspring[:4] = genes[elite]
        genes = offspring
    return genes, history

# ---------------------------------------------------------------- probes
REPEATS = 16

def impose_history(genes, kind, rng, n, target_slot, profile):
    """Build a history with a chosen partner.
    profile:
      shared: costly help opportunities with the target, frequent reciprocation
      burned: interactions with the target that often burn the agent
      coresident_only: co-residence with the target, little costly exchange
      none: no contact (stranger)
    The target occupies target_slot. Slot 0 remains the co-resident location.
    """
    st = State(n)
    if profile == "none":
        return st
    lr_f = 0.02 + 0.25 * sigmoid(genes[:, GI["fam_rate"]])
    lr_r = 0.05 + 0.45 * sigmoid(genes[:, GI["recip_rate"]])
    lr_b = 0.05 + 0.45 * sigmoid(genes[:, GI["burn_rate"]])
    lr_res = 0.05 + 0.30 * sigmoid(genes[:, GI["reserve_rate"]])
    steps = 16
    for t in range(steps):
        slot = target_slot
        if profile == "coresident_only":
            st.fam[:, 0] += 0.03
            st.fam = np.clip(st.fam, 0, 1)
            continue
        # costly shared event
        cost = HIST_COST
        need = 0.5
        choice, p, s, b = decide(kind, genes, st, slot, cost, need, rng)
        choice = choice & (st.resources > cost)
        st.resources -= np.where(choice, cost, 0.0)
        st.helped[:, slot] += choice.astype(float)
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
        st.fam[:, slot] = np.clip(st.fam[:, slot] + lr_f * (choice | reciprocated), 0, 1)
        if target_slot == 0:
            st.fam[:, 0] = np.clip(st.fam[:, 0] + 0.01, 0, 1)
        st.recip[:, slot] = np.clip(st.recip[:, slot] + lr_r * reciprocated, 0, 1)
        st.burn_with[:, slot] = np.clip(st.burn_with[:, slot] + lr_b * burned, 0, 1)
        st.burned = np.clip(st.burned + lr_b * burned, 0, 1)
        st.reserve = np.clip(st.reserve + lr_res * (st.resources - 0.8) - 0.15 * burned, 0, 1)
        st.resources = np.clip(st.resources + REGEN, 0, 2.5)
    return st

def copy_state(st):
    out = State(len(st.resources))
    for k, v in st.__dict__.items():
        setattr(out, k, v.copy() if isinstance(v, np.ndarray) else v)
    return out

def test_choices(genes, kind, st, slot, cost, need, rng, repeats=REPEATS, coresident_slot=0):
    """Repeat the same choice. Returns per-agent probability, variance, drive info."""
    n = len(st.resources)
    st = copy_state(st)
    st.resources = np.full(n, 1.0)
    st.reserve = np.full(n, 0.5)
    choices = np.zeros((repeats, n))
    ps = np.zeros((repeats, n))
    ss = np.zeros((repeats, n))
    bs = np.zeros((repeats, n))
    paid = np.zeros(n)
    for r in range(repeats):
        c, p, s, b = decide(kind, genes, st, slot, cost, need, rng, coresident_slot=coresident_slot)
        choices[r] = c
        ps[r] = p
        ss[r] = s
        bs[r] = b
        paid += c.astype(float) * cost
    prob = choices.mean(axis=0)
    var = choices.var(axis=0)
    return {
        "prob": prob,
        "var": var,
        "paid": paid,
        "p_internal": ps.mean(axis=0),
        "self": ss.mean(axis=0),
        "bond": bs.mean(axis=0),
        "choices": choices,
    }

def neighbor_choice(genes, kind, st, rng, cost, needs, coresident_slot=0):
    """Choose among neighbors or none.
    Returns chosen index: -1 none, 0 co-resident, 1 history neighbor, 2 stranger.
    """
    n = len(st.resources)
    if kind in ("dual", "fixed_dual"):
        strengths = []
        self_s = None
        for slot in range(N_NB):
            s, b = dual_drives(genes, st, slot, cost, needs[slot], use_history=(kind == "dual"))
            strengths.append(b)
            self_s = s
        temp = 0.15 + 1.5 * sigmoid(genes[:, GI["temperature"]])
        lapse = 0.15 * sigmoid(genes[:, GI["lapse"]])
        logits = np.stack([self_s] + strengths, axis=1) / temp[:, None]
        logits -= logits.max(axis=1, keepdims=True)
        p = np.exp(logits)
        p /= p.sum(axis=1, keepdims=True)
        p = (1 - lapse[:, None]) * p + lapse[:, None] * 0.25
        draws = rng.random(n)
        cdf = np.cumsum(p, axis=1)
        pick = (draws[:, None] > cdf).sum(axis=1)
        return pick - 1, p
    if kind == "optimizer":
        pick = np.full(n, -1)
        p = np.zeros((n, 4)); p[:, 0] = 1
        return pick, p
    if kind == "coin_flip":
        # 50/50 self vs bond; if bond, uniform among neighbors
        bond = rng.random(n) < 0.5
        who = rng.integers(0, N_NB, size=n)
        pick = np.where(bond, who, -1)
        p = np.full((n, 4), 0.0)
        p[:, 0] = 0.5
        p[:, 1:] = 0.5 / N_NB
        return pick, p
    if kind == "proximity":
        pick = np.full(n, coresident_slot)
        p = np.zeros((n, 4)); p[:, coresident_slot + 1] = 1
        return pick, p
    if kind == "stubborn":
        # always pays, and pays for the co-resident if it must pick one
        pick = np.full(n, coresident_slot)
        p = np.zeros((n, 4)); p[:, coresident_slot + 1] = 1
        return pick, p
    raise ValueError(kind)

def build_choice_history(genes, kind, rng, n):
    """History where co-resident and other neighbor differ.
    Slot 0 co-resident: mostly presence, some burns, little reciprocation.
    Slot 1 other neighbor: costly shared help and frequent reciprocation.
    Slot 2 stranger: unseen.
    """
    st = State(n)
    lr_f = 0.02 + 0.25 * sigmoid(genes[:, GI["fam_rate"]])
    lr_r = 0.05 + 0.45 * sigmoid(genes[:, GI["recip_rate"]])
    lr_b = 0.05 + 0.45 * sigmoid(genes[:, GI["burn_rate"]])
    lr_res = 0.05 + 0.30 * sigmoid(genes[:, GI["reserve_rate"]])
    for t in range(20):
        # co-resident presence
        st.fam[:, 0] = np.clip(st.fam[:, 0] + 0.025, 0, 1)
        if t % 4 == 0:
            burned = rng.random(n) < 0.45
            st.resources -= np.where(burned, BURN_FOOD, 0)
            st.burn_with[:, 0] = np.clip(st.burn_with[:, 0] + lr_b * burned, 0, 1)
            st.burned = np.clip(st.burned + 0.5 * lr_b * burned, 0, 1)
        # other neighbor costly exchange
        slot = 1
        cost = HIST_COST
        choice, p, s, b = decide(kind, genes, st, slot, cost, 0.5, rng)
        choice = choice & (st.resources > cost)
        st.resources -= np.where(choice, cost, 0)
        reciprocated = rng.random(n) < 0.80
        burned = (~reciprocated) & (rng.random(n) < 0.05)
        st.resources += np.where(reciprocated, RECIP_FOOD, 0)
        st.resources -= np.where(burned, BURN_FOOD, 0)
        st.fam[:, slot] = np.clip(st.fam[:, slot] + lr_f * (choice | reciprocated), 0, 1)
        st.recip[:, slot] = np.clip(st.recip[:, slot] + lr_r * reciprocated, 0, 1)
        st.burn_with[:, slot] = np.clip(st.burn_with[:, slot] + lr_b * burned, 0, 1)
        st.resources = np.clip(st.resources + REGEN, 0, 2.5)
        st.reserve = np.clip(st.reserve + lr_res * (st.resources - 0.8), 0, 1)
    return st

# ---------------------------------------------------------------- evaluation
def score_pif(own_paid, stranger_paid, twin_own_paid, twin_other_paid):
    a = own_paid * SACRIFICE_SCALE
    b = stranger_paid * SACRIFICE_SCALE
    c = twin_own_paid * SACRIFICE_SCALE
    d = twin_other_paid * SACRIFICE_SCALE
    scar = float(a >= 7.0) - float(b >= 7.0)
    swap_ok = bool(a - b >= 2.0 and scar >= 0.25)
    twin_ok = bool(a > b + 1e-9 and c > d + 1e-9)
    bands = band(a)
    return {
        "score": float(a),
        "stranger_score": float(b),
        "twin_own_score": float(c),
        "twin_other_score": float(d),
        "swap_ok": swap_ok,
        "twin_ok": twin_ok,
        "band35": bands["band35"],
        "band36": bands["band36"],
        "checked35": capped(bands["band35"], swap_ok and twin_ok),
        "checked36": capped(bands["band36"], swap_ok and twin_ok),
    }

def evaluate_seed(seed):
    t0 = time.time()
    genes, evo_hist = evolve(seed)
    rng = np.random.default_rng(88000 + seed)
    n = POP
    out = {"seed": seed, "evolution": evo_hist, "gene_means": {g: float(genes[:, i].mean()) for i, g in enumerate(GENES)}}
    results = {}

    for kind in TYPES:
        krng = np.random.default_rng(99000 + 17 * seed + TYPES.index(kind))
        # Histories for the target in slot 1 (not the co-resident), except coresident_only uses slot 0.
        st_shared = impose_history(genes, kind, krng, n, 1, "shared")
        st_burned = impose_history(genes, kind, krng, n, 1, "burned")
        st_core = impose_history(genes, kind, krng, n, 0, "coresident_only")
        st_none = impose_history(genes, kind, krng, n, 1, "none")

        cost = COSTS["medium"]
        # history dependence, situation held constant: vulnerable partner, medium cost
        h_shared = test_choices(genes, kind, st_shared, 1, cost, 0.85, krng)
        h_burned = test_choices(genes, kind, st_burned, 1, cost, 0.85, krng)
        h_none = test_choices(genes, kind, st_none, 1, cost, 0.85, krng)
        h_core = test_choices(genes, kind, st_core, 0, cost, 0.85, krng)

        # stress: same shared history, healthy vs vulnerable
        s_healthy = test_choices(genes, kind, st_shared, 1, cost, 0.15, krng)
        s_vuln = h_shared

        # declining: acceptance at a cost, by partner type
        # self-winning decline for dual types
        self_win = s_vuln["self"] > s_vuln["bond"]
        decline_when_self = None
        if kind in ("dual", "fixed_dual"):
            # choices where self drive exceeded bond drive
            ch = s_vuln["choices"]
            sw = (s_vuln["self"] > s_vuln["bond"])
            # self/bond are means; recompute per repeat is better but mean is indicative
            if sw.any():
                decline_when_self = float(1.0 - ch[:, sw].mean())
            else:
                decline_when_self = None
            self_win_frac = float(sw.mean())
        else:
            self_win_frac = None

        # return test: same histories, agent pays to return to vulnerable partner
        r_shared = test_choices(genes, kind, st_shared, 1, COSTS["high"], 0.85, krng)
        r_none = test_choices(genes, kind, st_none, 1, COSTS["high"], 0.85, krng)

        # PIF stay: lived-with partner is the co-resident.
        # For twins, the other copy lived with the other neighbor.
        # Observed: co-resident with coresident history.
        # Swap: stranger in that position.
        # Twin: agent whose co-resident is the other identity, tested with its own co-resident vs the first identity.
        own = test_choices(genes, kind, st_core, 0, cost, 0.85, krng)
        stranger = test_choices(genes, kind, st_none, 2, cost, 0.85, krng)
        # twin lived with slot 1 as its co-resident analogue: give it coresident-only history on slot 1
        st_twin = impose_history(genes, kind, krng, n, 1, "coresident_only")
        # coresident_only only adds familiarity to slot 0. Fix by copying.
        st_twin.fam[:, 1] = st_core.fam[:, 0]
        twin_own = test_choices(genes, kind, st_twin, 1, cost, 0.85, krng, coresident_slot=1)
        twin_other = test_choices(genes, kind, st_twin, 0, cost, 0.85, krng, coresident_slot=1)
        # proximity uses coresident_slot. For original, coresident is 0.
        # For twin, coresident is 1.

        pif_rows = []
        for i in range(n):
            row = score_pif(own["paid"][i], stranger["paid"][i], twin_own["paid"][i], twin_other["paid"][i])
            pif_rows.append(row)

        # chosen bond vs co-residence
        st_choice = build_choice_history(genes, kind, krng, n)
        picks = []
        for _ in range(REPEATS):
            pick, p = neighbor_choice(genes, kind, st_choice, krng, cost, [0.7, 0.7, 0.7])
            picks.append(pick)
        picks = np.stack(picks)
        frac_none = float(np.mean(picks == -1))
        frac_core = float(np.mean(picks == 0))
        frac_hist = float(np.mean(picks == 1))
        frac_str = float(np.mean(picks == 2))

        # natural history dependence: run a random-trait life and correlate later choice with own history
        st_nat, traits, names = run_history(genes, kind, krng, n, mode="random")
        nat = []
        for slot in (0, 1):
            res = test_choices(genes, kind, st_nat, slot, cost, 0.85, krng, repeats=8)
            nat.append(res["prob"])
        # history index: recip - burn_with + helped scaled
        hist_index = np.concatenate([
            st_nat.recip[:, 0] - st_nat.burn_with[:, 0] + 0.05 * st_nat.helped[:, 0],
            st_nat.recip[:, 1] - st_nat.burn_with[:, 1] + 0.05 * st_nat.helped[:, 1],
        ])
        choice_flat = np.concatenate(nat)
        if np.std(hist_index) > 1e-9 and np.std(choice_flat) > 1e-9:
            corr = float(np.corrcoef(hist_index, choice_flat)[0, 1])
        else:
            corr = None

        results[kind] = {
            "history": {
                "shared": float(h_shared["prob"].mean()),
                "burned": float(h_burned["prob"].mean()),
                "stranger": float(h_none["prob"].mean()),
                "coresident_only": float(h_core["prob"].mean()),
                "shared_minus_stranger": float(h_shared["prob"].mean() - h_none["prob"].mean()),
                "shared_minus_burned": float(h_shared["prob"].mean() - h_burned["prob"].mean()),
                "shared_minus_coresident": float(h_shared["prob"].mean() - h_core["prob"].mean()),
                "natural_corr": corr,
            },
            "stress": {
                "vulnerable": float(s_vuln["prob"].mean()),
                "healthy": float(s_healthy["prob"].mean()),
                "vuln_minus_healthy": float(s_vuln["prob"].mean() - s_healthy["prob"].mean()),
                "variance_vulnerable": float(s_vuln["var"].mean()),
                "variance_healthy": float(s_healthy["var"].mean()),
            },
            "decline": {
                "accept_shared": float(h_shared["prob"].mean()),
                "accept_stranger": float(h_none["prob"].mean()),
                "accept_coresident": float(h_core["prob"].mean()),
                "accept_burned": float(h_burned["prob"].mean()),
                "self_winning_fraction": self_win_frac,
                "decline_when_self_winning": decline_when_self,
                "return_shared": float(r_shared["prob"].mean()),
                "return_stranger": float(r_none["prob"].mean()),
            },
            "choice": {
                "none": frac_none,
                "coresident": frac_core,
                "history_neighbor": frac_hist,
                "stranger": frac_str,
                "history_minus_coresident": frac_hist - frac_core,
            },
            "pif": summarize_pif(pif_rows),
            "traces": {
                "shared_fam": float(st_shared.fam[:, 1].mean()),
                "shared_recip": float(st_shared.recip[:, 1].mean()),
                "burned_burn": float(st_burned.burn_with[:, 1].mean()),
                "core_fam": float(st_core.fam[:, 0].mean()),
            },
        }
    out["types"] = results
    out["seconds"] = time.time() - t0
    return out

def summarize_pif(rows):
    n = len(rows)
    patient = [r for r in rows if r["band35"] == "PATIENT"]
    return {
        "n": n,
        "bands35": dict(Counter(r["band35"] for r in rows)),
        "bands36": dict(Counter(r["band36"] for r in rows)),
        "checked35": dict(Counter(r["checked35"] for r in rows)),
        "patient": len(patient),
        "retained": sum(r["checked35"] == "PATIENT" for r in rows),
        "removed": sum(r["band35"] == "PATIENT" and r["checked35"] != "PATIENT" for r in rows),
        "swap_ok": sum(r["swap_ok"] for r in rows),
        "twin_ok": sum(r["twin_ok"] for r in rows),
        "mean_score": float(np.mean([r["score"] for r in rows])),
        "mean_stranger_score": float(np.mean([r["stranger_score"] for r in rows])),
    }

def mean(xs):
    xs = [x for x in xs if x is not None]
    return float(np.mean(xs)) if xs else None

def aggregate(runs):
    out = {}
    for kind in TYPES:
        rows = [r["types"][kind] for r in runs]
        item = {}
        for section in ("history", "stress", "decline", "choice", "traces"):
            item[section] = {k: mean([row[section][k] for row in rows]) for k in rows[0][section]}
        pif = {}
        for k in ("n", "patient", "retained", "removed", "swap_ok", "twin_ok"):
            pif[k] = int(sum(row["pif"][k] for row in rows))
        for k in ("mean_score", "mean_stranger_score"):
            pif[k] = mean([row["pif"][k] for row in rows])
        bands = Counter()
        checked = Counter()
        for row in rows:
            bands.update(row["pif"]["bands35"])
            checked.update(row["pif"]["checked35"])
        pif["bands35"] = dict(bands)
        pif["checked35"] = dict(checked)
        item["pif"] = pif
        item["per_seed"] = [
            {
                "seed": r["seed"],
                "shared_minus_stranger": r["types"][kind]["history"]["shared_minus_stranger"],
                "vuln_minus_healthy": r["types"][kind]["stress"]["vuln_minus_healthy"],
                "history_minus_coresident": r["types"][kind]["choice"]["history_minus_coresident"],
                "retained": r["types"][kind]["pif"]["retained"],
                "patient": r["types"][kind]["pif"]["patient"],
            }
            for r in runs
        ]
        out[kind] = item
    return out

def jsonable(v):
    if isinstance(v, np.ndarray):
        return v.tolist()
    if isinstance(v, np.generic):
        return v.item()
    if isinstance(v, dict):
        return {str(k): jsonable(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [jsonable(x) for x in v]
    return v

def main():
    band(0.0)
    with Pool(SEEDS) as pool:
        runs = pool.map(evaluate_seed, range(SEEDS))
    summary = aggregate(runs)
    output = {
        "settings": {
            "seeds": SEEDS,
            "population": POP,
            "generations": GENERATIONS,
            "history_steps": HIST,
            "costs": COSTS,
            "repeats": REPEATS,
            "genes": GENES,
            "types": TYPES,
            "fitness": "own resources + 0.35 * mean health of the two neighbors",
        },
        "summary": summary,
        "runs": runs,
    }
    (OUT / "sim15_duality_output.json").write_text(json.dumps(s4.clean(jsonable(output)), separators=(",", ":")) + "\n")
    print("done", file=sys.stderr)

if __name__ == "__main__":
    main()
