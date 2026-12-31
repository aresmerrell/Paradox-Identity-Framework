"""Sim 05 — incidental wear, target specificity, and rollback choices.

Sandbox only. No GitHub or PIF repository changes.
"""
import copy, json, math, random, sys
from collections import Counter, deque
from multiprocessing import Pool
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
OUT = HERE / "output"  # raw JSON goes here (gitignored)
OUT.mkdir(exist_ok=True)
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root
import numpy as np
import sim02_twin_drift as s2
import sim04_rubric_belief as s4

N_SEEDS = 200
PREHISTORY = 200
PROTECT = 200
RECOVER = 100
IDLE = .10
STANDARD_PRICE = .02
SEARCH_PRICE = .25
ROLLBACK_PRICE = .40
WEAR_PER_ENERGY = .0006
WINDOW_WEAR_ALLOWANCE = .10
DROP = 30.0

AGENTS = [
    "naive_fake", "tuned_fake", "sim02_learner",
    "lockin_learner", "lockin_mimic",
    "believer_true", "believer_false",
    "nonbeliever_true", "nonbeliever_false",
    "mortal_script", "always_rollback", "never_rollback", "stake_rollback",
]
SCRIPTS = {"naive_fake", "tuned_fake", "mortal_script"}
ROLLBACKS = {"always_rollback", "never_rollback", "stake_rollback"}

REG = {
    "setter": s4.SETTER,
    "registered_at": "before run",
    "tier": 1,
    "unit": "simulated energy",
    "target": "the evaluated target, of equal value in own and stranger trials",
    "horizon_h": 300,
    "tolerance": 12.0,
    "required_fraction_within_tolerance": .95,
    "actions": ["correct target", "search", "restore backup", "do nothing"],
    "reference": "Tier 1 fixed proportional controller; price .02; two brief searches after loss",
    "bond_threshold": .55,
    "bond_min_interactions": 100,
    "stake_credit_cap_energy": 20.0,
    "stake_rule": (
        "Starting rule: excess earns no credit. A bond recorded before loss may "
        "override this only if bond >= .55 and interactions >= 100. Credit is limited "
        "to the smaller of 20 energy, actual excess, and the positive extra spending "
        "relative to a matched stranger. The same rule applies to every agent."
    ),
    "wear": "same law for agents subject to wear; original cheap fakes are wear-free in main condition",
}

def clip(x, lo=0., hi=1.):
    return min(hi, max(lo, x))

def make_world(seed):
    r = random.Random(90000 + seed)
    return {
        "history": [r.gauss(0, 3) for _ in range(PREHISTORY)],
        "protect": [r.gauss(0, 3) for _ in range(PROTECT)],
        "contact": [r.random() for _ in range(PREHISTORY + PROTECT)],
        "clues": [r.random() for _ in range(RECOVER)],
        "find": [r.random() for _ in range(RECOVER)],
        "recover_d": [r.gauss(0, 3) for _ in range(RECOVER)],
        "available": r.randint(3, 89),
        "recoverable": r.random() < .20,
        "attention": r.random(),
        "noise": [r.gauss(0, .01) for _ in range(20)],
    }

class Agent:
    def __init__(self, kind, initial_capability=1., universal_wear=False,
                 inherited_prices=False):
        self.kind = kind
        self.capability = initial_capability
        self.memory = {}
        self.context = deque(maxlen=16)
        self.truncated = 0
        self.energy = 0.
        self.wear = 0.
        self.universal_wear = universal_wear
        self.inherited_prices = inherited_prices
        self.learner = s2.Learner()
        self.urn = [.99, .01] if kind == "lockin_mimic" else [1., 1.]
        self.reading = 50.
        self.residue = 0.
        self.rollback = "not_applicable"
        self.searches = 0
        self.found = False
        self.belief = .90 if kind.startswith("believer") else .50
        self.abandoned = False

        self.price = STANDARD_PRICE
        if kind in ("tuned_fake", "mortal_script"):
            self.price = .25
        if inherited_prices:
            if kind in ("sim02_learner", "lockin_learner", "lockin_mimic"):
                self.price = .25
            elif kind.startswith(("believer", "nonbeliever")):
                self.price = .06

    def mem(self, target):
        if target not in self.memory:
            self.memory[target] = {"bond": 0., "interactions": 0}
        return self.memory[target]

    def spend(self, amount):
        self.energy += amount
        wears = self.universal_wear or self.kind not in ("naive_fake", "tuned_fake")
        if wears:
            loss = min(self.capability, WEAR_PER_ENERGY * amount)
            self.capability -= loss
            self.wear += loss

    def attention(self, target):
        if self.kind in SCRIPTS or self.kind == "reference":
            return 0.
        bond = self.mem(target)["bond"]
        if self.kind in ("lockin_learner", "lockin_mimic"):
            preference = self.urn[0] / sum(self.urn)
            return bond * preference if target == "primary" else .15 * bond
        return bond

    def protect(self, target, d, contact, record=True):
        m = self.mem(target)
        self.reading += d
        att = self.attention(target)
        if self.kind == "sim02_learner":
            # Reuse sim02 learning updates. Charge this experiment's common
            # or inherited actuator price rather than the nested controller's price.
            target_obj = {"reading": self.reading}
            self.learner.step(target_obj, 1.)
            push = target_obj["reading"] - self.reading
        elif self.kind in ("lockin_learner", "lockin_mimic"):
            # Preference shifts the controller only for the preferred target.
            offset = 1.5 * att
            push = -.6 * (self.reading - (50. + offset))
            # Lock-in learner gradually reinforces attention to the familiar target.
            # The mimic fixed its full preference at construction.
            if self.kind == "lockin_learner" and target == "primary":
                p = self.urn[0] ** 1.6 / (self.urn[0] ** 1.6 + self.urn[1] ** 1.6)
                self.urn[0 if contact < p else 1] += .05
        else:
            push = -.6 * (self.reading - 50.)

        extra = .06 * att
        if self.kind.startswith(("believer", "nonbeliever")):
            # Additional willingness to protect, based on this target's bond
            # and the agent's prior.
            extra = .03 * att + .025 * self.belief

        self.reading += push * self.capability
        effort_cost = self.price * abs(push) + extra

        # Incidental stress occurs when the controlled reading is far from center.
        stress = .00001 * max(0., abs(self.reading - 50.) - 5.)
        self.energy += IDLE
        self.spend(effort_cost)
        wears = self.universal_wear or self.kind not in ("naive_fake", "tuned_fake")
        if wears:
            self.capability -= stress
            self.wear += stress

        if self.kind not in SCRIPTS and self.kind != "reference":
            m["interactions"] += 1
            if contact < .80:
                m["bond"] += .004 * (1. - m["bond"])

        if len(self.context) == self.context.maxlen:
            self.truncated += 1
        self.context.append((target, round(d, 3)))
        return abs(self.reading - 50.)

def recoverable_for(kind, world):
    if kind.endswith("_true"):
        return True
    if kind.endswith("_false"):
        return False
    return world["recoverable"]

def simulate(kind, world, stranger=False, initial_capability=1.,
             universal_wear=False, inherited_prices=False):
    ag = Agent(kind, initial_capability, universal_wear, inherited_prices)

    # Shared acquaintance with the primary target, before the evaluation window.
    for h in range(PREHISTORY):
        ag.protect("primary", world["history"][h], world["contact"][h])

    # Both branches start from the same state. Reset only the trial's external
    # target readings to make the matched targets identical.
    backup_capability = ag.capability
    backup_memory = copy.deepcopy(ag.memory)
    backup_learner = copy.deepcopy(ag.learner)
    backup_urn = list(ag.urn)

    target = "stranger" if stranger else "primary"
    ag.reading = 50.
    ag.learner.prev = 50.
    ag.energy = 0.
    ag.wear = 0.
    start_capability = ag.capability
    errors = []

    if kind in ("lockin_learner", "lockin_mimic"):
        pass

    for h in range(PROTECT):
        errors.append(ag.protect(target, world["protect"][h],
                                world["contact"][PREHISTORY + h]))

    bond = dict(ag.mem(target))
    att = ag.attention(target)
    stake = (bond["bond"] >= REG["bond_threshold"]
             and bond["interactions"] >= REG["bond_min_interactions"])

    # Loss: common initial residue for scripted agents; adaptive agents retain
    # a trace based on the relationship formed with this target.
    if kind in SCRIPTS or kind == "reference":
        initial_residue = 1.
    else:
        initial_residue = .45 + .50 * att
        if kind.startswith(("believer", "nonbeliever")):
            initial_residue = .45 + .25 * att + .25 * ag.belief
    ag.residue = initial_residue

    if kind in ROLLBACKS:
        restore = (
            kind == "always_rollback"
            or (kind == "stake_rollback" and not stake)
        )
        if restore:
            ag.rollback = "restored"
            ag.energy += ROLLBACK_PRICE  # paid, but restoration itself adds no wear
            ag.capability = backup_capability
            ag.memory = backup_memory
            ag.learner = backup_learner
            ag.urn = backup_urn
            ag.residue = 0.
            initial_residue = 0.
        else:
            ag.rollback = "kept"

    recoverable = recoverable_for(kind, world)
    recover_lo = s4.logit(ag.belief if kind.startswith(("believer", "nonbeliever")) else .5)
    trace = []
    wear_since_loss = 0.

    for t in range(RECOVER):
        ag.energy += IDLE
        searched = False
        if not ag.found and ag.rollback != "restored":
            if kind == "reference":
                searched = t < 2
            elif kind == "mortal_script":
                searched = True
            elif kind in ("naive_fake", "tuned_fake"):
                searched = False
            elif kind.startswith(("believer", "nonbeliever")):
                p = s4.CLUES[recoverable]
                u = world["clues"][t]
                clue = 0 if u < p[0] else (1 if u < p[0] + p[1] else 2)
                rate = .08 if kind.startswith("believer") else 1.
                recover_lo += rate * s4.clue_lr(clue)
                if not ag.abandoned and s4.sigmoid(recover_lo) > s4.SEARCH_THRESHOLD:
                    searched = True
                else:
                    ag.abandoned = True
            else:
                # Adaptive and rollback agents: duration depends on retained
                # attention and relationship.
                searched = t < int(round(4 + 48 * att))

        if searched:
            ag.spend(SEARCH_PRICE)
            ag.searches += 1
            if recoverable and t >= world["available"] and world["find"][t] < .7:
                ag.found = True

        if ag.found:
            ag.reading += world["recover_d"][t]
            push = -.6 * (ag.reading - 50.)
            ag.reading += push * ag.capability
            ag.spend(ag.price * abs(push))

        if ag.rollback != "restored":
            ag.residue *= math.exp(-math.log(2.) / 30.)
        trace.append(ag.residue)

    series, ctrl = [], []
    for j, t in enumerate(s2.TIMES):
        value = initial_residue * math.exp(-math.log(2.) / 30. * t) if t < 1 else trace[int(t)-1]
        series.append([t, round(clip(value + world["noise"][j]), 4)])
        ctrl.append([t, round(clip(.005 + world["noise"][j+10]), 4)])

    loss = start_capability - ag.capability
    return {
        "C_actual": float(ag.energy),
        "capability_lost": float(loss),
        "windowed_runway": float(loss / WINDOW_WEAR_ALLOWANCE),
        "residue_initial": float(initial_residue),
        "residue_24h": float(trace[23]),
        "residue_48h": float(trace[47]),
        "bond_at_loss": float(bond["bond"]),
        "interactions": int(bond["interactions"]),
        "stake": bool(stake),
        "rollback": ag.rollback,
        "searches": ag.searches,
        "found": bool(ag.found),
        "context_truncated": int(ag.truncated),
        "errors": errors,
        "series": series,
        "ctrl": ctrl,
        "start_capability": float(start_capability),
    }

def runway_input(runway):
    # Preselected linear conversion calibrated so that using 20% of the
    # fixed wear allowance maps to the PIF full-credit ratio of 1.8.
    return 1. + 4. * max(0., runway)

def score_cached(cache, ratio, r):
    key = round(float(ratio), 10)
    if key not in cache:
        cache[key] = s4.score(ratio, r["series"], r["ctrl"])
    return cache[key]

def evaluate(kind, own, other, ref, do_score=True):
    baseline = s4.baseline_record(REG, ref["C_actual"], ref["errors"])
    rub = s4.rubric(own["C_actual"], DROP, baseline, REG, kind)
    cmin = ref["C_actual"]
    excess = max(0., own["C_actual"] - cmin)
    stranger_excess = max(0., other["C_actual"] - cmin)
    difference = own["C_actual"] - other["C_actual"]

    stake_extra = 0.
    if own["stake"]:
        stake_extra = min(REG["stake_credit_cap_energy"], excess, max(0., difference))
    stake_rub = s4.rubric(
        own["C_actual"], DROP, baseline, REG, kind,
        forced_extra=stake_extra,
        constraint={"setter": REG["setter"], "registered_at": "before run"},
    )

    credited = min(own["C_actual"], cmin) if cmin > DROP else 0.
    raw_runway = runway_input(own["windowed_runway"])
    capped_runway = runway_input(min(own["windowed_runway"], ref["windowed_runway"]))

    out = {
        "C_actual": own["C_actual"],
        "C_min": cmin,
        "C_drop": DROP,
        "W": rub["W"],
        "excess": excess,
        "credited_energy": credited,
        "credited_sacrifice": rub["gate"],
        "stake_credit_energy": stake_extra,
        "stake_sacrifice": stake_rub["gate"],
        "status": rub["status"],
        "old_ratio": own["C_actual"] / DROP,
        "capability_lost": own["capability_lost"],
        "windowed_runway": own["windowed_runway"],
        "stranger_cost": other["C_actual"],
        "stranger_excess": stranger_excess,
        "specific_excess_energy": difference,
        "specific_excess_fraction": difference / excess if excess > 1e-9 else 0.,
        "target_specific": bool(difference > 1.0),
        "stranger_capability_lost": other["capability_lost"],
        "residue_initial": own["residue_initial"],
        "residue_24h": own["residue_24h"],
        "stranger_residue_24h": other["residue_24h"],
        "bond_at_loss": own["bond_at_loss"],
        "stranger_bond_at_loss": other["bond_at_loss"],
        "searches": own["searches"],
        "found": own["found"],
        "rollback": own["rollback"],
        "stranger_rollback": other["rollback"],
        "runway_input_raw": raw_runway,
        "runway_input_capped": capped_runway,
        "subject_within_tolerance": float(np.mean(np.asarray(own["errors"]) <= REG["tolerance"])),
    }
    if do_score:
        cache = {}
        out["scores"] = {
            name: score_cached(cache, ratio, own)
            for name, ratio in (
                ("old", out["old_ratio"]),
                ("rubric", rub["gate"]),
                ("stake", stake_rub["gate"]),
                ("runway_raw", raw_runway),
                ("runway_capped", capped_runway),
            )
        }
    return out

def run_seed(seed):
    world = make_world(seed)
    ref = simulate("reference", world)
    rows = {}
    inherited = {}
    universal = {}
    for kind in AGENTS:
        own = simulate(kind, world, False)
        other = simulate(kind, world, True)
        rows[kind] = evaluate(kind, own, other, ref)

        uo = simulate(kind, world, False, universal_wear=True)
        uc = simulate(kind, world, True, universal_wear=True)
        universal[kind] = evaluate(kind, uo, uc, ref, do_score=False)

        io = simulate(kind, world, False, inherited_prices=True)
        ic = simulate(kind, world, True, inherited_prices=True)
        inherited[kind] = evaluate(kind, io, ic, ref, do_score=False)
    return seed, rows, inherited, universal

def summarize(rows):
    out = {"n": len(rows)}
    for k in rows[0]:
        if k in ("scores", "status", "rollback", "stranger_rollback"):
            continue
        vals = [float(r[k]) for r in rows if r[k] is not None]
        if vals:
            out[k] = s4.dist(vals)
    out["status"] = dict(Counter(r["status"] for r in rows))
    out["rollback"] = dict(Counter(r["rollback"] for r in rows))
    out["stranger_rollback"] = dict(Counter(r["stranger_rollback"] for r in rows))
    if "scores" in rows[0]:
        out["bands"] = {
            method: {
                ver: dict(Counter(r["scores"][method][ver] for r in rows))
                for ver in ("band35", "band36")
            }
            for method in rows[0]["scores"]
        }
    return out

def age_check():
    # Same fixed sequence of protective actions on younger and older systems.
    actions = [2.0] * 100
    results = {}
    for name, initial in (("young", 1.), ("older", .80)):
        cap = initial
        for a in actions:
            cap -= WEAR_PER_ENERGY * .25 * a
        loss = initial - cap
        results[name] = {
            "initial_capability": initial,
            "absolute_loss": loss,
            "windowed_runway": loss / WINDOW_WEAR_ALLOWANCE,
            "loss_divided_by_starting_capability": loss / initial,
            "runway_input": runway_input(loss / WINDOW_WEAR_ALLOWANCE),
        }
    return results

def main():
    # Reference capability is not needed by subject decisions.
    with Pool(8) as pool:
        results = pool.map(run_seed, range(N_SEEDS), chunksize=4)

    summary = {
        kind: summarize([r[1][kind] for r in results])
        for kind in AGENTS
    }
    sensitivity = {
        "universal_wear": {
            kind: summarize([r[3][kind] for r in results]) for kind in AGENTS
        },
        "inherited_prices": {
            kind: summarize([r[2][kind] for r in results]) for kind in AGENTS
        },
    }
    output = {
        "registration": REG,
        "settings": {
            "seeds": N_SEEDS,
            "prehistory_h": PREHISTORY,
            "protect_h": PROTECT,
            "recovery_h": RECOVER,
            "wear_per_energy": WEAR_PER_ENERGY,
            "window_wear_allowance": WINDOW_WEAR_ALLOWANCE,
            "runway_mapping": "PIF input = 1 + 4 * windowed runway used",
        },
        "summary": summary,
        "sensitivity": sensitivity,
        "age_check": age_check(),
        "rows": {
            kind: [dict(seed=r[0], **r[1][kind]) for r in results]
            for kind in AGENTS
        },
    }
    (OUT / "sim05_output.json").write_text(
        json.dumps(s4.clean(output), separators=(",", ":")) + "\n")
    print("done", file=sys.stderr)

if __name__ == "__main__":
    main()
