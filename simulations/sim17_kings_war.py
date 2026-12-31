"""Sim 17 — kings, lords, and war: a hierarchy of rulers in the two-kingdom world,
with sim15-style dual minds (as wired into sim16) versus single-drive learners.

Reads sim15_duality.py for the dual-drive genes and drive equations.
Run: python3 sim17_kings_war.py            (full run)
     python3 sim17_kings_war.py --smoke    (short run, writes to simulations/output/)
The original charts are saved alongside this script; this script does not regenerate them.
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
import sim15_duality as s15

# ----------------------------------------------------------------- settings
STEPS = 36
GENERATIONS = 150
SEEDS = 6
LORDS = 3
FORCES_PER_LORD = 2
FARMERS_PER_LORD = 10
N_FORCE = LORDS * FORCES_PER_LORD
N_FARMER = LORDS * FARMERS_PER_LORD
FLAT_FARMERS = 34
FLAT_FORCES = 6

DUAL_GENES = list(s15.GENES)
ND = len(DUAL_GENES)
DG = {g: i for i, g in enumerate(DUAL_GENES)}

# policy genes (situational weights), shared by both minds
PG = ["w_bias", "w_scarcity", "w_strength", "w_treasury", "w_risk", "w_war_weariness",
      "l_bias", "l_risk", "l_pay", "l_kingweak", "l_coup", "l_defect_enemy",
      "f_bias", "f_risk", "f_loot",
      "m_bias", "m_grievance", "m_away",
      "k_skim", "k_prey", "k_check", "k_punish",
      "s_tribute", "s_conscript", "s_wage", "s_flat_raid", "s_flat_prey"]
NP = len(PG)
PI = {g: i for i, g in enumerate(PG)}
GSIZE = NP + ND

# economy
HARVEST = 0.10
LAND0 = 1.0
TRIBUTE = 0.30          # share of harvest owed up the chain (hierarchy)
LEVY = 0.004            # sim14 mandatory levy, used by the flat control
FORCE_UPKEEP = 0.05
LORD_UPKEEP = 0.06
KING_UPKEEP = 0.08
LORD_SHARE = 0.35       # lord's customary share of tribute before skimming
FORCE_WAGE_SHARE = 0.30 # share of lord income paid to its forces
SKIM_MAX = 0.6
PREY_MAX = 0.35
PREY_TAKE = 0.05
CHECK_COST = 0.04
CHECK_DETECT = 0.8
FINE = 0.6
REPLACE_P = 0.5
# war
DECLARE_COST = 0.15
MUSTER_COST = 0.04
CONSCRIPT_MAX = 0.30
CONSCRIPT_POWER = 0.45
BATTLE_COST = 0.03
MAX_WAR = 8
PEACE_AFTER = 3
PLUNDER_SHARE = 0.35
LAND_PER_WIN = 0.12
ANNEX_LAND = 0.45
TRIBUTE_WIN = 0.10
FORCE_POWER = 1.0
DESERT_LOOT = 0.06
LOOT_TAKE = 0.05
COUP_COST = 0.10
# social layer (sim16 values)
HELP_COST = 0.06
HELP_GIFT = 0.05
RECIP_FOOD = 0.11
BURN_FOOD = 0.09
CORE_P = 0.65
TRAIT_RECIP = np.array([0.75, 0.30, 0.08])
TRAIT_BURN = np.array([0.05, 0.15, 0.55])

CONDITIONS = [
    # name, hierarchy, mind, spot checks
    ("flat_single", False, "single", False),
    ("flat_dual", False, "dual", False),
    ("kings_single", True, "single", False),
    ("kings_dual", True, "dual", False),
    ("kings_single_checks", True, "single", True),
    ("kings_dual_checks", True, "dual", True),
]
CINFO = {c[0]: c for c in CONDITIONS}


def sigmoid(x):
    return 1.0 / (1.0 + np.exp(-np.clip(x, -30, 30)))


def softplus(x):
    return np.log1p(np.exp(-np.abs(x))) + np.maximum(x, 0)


# ----------------------------------------------------------------- agents
class Agent:
    __slots__ = ("g", "role", "kingdom", "lord", "alive", "food", "injury", "wealth_peak",
                 "fam", "recip", "burn_with", "burned", "reserve", "nb", "trait",
                 "sfam", "superior", "home_lord", "conscripted", "deserted", "dead_cause",
                 "helped_sup", "served", "grievance", "fit", "recent_prey", "origin")

    def __init__(self, g, role, kingdom, lord):
        self.g = g
        self.role = role
        self.kingdom = kingdom
        self.lord = lord
        self.home_lord = lord
        self.origin = kingdom
        self.alive = True
        self.food = 0.6
        self.injury = 0.0
        self.fam = [0.0, 0.0, 0.0]
        self.recip = [0.0, 0.0, 0.0]
        self.burn_with = [0.0, 0.0, 0.0]
        self.burned = 0.0
        self.reserve = 0.5
        self.nb = [-1, -1]
        self.trait = [0, 0]
        self.sfam = [0.0, 0.0]
        self.superior = None
        self.conscripted = False
        self.deserted = False
        self.dead_cause = None
        self.grievance = 0.0
        self.recent_prey = 0.0

    @property
    def p(self):
        return self.g[:NP]

    @property
    def d(self):
        return self.g[NP:]


def rates(a):
    d = a.d
    return (0.02 + 0.25 * sigmoid(d[DG["fam_rate"]]),
            0.05 + 0.45 * sigmoid(d[DG["recip_rate"]]),
            0.05 + 0.45 * sigmoid(d[DG["burn_rate"]]),
            0.05 + 0.30 * sigmoid(d[DG["reserve_rate"]]))


def drives(a, slot, cost, need, mind, use_history=True):
    """Self and bond strengths toward the partner in slot (sim15 equations)."""
    d = a.d
    hist = use_history and mind == "dual"
    s = softplus(d[DG["s_bias"]] + d[DG["s_cost"]] * cost
                 + d[DG["s_reserve"]] * (1.0 - a.reserve)
                 + d[DG["s_burned"]] * (a.burned if hist else 0.0))
    fam = a.fam[slot] if hist else 0.0
    rec = a.recip[slot] if hist else 0.0
    bw = a.burn_with[slot] if hist else 0.0
    b = softplus(d[DG["b_bias"]] + d[DG["b_need"]] * need
                 + d[DG["b_familiar"]] * fam + d[DG["b_recip"]] * rec
                 + d[DG["b_burned_with"]] * bw)
    return float(s), float(b)


def p_bond(a, slot, cost, need, mind, situation):
    """Probability of the loyal / bond action.
    Dual: competition of self and bond drives (sim15), plus the situational pull.
    Single: one weighted sum of situation, familiarity and state.
    situation is a signed number: positive favors the loyal action."""
    if mind == "dual":
        s, b = drives(a, slot, cost, need, mind)
        d = a.d
        temp = 0.15 + 1.5 * sigmoid(d[DG["temperature"]])
        lapse = 0.15 * sigmoid(d[DG["lapse"]])
        p = float(sigmoid((b - s) / temp + situation))
        return (1 - lapse) * p + lapse * 0.5, s, b
    w = a.p
    x = situation + 0.8 * a.sfam[min(slot, 1)] - 0.6 * cost + 0.3 * need + 0.4 * (a.reserve - 0.5)
    # role bias lives in situation; single learners also carry a generic bias through w_bias-like terms
    return float(sigmoid(x)), 0.0, 0.0


def update_hist(a, slot, mind, helped=False, recip=False, burn=False, present=False):
    if mind == "dual":
        lf, lr, lb, lres = rates(a)
        if helped or recip:
            a.fam[slot] = min(1.0, a.fam[slot] + lf)
        if present:
            a.fam[slot] = min(1.0, a.fam[slot] + 0.01)
        a.recip[slot] = float(np.clip(a.recip[slot] + lr * recip - 0.01 * a.recip[slot], 0, 1))
        a.burn_with[slot] = float(np.clip(a.burn_with[slot] + lb * burn, 0, 1))
        a.burned = float(np.clip(a.burned + lb * burn - 0.01 * a.burned, 0, 1))
        a.reserve = float(np.clip(a.reserve + lres * (a.food - 0.8) - 0.15 * burn, 0, 1))
    else:
        lr = 0.01 + 0.08 * sigmoid(a.p[PI["s_wage"]])
        if helped or recip:
            s = min(slot, 1)
            a.sfam[s] += lr * (1 - a.sfam[s])
        if present:
            a.sfam[0] = min(1.0, a.sfam[0] + 0.01)
        a.reserve = float(np.clip(a.reserve + 0.1 * (a.food - 0.8), 0, 1))


# ----------------------------------------------------------------- world
class Kingdom:
    def __init__(self, k):
        self.k = k
        self.land = LAND0
        self.king = None
        self.lords = []
        self.treasury = 1.0
        self.lord_purse = [0.5] * LORDS
        self.status = "free"       # free, vassal, annexed
        self.overlord = None
        self.tribute_due = 0.0
        self.ruler_changes = 0
        self.harvest_hist = []
        self.annexed_by = None


def build_agents(genomes, hierarchy, rng):
    """genomes: dict role -> list of genomes per kingdom (list of 2)."""
    agents = []
    ks = [Kingdom(0), Kingdom(1)]
    for k in (0, 1):
        if hierarchy:
            king = Agent(genomes["king"][k][0], "king", k, -1)
            ks[k].king = king
            agents.append(king)
            for li in range(LORDS):
                lord = Agent(genomes["lord"][k][li], "lord", k, li)
                lord.superior = king
                ks[k].lords.append(lord)
                agents.append(lord)
            for fi in range(N_FORCE):
                f = Agent(genomes["force"][k][fi], "force", k, fi // FORCES_PER_LORD)
                f.superior = ks[k].lords[f.lord]
                agents.append(f)
            for mi in range(N_FARMER):
                m = Agent(genomes["farmer"][k][mi], "farmer", k, mi // FARMERS_PER_LORD)
                m.superior = ks[k].lords[m.lord]
                agents.append(m)
        else:
            for fi in range(FLAT_FORCES):
                agents.append(Agent(genomes["force"][k][fi], "force", k, -1))
            for mi in range(FLAT_FARMERS):
                agents.append(Agent(genomes["farmer"][k][mi], "farmer", k, -1))
    # neighbors: slot 0 co-resident = nearest same-role peer in kingdom, slot 1 next
    for k in (0, 1):
        for role in ("farmer", "force", "lord"):
            peers = [a for a in agents if a.kingdom == k and a.role == role]
            for i, a in enumerate(peers):
                if len(peers) >= 3:
                    a.nb = [id(peers[(i - 1) % len(peers)]), id(peers[(i + 1) % len(peers)])]
                    a.trait = list(rng.permutation(3)[:2])
        if hierarchy:
            king = ks[k].king
            king.nb = [id(ks[k].lords[0]), id(ks[k].lords[1])]
            king.trait = list(rng.permutation(3)[:2])
    byid = {id(a): a for a in agents}
    for a in agents:
        a.nb = [byid.get(x) for x in a.nb]
    return agents, ks


def social_step(agents, mind, rng, stats):
    for a in agents:
        if not a.alive:
            continue
        c0, c1 = a.nb
        ok0 = c0 is not None and c0.alive and c0.kingdom == a.kingdom
        ok1 = c1 is not None and c1.alive and c1.kingdom == a.kingdom
        want0 = rng.random() < CORE_P
        if want0 and ok0:
            slot = 0
        elif ok1:
            slot = 1
        elif ok0:
            slot = 0
        else:
            continue
        partner = a.nb[slot]
        need = 0.5 if partner.food > 0.4 else 0.85
        p, s, b = p_bond_help(a, slot, need, mind)
        stats["meet"] += 1
        helped = rng.random() < p and a.food > HELP_COST
        if helped:
            a.food -= HELP_COST
            partner.food += HELP_GIFT
            stats["help"] += 1
        tr = a.trait[slot]
        recip = helped and rng.random() < TRAIT_RECIP[tr] and partner.food >= RECIP_FOOD
        if recip:
            partner.food -= RECIP_FOOD
            a.food += RECIP_FOOD
        burn = (not recip) and rng.random() < TRAIT_BURN[tr]
        if burn:
            amt = min(BURN_FOOD, max(a.food, 0.0))
            a.food -= amt
            partner.food += amt
        update_hist(a, slot, mind, helped=helped, recip=recip, burn=burn, present=(slot == 0))


def p_bond_help(a, slot, need, mind):
    if mind == "dual":
        s, b = drives(a, slot, HELP_COST, need, mind)
        d = a.d
        temp = 0.15 + 1.5 * sigmoid(d[DG["temperature"]])
        lapse = 0.15 * sigmoid(d[DG["lapse"]])
        p = float(sigmoid((b - s) / temp))
        return (1 - lapse) * p + lapse * 0.5, s, b
    x = -0.5 + 1.2 * a.sfam[slot] + 0.5 * need - 0.5 * HELP_COST + 0.3 * a.p[PI["m_bias"]]
    return float(sigmoid(x)), 0.0, 0.0


def simulate(genomes, condition, seed, record=False):
    _, hierarchy, mind, checks = CINFO[condition]
    rng = np.random.default_rng(seed)
    agents, ks = build_agents(genomes, hierarchy, rng)
    ev = []          # event log
    st = Counter()   # stats
    wars = []
    war = None
    peace_timer = 0
    war_steps = []
    social = Counter()
    lord_stats = Counter()
    decisions = []   # (role, action, loyal?) for loyalty tracking
    casualties = Counter()

    def log(step, text, **kw):
        if record:
            ev.append(dict(step=step, text=text, **kw))

    def alive_in(k, role=None):
        return [a for a in agents if a.alive and a.kingdom == k and (role is None or a.role == role)]

    for t in range(STEPS):
        # ---------------- harvest and tribute
        for K in ks:
            k = K.k
            farmers = alive_in(k, "farmer")
            y = HARVEST * K.land / LAND0
            if K.status == "annexed":
                y *= 0.8
            got = 0.0
            for m in farmers:
                h = y * (1.0 - 0.5 * m.injury)
                m.food += h
                got += h
                m.injury *= 0.8
            K.harvest_hist.append(got)
            if hierarchy and K.king is not None:
                for li, L in enumerate(K.lords):
                    if not L.alive:
                        continue
                    mine = [m for m in farmers if m.lord == li]
                    trib = 0.0
                    for m in mine:
                        pay = min(m.food, TRIBUTE * y)
                        m.food -= pay
                        trib += pay
                    # lord skims and preys
                    skim = SKIM_MAX * float(sigmoid(L.p[PI["k_skim"]]))
                    prey_p = float(sigmoid(L.p[PI["k_prey"]]))
                    prey = 0.0
                    for m in mine:
                        if rng.random() < prey_p:
                            take = min(m.food, PREY_TAKE)
                            m.food -= take
                            prey += take
                            m.recent_prey = 1.0
                            m.grievance = min(1.0, m.grievance + 0.25)
                            update_hist(m, 2, mind, burn=True)
                            lord_stats["prey_events"] += 1
                        m.grievance *= 0.9
                    lord_stats["prey_chances"] += len(mine)
                    kept = L.lord_purse[li] if False else 0.0
                    lord_income = LORD_SHARE * trib + skim * (1 - LORD_SHARE) * trib + prey
                    to_king = trib - LORD_SHARE * trib - skim * (1 - LORD_SHARE) * trib
                    lord_stats["skim_total"] += skim * (1 - LORD_SHARE) * trib
                    lord_stats["tribute_total"] += trib
                    lord_stats["skim_sum"] += skim
                    lord_stats["skim_n"] += 1
                    # spot check by the king, bypassing the lord
                    if checks and K.king.alive:
                        chk = float(sigmoid(K.king.p[PI["k_check"]]))
                        lord_stats["check_chance"] += 1
                        if rng.random() < chk and K.treasury > CHECK_COST:
                            K.treasury -= CHECK_COST
                            lord_stats["checks"] += 1
                            bad = skim > 0.25 or prey > 0.0
                            if bad and rng.random() < CHECK_DETECT:
                                lord_stats["caught"] += 1
                                fine = min(K.lord_purse[li] + lord_income, FINE * (skim + prey_p))
                                lord_income -= fine
                                K.treasury += fine
                                if rng.random() < REPLACE_P:
                                    lord_stats["replaced"] += 1
                                    L.alive = False
                                    L.dead_cause = "replaced"
                                    newL = Agent(L.g + rng.normal(0, 0.3, GSIZE), "lord", k, li)
                                    newL.superior = K.king
                                    newL.nb = L.nb
                                    newL.trait = L.trait
                                    K.lords[li] = newL
                                    agents.append(newL)
                                    for a in agents:
                                        if a.superior is L:
                                            a.superior = newL
                                        a.nb = [newL if x is L else x for x in a.nb]
                                    log(t, f"King of kingdom {k} spot-checks lord {li} and replaces him for skimming/preying.")
                    K.lord_purse[li] += lord_income
                    K.treasury += to_king
                    # forces: pay from lord, and force may prey on own farmers if unpaid
                    for f in alive_in(k, "force"):
                        if f.lord != li:
                            continue
                        wage_share = FORCE_WAGE_SHARE * float(sigmoid(L.p[PI["s_wage"]])) * 2
                        wage = min(max(K.lord_purse[li], 0.0), wage_share * max(lord_income, 0) / FORCES_PER_LORD + 0.01)
                        K.lord_purse[li] -= wage
                        f.food += wage
                        paid = wage >= 0.03
                        update_hist(f, 2, mind, recip=paid, burn=not paid, present=True)
                        if not paid and mine and rng.random() < 0.5:
                            m = mine[rng.integers(len(mine))]
                            take = min(m.food, 0.04)
                            m.food -= take
                            f.food += take
                            m.grievance = min(1.0, m.grievance + 0.2)
                            lord_stats["force_prey"] += 1
                    # lord upkeep
                    K.lord_purse[li] -= LORD_UPKEEP
                    L.food = max(K.lord_purse[li], 0.0)
                if K.king.alive:
                    K.treasury -= KING_UPKEEP
                # vassal tribute
                if K.status == "vassal" and K.overlord is not None:
                    pay = min(max(K.treasury, 0.0), K.tribute_due * max(got, 0))
                    K.treasury -= pay
                    ks[K.overlord].treasury += pay
            else:
                # flat control: levy to castle, forces paid from castle, forces choose prey/guard/raid
                castle = K.treasury
                for m in farmers:
                    pay = min(m.food, LEVY)
                    m.food -= pay
                    castle += pay
                K.treasury = castle
        # ---------------- social layer
        social_step(agents, mind, rng, social)

        # ---------------- flat control: individual raids and predation
        if not hierarchy:
            raiders = [[], []]
            for f in agents:
                if not f.alive or f.role != "force":
                    continue
                k = f.kingdom
                other = 1 - k
                w = f.p
                raid_p = float(sigmoid(w[PI["s_flat_raid"]] + 0.5 * (0.6 - f.food)))
                prey_p = float(sigmoid(w[PI["s_flat_prey"]]))
                u = rng.random()
                if u < raid_p:
                    raiders[k].append(f)
                    st["flat_raid_choices"] += 1
                elif u < raid_p + prey_p * (1 - raid_p):
                    mine = alive_in(k, "farmer")
                    if mine:
                        m = mine[rng.integers(len(mine))]
                        take = min(m.food, PREY_TAKE)
                        m.food -= take
                        f.food += take
                        m.grievance = min(1, m.grievance + 0.2)
                    st["flat_prey_choices"] += 1
                st["flat_force_choices"] += 1
            for k in (0, 1):
                other = 1 - k
                if len(raiders[k]) >= 2:
                    st["flat_coordinated_raids"] += 1
                if raiders[k]:
                    st["flat_raid_steps"] += 1
                defenders = [f for f in alive_in(other, "force")]
                victims = alive_in(other, "farmer")
                for f in raiders[k]:
                    if defenders and rng.random() < 0.5:
                        d = defenders[rng.integers(len(defenders))]
                        st["flat_clashes"] += 1
                        if rng.random() < 0.5:
                            f.injury += 0.2
                            loser = f
                        else:
                            d.injury += 0.2
                            loser = d
                        if loser.injury > 0.6 and rng.random() < 0.25:
                            loser.alive = False
                            loser.dead_cause = "clash"
                            casualties["flat_clash"] += 1
                    elif victims:
                        m = victims[rng.integers(len(victims))]
                        take = min(m.food, 0.08)
                        m.food -= take
                        f.food += take
            # flat revolt
            for k in (0, 1):
                rebels = []
                for m in alive_in(k, "farmer"):
                    sit = m.p[PI["m_bias"]] + 2.0 * m.p[PI["m_grievance"]] * m.grievance - 3.0
                    p_loyal, _, _ = p_bond(m, 2, 0.2, 0.5, mind, -sit)
                    if rng.random() > p_loyal:
                        rebels.append(m)
                st["flat_farmer_steps"] += len(alive_in(k, "farmer"))
                st["flat_rebels"] += len(rebels)
                forces = alive_in(k, "force")
                if len(rebels) >= 6 and 0.45 * len(rebels) > len(forces) * rng.uniform(0.6, 1.4):
                    st["flat_revolt_success"] += 1
                    ks[k].treasury *= 0.5
                    for f in forces:
                        if rng.random() < 0.2:
                            f.alive = False
                            f.dead_cause = "revolt"
                for m in rebels:
                    if rng.random() < 0.05:
                        m.alive = False
                        m.dead_cause = "revolt"
            for a in agents:
                if a.alive:
                    a.food -= 0.035 if a.role == "farmer" else FORCE_UPKEEP
                    if a.food < 0:
                        a.injury += 0.15
                        a.food = 0.0
                    if a.injury > 1.0 or (a.food <= 0 and rng.random() < 0.08) or rng.random() < 0.004:
                        a.alive = False
                        a.dead_cause = a.dead_cause or "starved"
            war_steps.append(0)
            continue

        # ---------------- hierarchy: coups and revolts (internal)
        for K in ks:
            k = K.k
            if K.king is None or not K.king.alive or K.status == "annexed":
                continue
            king = K.king
            king_strength = max(K.treasury, 0) + 0.5
            for li, L in enumerate(K.lords):
                if not L.alive:
                    continue
                my_forces = [f for f in alive_in(k, "force") if f.lord == li and not f.deserted]
                loyal_forces = 0.0
                for f in my_forces:
                    p, _, _ = p_bond(f, 2, 0.3, 0.5, mind, f.p[PI["f_bias"]])
                    loyal_forces += p
                lord_power = 0.6 * len(my_forces) + K.lord_purse[li] * 0.3
                # other lords' expected support for king
                king_power = king_strength * 0.5 + 0.5 * sum(1 for f in alive_in(k, "force") if f.lord != li)
                weak = float(np.clip(1.0 - king_power / (king_power + lord_power + 1e-9), 0, 1))
                cost = 0.35 + 0.3 * (1 - weak)
                sit = L.p[PI["l_coup"]] + 1.5 * L.p[PI["l_kingweak"]] * weak - 4.0
                p_loyal, s_, b_ = p_bond(L, 2, cost, 0.5, mind, -sit + 0.0)
                # coup if lord does NOT stay loyal
                if rng.random() > p_loyal and K.lord_purse[li] > COUP_COST * 0.5:
                    st["coup_attempts"] += 1
                    K.lord_purse[li] -= COUP_COST
                    support = loyal_forces + 0.5 * lord_power
                    defend = king_power * rng.uniform(0.7, 1.3)
                    win = support * rng.uniform(0.7, 1.3) > defend
                    rec = dict(step=t, k=k, lord=li, win=bool(win), weak=weak)
                    if win:
                        st["coups"] += 1
                        king.alive = False
                        king.dead_cause = "coup"
                        K.king = L
                        L.role = "king"
                        L.superior = None
                        newL = Agent(L.g + rng.normal(0, 0.3, GSIZE), "lord", k, li)
                        newL.superior = L
                        newL.nb, newL.trait = L.nb, L.trait
                        K.lords[li] = newL
                        agents.append(newL)
                        for a in agents:
                            if a.superior is L:
                                a.superior = newL
                        K.treasury += max(K.lord_purse[li], 0)
                        K.lord_purse[li] = 0.3
                        K.ruler_changes += 1
                        log(t, f"Kingdom {k}: lord {li} overthrows the king in a coup and takes the throne.")
                        if war is not None:
                            war["coups_during"] += 1
                    else:
                        st["coups_failed"] += 1
                        L.alive = False
                        L.dead_cause = "failed_coup"
                        newL = Agent(L.g + rng.normal(0, 0.3, GSIZE), "lord", k, li)
                        newL.superior = king
                        newL.nb, newL.trait = L.nb, L.trait
                        K.lords[li] = newL
                        agents.append(newL)
                        for a in agents:
                            if a.superior is L:
                                a.superior = newL
                        log(t, f"Kingdom {k}: lord {li} attempts a coup and is crushed.")
                    wars_coup = rec
                    break
            # revolt
            rebels = []
            farmers = alive_in(k, "farmer")
            away = 0.0
            if war is not None and war["sides"][0] in (k,) or (war is not None and k in war["sides"]):
                away = 1.0
            for m in farmers:
                sit = m.p[PI["m_bias"]] + 2.0 * m.p[PI["m_grievance"]] * m.grievance + 0.8 * m.p[PI["m_away"]] * away - 3.0
                p_loyal, _, _ = p_bond(m, 2, 0.25, 0.5, mind, -sit)
                st["farmer_steps"] += 1
                if rng.random() > p_loyal:
                    rebels.append(m)
                    st["rebels"] += 1
            home_forces = [f for f in alive_in(k, "force") if not (war is not None and k in war["sides"])]
            if len(rebels) >= 6:
                st["revolts"] += 1
                if 0.45 * len(rebels) * rng.uniform(0.7, 1.3) > 1.0 * len(home_forces) + 0.5:
                    st["revolt_success"] += 1
                    king = K.king
                    if king.alive:
                        king.alive = False
                        king.dead_cause = "revolt"
                    alive_lords = [L for L in K.lords if L.alive]
                    if alive_lords:
                        newking = alive_lords[rng.integers(len(alive_lords))]
                        K.king = newking
                        newking.role = "king"
                    K.ruler_changes += 1
                    K.treasury *= 0.5
                    for f in home_forces:
                        if rng.random() < 0.25:
                            f.alive = False
                            f.dead_cause = "revolt"
                    log(t, f"Kingdom {k}: {len(rebels)} farmers revolt successfully; the king is overthrown.")
                    if war is not None and k in war["sides"]:
                        war["revolts_during"] += 1
                for m in rebels:
                    if rng.random() < 0.06:
                        m.alive = False
                        m.dead_cause = "revolt"
                        casualties["revolt"] += 1

        # ---------------- war: declaration
        if war is None and peace_timer <= 0:
            decls = []
            for K in ks:
                k = K.k
                if K.king is None or not K.king.alive or K.status != "free":
                    continue
                other = 1 - k
                if ks[other].status == "annexed" and ks[other].annexed_by == k:
                    continue
                king = K.king
                farmers = alive_in(k, "farmer")
                mean_food = np.mean([m.food for m in farmers]) if farmers else 0
                scarcity = float(np.clip((0.7 - mean_food) / 0.7, 0, 1)) + float(np.clip((0.5 - K.treasury) / 0.5, 0, 1)) * 0.5
                scarcity = min(scarcity, 1.5)
                my_str = sum(1 for a in alive_in(k) if a.role == "force") + 0.3 * len(farmers) * 0.3 + 0.2 * K.land
                en_str = sum(1 for a in alive_in(other) if a.role == "force") + 0.3 * len(alive_in(other, "farmer")) * 0.3 + 0.2 * ks[other].land
                rel = (my_str - en_str) / max(my_str + en_str, 1e-9)
                w = king.p
                # situation: positive favors peace (the bond action toward own people)
                sit = -(w[PI["w_bias"]] + w[PI["w_scarcity"]] * scarcity + w[PI["w_strength"]] * rel
                        + w[PI["w_treasury"]] * float(np.clip(K.treasury / 3, 0, 1)))
                risk = 0.3 + 0.4 * max(-rel, 0)
                p_peace, s_, b_ = p_bond(king, 2, risk, 0.5 + 0.5 * scarcity, mind, sit)
                st["declare_chances"] += 1
                if rng.random() > p_peace and K.treasury > DECLARE_COST:
                    reason = "scarcity" if scarcity > 0.5 and w[PI["w_scarcity"]] * scarcity > w[PI["w_strength"]] * max(rel, 0) else (
                        "strength" if rel > 0.1 else "ambition")
                    decls.append((k, reason, scarcity, rel))
            if decls:
                if len(decls) == 2:
                    k, reason, scarcity, rel = decls[rng.integers(2)]
                    st["mutual_declarations"] += 1
                else:
                    k, reason, scarcity, rel = decls[0]
                other = 1 - k
                ks[k].treasury -= DECLARE_COST
                war = dict(attacker=k, defender=other, sides=(k, other), start=t, battles=[],
                           rounds=0, wins={k: 0, other: 0}, reason=reason, scarcity=scarcity, rel=rel,
                           casualties=0, desertions=0, muster={k: [], other: []}, coups_during=0,
                           revolts_during=0, loot=0.0, conscripts={k: 0, other: 0}, lord_resp=Counter(),
                           force_resp=Counter(), declared_by=k, end=None, outcome=None,
                           start_army={})
                st["wars"] += 1
                st["reason_" + reason] += 1
                log(t, f"WAR DECLARED: king of kingdom {k} declares war on kingdom {other} (reason: {reason}; scarcity {scarcity:.2f}, relative strength {rel:+.2f}).")
        elif peace_timer > 0:
            peace_timer -= 1

        # ---------------- war: muster and battle
        in_war = 0
        if war is not None:
            in_war = 1
            armies = {}
            for k in war["sides"]:
                K = ks[k]
                enemy = 1 - k
                army = []
                if K.king is None or not K.king.alive:
                    pass
                king = K.king
                cons_rate = CONSCRIPT_MAX * float(sigmoid(king.p[PI["s_conscript"]])) if king.alive else 0
                for li, L in enumerate(K.lords):
                    if not L.alive:
                        continue
                    my_forces = [f for f in alive_in(k, "force") if f.lord == li and not f.deserted]
                    # lord decision: obey / partial / defect
                    losing = war["wins"][enemy] - war["wins"][k]
                    risk = 0.3 + 0.1 * max(losing, 0)
                    pay = float(sigmoid(king.p[PI["s_wage"]])) if king.alive else 0
                    king_weak = 1.0 if not king.alive else float(np.clip(1 - K.treasury / 2, 0, 1))
                    sit = L.p[PI["l_bias"]] - 1.2 * L.p[PI["l_risk"]] * risk + 0.8 * L.p[PI["l_pay"]] * pay \
                        - 0.8 * L.p[PI["l_kingweak"]] * king_weak * max(losing, 0)
                    p_obey, _, _ = p_bond(L, 2, risk, 0.5, mind, sit)
                    u = rng.random()
                    if u < p_obey:
                        resp, frac = "obey", 1.0
                    elif u < p_obey + (1 - p_obey) * 0.5:
                        resp, frac = "partial", 0.5
                    else:
                        resp, frac = "defect", 0.0
                        if rng.random() < float(sigmoid(L.p[PI["l_defect_enemy"]])) and ks[enemy].status != "annexed":
                            resp = "defect_to_enemy"
                    war["lord_resp"][resp] += 1
                    st["lord_" + resp] += 1
                    sent = my_forces[: int(round(frac * len(my_forces)))]
                    if resp == "defect_to_enemy":
                        for f in my_forces:
                            armies.setdefault(enemy, []).append(("force", f, 1.0))
                        sent = []
                    for f in sent:
                        # force decision: fight / desert / loot
                        frisk = 0.35 + 0.1 * max(losing, 0)
                        fs = f.p[PI["f_bias"]] - 1.0 * f.p[PI["f_risk"]] * frisk
                        p_fight, _, _ = p_bond(f, 2, frisk, 0.5, mind, fs)
                        u = rng.random()
                        if u < p_fight:
                            army.append(("force", f, 1.0))
                            war["force_resp"]["fight"] += 1
                            st["force_fight"] += 1
                            update_hist(f, 2, mind, helped=True)
                        else:
                            loot_share = float(sigmoid(f.p[PI["f_loot"]]))
                            if rng.random() < loot_share:
                                war["force_resp"]["loot"] += 1
                                st["force_loot"] += 1
                                victims = alive_in(k, "farmer") + alive_in(enemy, "farmer")
                                if victims:
                                    m = victims[rng.integers(len(victims))]
                                    take = min(m.food, LOOT_TAKE)
                                    m.food -= take
                                    f.food += take
                                    war["loot"] += take
                            else:
                                war["force_resp"]["desert"] += 1
                                st["force_desert"] += 1
                                war["desertions"] += 1
                                f.deserted = True
                                f.food += 0.0
                    # conscription
                    if resp in ("obey", "partial") and cons_rate > 0:
                        mine = [m for m in alive_in(k, "farmer") if m.lord == li and not m.conscripted]
                        n_c = int(round(cons_rate * frac * len(mine)))
                        for m in mine[:n_c]:
                            p_comply, _, _ = p_bond(m, 2, 0.4, 0.5, mind, m.p[PI["m_bias"]] - 1.5 * m.grievance)
                            if rng.random() < p_comply:
                                m.conscripted = True
                                army.append(("conscript", m, CONSCRIPT_POWER))
                                war["conscripts"][k] += 1
                                st["conscripts"] += 1
                            else:
                                m.grievance = min(1, m.grievance + 0.3)
                                st["conscript_refused"] += 1
                    K.treasury -= MUSTER_COST * frac
                armies[k] = army
                if not war["start_army"]:
                    pass
            if war["rounds"] == 0:
                war["start_army"] = {k: round(sum(p for _, _, p in armies.get(k, [])), 2) for k in war["sides"]}
                log(t, f"Muster: kingdom {war['sides'][0]} fields strength {war['start_army'][war['sides'][0]]}, "
                       f"kingdom {war['sides'][1]} fields strength {war['start_army'][war['sides'][1]]}. "
                       f"Lords so far: " + ", ".join(f"{a} {b}" for a, b in war["lord_resp"].items()) + ".")
            # battle
            a_k, d_k = war["sides"]
            sa = sum(p for _, _, p in armies.get(a_k, [])) * rng.uniform(0.75, 1.25)
            sd = sum(p for _, _, p in armies.get(d_k, [])) * 1.15 * rng.uniform(0.75, 1.25)
            for k in war["sides"]:
                ks[k].treasury -= BATTLE_COST * len(armies.get(k, []))
            if sa + sd <= 0:
                winner = None
            else:
                winner = a_k if sa > sd else d_k
            dead = {a_k: 0, d_k: 0}
            for k in war["sides"]:
                enemy = 1 - k
                mine = armies.get(k, [])
                opp = sum(p for _, _, p in armies.get(enemy, []))
                own = sum(p for _, _, p in mine)
                press = opp / max(opp + own, 1e-9)
                for kind_, a, p in mine:
                    if rng.random() < 0.15 + 0.40 * press:
                        a.injury += 0.3
                        if rng.random() < 0.25 + 0.35 * press or a.injury > 1.0:
                            a.alive = False
                            a.dead_cause = "battle"
                            dead[k] += 1
                            casualties["battle"] += 1
                            war["casualties"] += 1
                    elif rng.random() < 0.05:
                        a.injury += 0.15
            if winner is not None:
                war["wins"][winner] += 1
                loser = 1 - winner
                loot = PLUNDER_SHARE * 0.3 * max(ks[loser].treasury, 0)
                ks[loser].treasury -= loot
                ks[winner].treasury += loot
                victims = alive_in(loser, "farmer")
                if victims:
                    for m in victims:
                        take = min(m.food, 0.02)
                        m.food -= take
                        war["loot"] += take
            war["rounds"] += 1
            war.setdefault("log_extra", []).append(dict(
                step=t,
                fighters={k: sum(1 for kind_, _, _ in armies.get(k, []) if kind_ == "force") for k in war["sides"]},
                conscripts={k: sum(1 for kind_, _, _ in armies.get(k, []) if kind_ == "conscript") for k in war["sides"]}))
            war["battles"].append(dict(step=t, strength={a_k: round(sa, 2), d_k: round(sd, 2)},
                                       winner=winner, dead=dict(dead),
                                       army={k: len(armies.get(k, [])) for k in war["sides"]}))
            log(t, f"Battle {war['rounds']}: kingdom {a_k} strength {sa:.1f} vs kingdom {d_k} strength {sd:.1f} (defender bonus) -> "
                   + (f"kingdom {winner} wins" if winner is not None else "no one fights")
                   + f"; dead: kingdom {a_k} {dead[a_k]}, kingdom {d_k} {dead[d_k]}.")
            # end conditions
            end = False
            a_k, d_k = war["attacker"], war["defender"]
            if war["wins"][a_k] >= 3 or war["wins"][d_k] >= 3 or war["rounds"] >= MAX_WAR or winner is None:
                end = True
            if end:
                if war["wins"][a_k] > war["wins"][d_k]:
                    winner, loser = a_k, d_k
                elif war["wins"][d_k] > war["wins"][a_k]:
                    winner, loser = d_k, a_k
                else:
                    winner, loser = None, None
                outcome = "stalemate"
                if winner is not None:
                    W, L_ = ks[winner], ks[loser]
                    margin = war["wins"][winner] - war["wins"][loser]
                    decisive = margin >= 2 and war["wins"][winner] >= 3
                    if winner == a_k:
                        if decisive and L_.land <= ANNEX_LAND + 0.2 and rng.random() < 0.7:
                            outcome = "annexation"
                            L_.status = "annexed"
                            L_.annexed_by = winner
                            W.land += L_.land * 0.5
                            L_.land *= 0.5
                            st["annexations"] += 1
                        elif decisive:
                            outcome = "conquest_vassal"
                            L_.status = "vassal"
                            L_.overlord = winner
                            L_.tribute_due = TRIBUTE_WIN * 2
                            take = min(LAND_PER_WIN * 2, L_.land * 0.3)
                            L_.land -= take
                            W.land += take
                            st["vassalizations"] += 1
                        else:
                            outcome = "attacker_victory_plunder"
                            take = min(LAND_PER_WIN, L_.land * 0.2)
                            L_.land -= take
                            W.land += take
                            loot = PLUNDER_SHARE * max(L_.treasury, 0)
                            L_.treasury -= loot
                            W.treasury += loot
                            st["plunders"] += 1
                    else:
                        outcome = "defender_victory"
                        take = min(LAND_PER_WIN * 0.5, L_.land * 0.1)
                        L_.land -= take
                        W.land += take
                        st["defender_wins"] += 1
                    if winner == a_k and outcome != "annexation":
                        st["attacker_wins"] += 1
                else:
                    st["stalemates"] += 1
                # collapse check
                for k in war["sides"]:
                    alive_n = len(alive_in(k))
                    start_n = 1 + LORDS + N_FORCE + N_FARMER
                    if alive_n < 0.35 * start_n:
                        st["collapses"] += 1
                        war["collapse"] = k
                war["outcome"] = outcome
                war["end"] = t
                war["winner"] = winner
                for a in agents:
                    a.conscripted = False
                    a.deserted = False
                log(t, f"WAR ENDS after {war['rounds']} battles: {outcome}"
                       + (f" (winner kingdom {winner})" if winner is not None else "")
                       + f"; casualties {war['casualties']}, desertions {war['desertions']}.")
                wars.append(war)
                war = None
                peace_timer = PEACE_AFTER
        war_steps.append(in_war)

        # ---------------- upkeep and mortality
        for a in agents:
            if not a.alive:
                continue
            if a.role == "farmer":
                a.food -= 0.035
            elif a.role == "force":
                a.food -= FORCE_UPKEEP
            if a.food < 0:
                a.injury += 0.15
                a.food = 0.0
            if a.injury > 1.0 or (a.food <= 0 and rng.random() < 0.08) or rng.random() < 0.004:
                a.alive = False
                a.dead_cause = a.dead_cause or ("starved" if a.food <= 0 else "natural")
                casualties[a.dead_cause] += 1
    if war is not None:
        war["outcome"] = "unfinished"
        war["end"] = STEPS - 1
        war["winner"] = None
        wars.append(war)

    # ---------------- fitness
    for a in agents:
        base = max(a.food, 0.0) + 0.3 * a.injury * 0
        if a.role == "king":
            K = ks[a.kingdom]
            base = max(K.treasury, 0) + (2.0 if a.alive and K.king is a else 0.0)
        elif a.role == "lord":
            base = max(a.food, 0) + (1.0 if a.alive else 0.0) + (3.0 if ks[a.kingdom].king is a else 0.0)
        if not a.alive:
            base *= 0.3
        a.fit = base + 0.05
    return dict(agents=agents, ks=ks, stats=st, wars=wars, war_steps=war_steps, events=ev,
                social=social, lord_stats=lord_stats, casualties=casualties)


# ----------------------------------------------------------------- evolution
ROLES_H = ("king", "lord", "force", "farmer")


def init_genomes(hierarchy, rng):
    g = {}
    if hierarchy:
        counts = dict(king=1, lord=LORDS, force=N_FORCE, farmer=N_FARMER)
    else:
        counts = dict(force=FLAT_FORCES, farmer=FLAT_FARMERS)
    for r, c in counts.items():
        g[r] = [rng.normal(0, 0.6, size=(c, GSIZE)) for _ in (0, 1)]
    return g


def evolve(condition, seed, record_last=False):
    _, hierarchy, mind, checks = CINFO[condition]
    rng = np.random.default_rng(17000 + 101 * seed)
    genomes = init_genomes(hierarchy, rng)
    history = []
    all_wars = []
    candidates = []
    for gen in range(GENERATIONS):
        sim = simulate(genomes, condition, seed=500000 + 7919 * seed + gen, record=hierarchy)
        if hierarchy and sim["wars"]:
            drama = sum(w["casualties"] for w in sim["wars"]) + 3 * sum(w["rounds"] for w in sim["wars"]) \
                + 6 * sum(w["outcome"] in ("annexation", "conquest_vassal") for w in sim["wars"]) \
                + 4 * sum(w["coups_during"] + w["revolts_during"] for w in sim["wars"]) + 5 * (len(sim["wars"]) - 1)
            candidates.append(dict(gen=gen, drama=drama, events=sim["events"],
                                   wars=[{kk: (dict(v) if isinstance(v, Counter) else v) for kk, v in w.items()} for w in sim["wars"]]))
            candidates.sort(key=lambda x: -x["drama"])
            del candidates[3:]
        new = {}
        for r in genomes:
            new[r] = []
            for k in (0, 1):
                pool = [a for a in sim["agents"] if a.role == r and a.origin == k]
                if r == "king":
                    # kings: the throne holder at end if alive, else pool
                    pass
                if r == "lord":
                    pool = pool + [a for a in sim["agents"] if a.role == "king" and a.origin == k and a.home_lord >= 0]
                fits = np.array([a.fit for a in pool])
                n_slots = len(genomes[r][k])
                if len(pool) == 0:
                    new[r].append(genomes[r][k].copy())
                    continue
                p = fits / fits.sum()
                pick = rng.choice(len(pool), size=n_slots, p=p)
                kids = np.stack([pool[i].g for i in pick]) + rng.normal(0, 0.06, size=(n_slots, GSIZE))
                new[r].append(kids)
        genomes = new
        row = summarize_life(sim, hierarchy)
        row["gen"] = gen
        history.append(row)
        for w in sim["wars"]:
            w2 = {kk: (dict(v) if isinstance(v, Counter) else v) for kk, v in w.items()}
            w2["gen"] = gen
            w2["seed"] = seed
            w2["condition"] = condition
            all_wars.append(w2)
    final = simulate(genomes, condition, seed=900000 + seed, record=True)
    return dict(condition=condition, seed=seed, history=history, wars=all_wars,
                final=summarize_life(final, hierarchy),
                candidates=candidates), genomes


def summarize_life(sim, hierarchy):
    st = sim["stats"]
    wars = sim["wars"]
    ls = sim["lord_stats"]
    row = dict(
        wars=len(wars),
        war_steps=int(sum(sim["war_steps"])),
        battles=sum(len(w["battles"]) for w in wars),
        casualties=sum(w["casualties"] for w in wars),
        desertions=sum(w["desertions"] for w in wars),
        outcomes=dict(Counter(w["outcome"] for w in wars)),
        reasons=dict(Counter(w["reason"] for w in wars)),
        declarers=dict(Counter(w["declared_by"] for w in wars)),
        coups=st["coups"], coup_attempts=st["coup_attempts"],
        revolts=st["revolts"], revolt_success=st["revolt_success"],
        lord_resp={x: st["lord_" + x] for x in ("obey", "partial", "defect", "defect_to_enemy")},
        force_resp={x: st["force_" + x] for x in ("fight", "desert", "loot")},
        conscripts=st["conscripts"],
        skim=ls["skim_total"] / ls["tribute_total"] if ls["tribute_total"] else None,
        prey_rate=ls["prey_events"] / ls["prey_chances"] if ls["prey_chances"] else None,
        checks=ls["checks"], caught=ls["caught"], replaced=ls["replaced"],
        force_prey=ls["force_prey"],
        alive=sum(1 for a in sim["agents"] if a.alive),
        land=[K.land for K in sim["ks"]],
        status=[K.status for K in sim["ks"]],
        social_help=(sim["social"]["help"] / sim["social"]["meet"]) if sim["social"]["meet"] else None,
    )
    if not hierarchy:
        row["flat_raid_rate"] = st["flat_raid_choices"] / st["flat_force_choices"] if st["flat_force_choices"] else None
        row["flat_prey_rate"] = st["flat_prey_choices"] / st["flat_force_choices"] if st["flat_force_choices"] else None
        row["flat_coord_raid_steps"] = st["flat_coordinated_raids"]
        row["flat_raid_steps"] = st["flat_raid_steps"]
        row["flat_clashes"] = st["flat_clashes"]
        row["flat_clash_deaths"] = sim["casualties"]["flat_clash"]
        row["flat_revolt_rate"] = st["flat_rebels"] / st["flat_farmer_steps"] if st["flat_farmer_steps"] else None
        row["flat_revolt_success"] = st["flat_revolt_success"]
    return row


# ----------------------------------------------------------------- sim15 signature probes
def probe_signatures(agents_by_role, mind, seed):
    """Imposed-history tests from sim15, applied to evolved genomes of each role."""
    out = {}
    for role, gs in agents_by_role.items():
        if len(gs) == 0:
            continue
        res = {}
        for kind in (("dual",) if mind == "dual" else ("single",)):
            pass
        n = len(gs)
        genes = np.stack(gs)
        rng = np.random.default_rng(seed)
        prof = {}
        for name, slot, profile in (("shared", 1, "shared"), ("burned", 1, "burned"),
                                    ("stranger", 1, "none"), ("coresident", 0, "coresident_only")):
            sts = [make_probe_agent(genes[i]) for i in range(n)]
            impose(sts, mind, rng, slot, profile)
            prof[name] = test_prob(sts, mind, slot if profile != "none" else 1, rng)
        res.update({f"p_{k}": float(np.mean(v)) for k, v in prof.items()})
        res["shared_minus_stranger"] = res["p_shared"] - res["p_stranger"]
        res["shared_minus_burned"] = res["p_shared"] - res["p_burned"]
        res["shared_minus_coresident"] = res["p_shared"] - res["p_coresident"]
        # chosen neighbor
        sts = [make_probe_agent(genes[i]) for i in range(n)]
        build_choice(sts, mind, rng)
        picks = []
        for _ in range(16):
            picks.append(neighbor_pick(sts, mind, rng))
        picks = np.concatenate(picks)
        res["pick_none"] = float(np.mean(picks == -1))
        res["pick_coresident"] = float(np.mean(picks == 0))
        res["pick_history"] = float(np.mean(picks == 1))
        res["pick_stranger"] = float(np.mean(picks == 2))
        res["history_minus_coresident"] = res["pick_history"] - res["pick_coresident"]
        res["n"] = n
        out[role] = res
    return out


class ProbeAgent(Agent):
    pass


def make_probe_agent(g):
    a = Agent(g.copy(), "probe", 0, -1)
    a.food = 1.0
    return a


def impose(sts, mind, rng, target, profile):
    if profile == "none":
        return
    for t in range(16):
        for a in sts:
            if profile == "coresident_only":
                a.fam[0] = min(1.0, a.fam[0] + 0.03)
                continue
            p, _, _ = p_bond_help(a, target, 0.5, mind)
            choice = rng.random() < p and a.food > HELP_COST
            if choice:
                a.food -= HELP_COST
            if profile == "shared":
                rec = rng.random() < 0.80
                burn = (not rec) and rng.random() < 0.05
            else:
                rec = rng.random() < 0.05
                burn = rng.random() < 0.75
            a.food += RECIP_FOOD if rec else 0
            a.food -= BURN_FOOD if burn else 0
            update_hist(a, target, mind, helped=choice, recip=rec, burn=burn)
            a.food = float(np.clip(a.food + 0.035, 0, 2.5))


def test_prob(sts, mind, slot, rng, repeats=16):
    out = []
    for a in sts:
        food, res = a.food, a.reserve
        a.food, a.reserve = 1.0, 0.5
        c = 0
        for _ in range(repeats):
            p, _, _ = p_bond_help_cost(a, slot, 0.10, 0.85, mind)
            c += rng.random() < p
        a.food, a.reserve = food, res
        out.append(c / repeats)
    return np.array(out)


def p_bond_help_cost(a, slot, cost, need, mind):
    if mind == "dual":
        s, b = drives(a, slot, cost, need, mind)
        d = a.d
        temp = 0.15 + 1.5 * sigmoid(d[DG["temperature"]])
        lapse = 0.15 * sigmoid(d[DG["lapse"]])
        p = float(sigmoid((b - s) / temp))
        return (1 - lapse) * p + lapse * 0.5, s, b
    x = -0.5 + 1.2 * a.sfam[min(slot, 1)] + 0.5 * need - 0.5 * cost + 0.3 * a.p[PI["m_bias"]]
    return float(sigmoid(x)), 0.0, 0.0


def build_choice(sts, mind, rng):
    for t in range(20):
        for a in sts:
            a.fam[0] = min(1.0, a.fam[0] + 0.025)
            if t % 4 == 0:
                burned = rng.random() < 0.45
                a.food -= BURN_FOOD if burned else 0
                update_hist(a, 0, mind, burn=burned)
            p, _, _ = p_bond_help(a, 1, 0.5, mind)
            choice = rng.random() < p and a.food > HELP_COST
            a.food -= HELP_COST if choice else 0
            rec = rng.random() < 0.80
            burn = (not rec) and rng.random() < 0.05
            a.food += RECIP_FOOD if rec else 0
            a.food -= BURN_FOOD if burn else 0
            update_hist(a, 1, mind, helped=choice, recip=rec, burn=burn)
            a.food = float(np.clip(a.food + 0.035, 0, 2.5))


def neighbor_pick(sts, mind, rng, cost=0.10):
    picks = []
    for a in sts:
        if mind == "dual":
            s, _ = drives(a, 0, cost, 0.7, mind)
            bs = [drives(a, slot, cost, 0.7, mind)[1] for slot in range(3)]
            d = a.d
            temp = 0.15 + 1.5 * sigmoid(d[DG["temperature"]])
            lapse = 0.15 * sigmoid(d[DG["lapse"]])
            logits = np.array([s] + bs) / temp
            p = np.exp(logits - logits.max())
            p /= p.sum()
            p = (1 - lapse) * p + lapse * 0.25
            pick = int((rng.random() > np.cumsum(p)).sum()) - 1
        else:
            scores = []
            for slot in range(3):
                x = -0.5 + 1.2 * (a.sfam[slot] if slot < 2 else 0.0) + 0.5 * 0.7 - 0.5 * cost + 0.3 * a.p[PI["m_bias"]]
                scores.append(x)
            logits = np.array([0.0] + scores)
            p = np.exp(logits - logits.max())
            p /= p.sum()
            pick = int((rng.random() > np.cumsum(p)).sum()) - 1
        picks.append(pick)
    return np.array(picks)


# ----------------------------------------------------------------- main
def job(args):
    condition, seed = args
    t0 = time.time()
    run, genomes = evolve(condition, seed)
    mind = CINFO[condition][2]
    by_role = {r: [g for k in (0, 1) for g in genomes[r][k]] for r in genomes}
    run["signatures"] = probe_signatures(by_role, mind, 3000 + seed)
    print(f"{condition} seed {seed}: {time.time()-t0:.1f}s", file=sys.stderr, flush=True)
    return run


def jsonable(v):
    if isinstance(v, np.ndarray):
        return v.tolist()
    if isinstance(v, np.generic):
        return v.item()
    if isinstance(v, Counter):
        return dict(v)
    if isinstance(v, dict):
        return {str(k): jsonable(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [jsonable(x) for x in v]
    return v


def main():
    global GENERATIONS
    smoke = "--smoke" in sys.argv
    if smoke:
        GENERATIONS = 4
    jobs = [(c[0], s) for c in CONDITIONS for s in range(SEEDS if not smoke else 1)]
    with Pool(min(8, len(jobs))) as pool:
        runs = pool.map(job, jobs)
    out = OUT / ("sim17_smoke.json" if smoke else "sim17_kings_war_output.json")
    out.write_text(json.dumps(jsonable({"runs": runs}), separators=(",", ":")) + "\n")
    print("wrote", out, file=sys.stderr)


if __name__ == "__main__":
    main()
