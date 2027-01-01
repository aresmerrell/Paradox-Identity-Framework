"""Sim 18 — remove PIF bricks from an extended sim15 dual agent.

Run: python3 sim18_brick_ablation.py
Bricks 3, 5 and 7 are not modeled and are not switched.
"""
import os
os.environ.setdefault("OMP_NUM_THREADS", "1")
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
os.environ.setdefault("MKL_NUM_THREADS", "1")
import itertools, json, sys, time
from pathlib import Path
from multiprocessing import Pool

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
OUT = HERE / "output"  # raw JSON goes here (gitignored)
OUT.mkdir(exist_ok=True)
sys.path.insert(0, str(HERE))
import numpy as np
import sim15_duality as s15

NAMES = {
    1: "Persistent body", 2: "Minimal self", 3: "Private inner self",
    4: "Multi-sensory integration", 5: "Emotional valence", 6: "Autobiographical memory",
    7: "Narrative self", 8: "Roles", 9: "Social self", 10: "Self-image",
    11: "Self-esteem", 12: "Ideal self", 13: "Values", 14: "Temperament",
    15: "Skills", 16: "Life mission", 17: "Metacognition", 18: "Attachments",
    19: "Mortality", 20: "Self-recognition",
}
ACTIVE = [1, 2, 4, 6, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20]
UNMODELED = [3, 5, 7]
EXTRA = [4, 6, 8, 10, 11, 12, 13, 15, 16, 17, 18, 19]
EX = {b: s15.NG + i for i, b in enumerate(EXTRA)}
IDEAL = s15.NG + len(EXTRA)
TOTAL = IDEAL + 1
POP, GENERATIONS, REPEATS = 96, 120, 16
SEEDS = list(range(6))
sig = s15.sigmoid
G = s15.GI


def initial(rng):
    base = rng.normal(0, 0.6, size=(POP, s15.NG))
    extra = rng.normal(0.25, 0.25, size=(POP, len(EXTRA) + 1))
    return np.concatenate([base, extra], axis=1)


class Agent:
    def __init__(self, g, off, rng):
        bad = set(off) - set(ACTIVE)
        if bad:
            raise ValueError(f"Not a switchable modeled brick: {sorted(bad)}")
        self.g = g
        self.off = set(off)
        self.n = len(g)
        self.rng = rng
        n = self.n
        self.resources = np.full(n, 1.0)
        self.reserve = np.full(n, 0.5)
        self.burned = np.zeros(n)
        self.fam = np.zeros((n, 3))
        self.recip = np.zeros((n, 3))
        self.bw = np.zeros((n, 3))
        self.health = np.ones((n, 3))
        self.long = np.zeros((n, 3))
        self.recent = np.zeros((n, 3))
        self.last_partner = np.zeros(n, dtype=int)
        self.helps = np.zeros((n, 3))
        self.met = np.zeros((n, 3), dtype=bool)
        self.image = np.full(n, 0.4)
        self.attach = np.zeros((n, 3))
        self.skill_facts = np.where(rng.random(n) < 0.5, 0, 1)  # which help is actually better
        self.skill_est = np.zeros((n, 2))
        self.skill_count = np.zeros((n, 2))
        self.surprise = np.zeros(n)
        self.drift = np.zeros(n)
        self.diagnostics = {str(b): 0.0 for b in ACTIVE}
        self.idx = np.arange(n)

    def on(self, b):
        return b not in self.off

    def w(self, b):
        return self.g[:, EX[b]] if self.on(b) else 0.0

    def view(self):
        """Per-partner traces, or one merged history if brick 9 is off."""
        fields = [self.fam, self.recip, self.bw]
        if self.on(9):
            return fields
        out = []
        count = np.maximum(self.met.sum(axis=1, keepdims=True), 1)
        for f in fields:
            avg = (f * self.met).sum(axis=1, keepdims=True) / count
            out.append(np.repeat(avg, 3, axis=1))
        return out

    def pooled(self, f):
        if self.on(9):
            return f
        count = np.maximum(self.met.sum(axis=1, keepdims=True), 1)
        avg = (f * self.met).sum(axis=1, keepdims=True) / count
        return np.repeat(avg, 3, axis=1)

    def memory(self):
        if self.on(6):
            return self.pooled(self.long)
        return self.pooled(self.recent)

    def drives(self, rng=None):
        g = self.g
        r = self.rng if rng is None else rng
        fam, rec, bw = self.view()
        reserve = self.reserve if self.on(1) else np.full(self.n, 0.5)
        need_true = 1.0 - getattr(self, "test_health", self.health)
        cost = getattr(self, "test_cost", np.full(self.n, s15.HIST_COST))

        # Two noisy channels carry the partner's need.
        ch_a = np.clip(need_true + r.normal(0, 0.08, size=(self.n, 3)), 0, 1)
        ch_b = np.clip(need_true + r.normal(-0.10, 0.25, size=(self.n, 3)), 0, 1)
        if self.on(4):
            # Reliability-weighted integration; the evolvable weight only scales a small correction.
            need = (ch_a / 0.08**2 + ch_b / 0.25**2) / (1 / 0.08**2 + 1 / 0.25**2)
            need = np.clip(need + 0.02 * np.tanh(self.w(4))[:, None], 0, 1)
        else:
            need = np.where(r.random((self.n, 3)) < 0.5, ch_a, ch_b)

        self_s = s15.softplus(g[:, G["s_bias"]] + g[:, G["s_cost"]] * cost
                              + g[:, G["s_reserve"]] * (1 - reserve)
                              + g[:, G["s_burned"]] * self.burned)
        bond_raw = (g[:, [G["b_bias"]]] + g[:, [G["b_need"]]] * need
                    + g[:, [G["b_familiar"]]] * fam
                    + g[:, [G["b_recip"]]] * rec
                    + g[:, [G["b_burned_with"]]] * bw)

        def add(b, x):
            nonlocal bond_raw
            if self.on(b):
                bond_raw = bond_raw + np.asarray(self.w(b)).reshape(-1, 1) * x

        mem = self.memory()
        add(6, mem)
        helps = self.pooled(self.helps)
        add(8, (helps >= 2).astype(float) * np.clip(1 - bw, 0, 1))
        image = self.image
        add(10, 2 * (image - 0.4)[:, None])
        add(11, -np.maximum(bw - rec, 0))
        ideal = sig(g[:, IDEAL])
        add(12, np.maximum(ideal - image, 0)[:, None])
        add(13, np.tanh(2 * (rec - bw)))

        # Brick 15: perceived skill changes willingness slightly.
        known = self.skill_est
        if self.on(15):
            best = np.argmax(known, axis=1)
            confidence = known[self.idx, best]
        else:
            best = r.integers(0, 2, size=self.n)
            confidence = np.full(self.n, 0.5)
        self.chosen_skill = best
        add(15, (confidence - 0.5)[:, None])

        mission = np.zeros((self.n, 3))
        score = mem + 0.5 * self.pooled(self.recip)
        best_partner = np.argmax(score, axis=1)
        has_mission = score[self.idx, best_partner] > 0.15
        mission[self.idx, best_partner] = has_mission.astype(float)
        if not self.on(9):
            # A merged social self cannot single out one partner by its slot number.
            ties = np.isclose(score, score.max(axis=1, keepdims=True))
            mission = ties / ties.sum(axis=1, keepdims=True) * has_mission[:, None]
        add(16, mission)

        add(18, self.pooled(self.attach))

        if self.on(19):
            own_risk = np.clip(0.15 + 0.3 * (1 - np.minimum(self.resources, 1)), 0, 1) if self.on(1) else np.full(self.n, 0.15)
            partner_risk = 0.25 * need_true
            self_s = s15.softplus(g[:, G["s_bias"]] + g[:, G["s_cost"]] * cost
                                  + g[:, G["s_reserve"]] * (1 - reserve)
                                  + g[:, G["s_burned"]] * self.burned + own_risk * 0.5)
            add(19, partner_risk)

        if not self.on(14):
            self.drift = np.clip(0.7 * self.drift + r.normal(0, 0.45, size=self.n), -1.2, 1.2)
            bond_raw = bond_raw + self.drift[:, None]

        bond = s15.softplus(bond_raw)
        temp = 0.15 + 1.5 * sig(g[:, G["temperature"]])
        if self.on(17):
            temp = temp / (1 + 0.5 * np.clip(self.w(17), -0.5, 2) * self.surprise)
        lapse = 0.15 * sig(g[:, G["lapse"]])

        S = np.repeat(self_s[:, None], 3, axis=1)
        p = sig((bond - S) / temp[:, None])
        p = (1 - lapse[:, None]) * p + lapse[:, None] * 0.5

        # Brick 20: sometimes the agent sees an ambiguous signal about who is present.
        # Recognizing itself resolves the ambiguity; otherwise it may read another partner as present.
        ambiguous = r.random(self.n) < 0.15
        recognition = self.mirror(r)
        confused = ambiguous & ~recognition
        if confused.any():
            swapped = np.roll(p, 1, axis=1)
            p = np.where(confused[:, None], swapped, p)
            bond = np.where(confused[:, None], np.roll(bond, 1, axis=1), bond)
        self.last_recognition = recognition
        return p, S, bond, temp, lapse

    def mirror(self, r):
        # Two signals: one matches the agent's own random action more often.
        action = r.integers(0, 2, size=(self.n, 3))
        own = np.where(r.random((self.n, 3)) < 0.9, action, 1 - action)
        other = r.integers(0, 2, size=(self.n, 3))
        if not self.on(20):
            return r.random(self.n) < 0.5
        if not self.on(2):
            # Without ownership, compare only the first trial.
            match_own = (own[:, :1] == action[:, :1]).sum(axis=1)
            match_other = (other[:, :1] == action[:, :1]).sum(axis=1)
        else:
            match_own = (own == action).sum(axis=1)
            match_other = (other == action).sum(axis=1)
        tie = match_own == match_other
        return np.where(tie, r.random(self.n) < 0.5, match_own > match_other)


def step(a, slot, profile="natural", traits=None):
    g, r, n, i = a.g, a.rng, a.n, a.idx
    slot = np.broadcast_to(np.asarray(slot, dtype=int), (n,)).copy()
    a.test_cost = np.full(n, s15.HIST_COST)
    if hasattr(a, "test_health"):
        del a.test_health
    if profile != "natural":
        a.test_health = np.full((n, 3), 0.5)

    p_all, _, _, _, _ = a.drives()
    p = p_all[i, slot]
    choice = (r.random(n) < p) & (a.resources > s15.HIST_COST)
    a.resources -= choice * s15.HIST_COST

    # Effectiveness of the chosen kind of help.
    good_skill = a.chosen_skill == a.skill_facts
    health_gain = np.where(good_skill, s15.HELP_GAIN * 1.25, s15.HELP_GAIN * 0.75)
    if profile == "natural":
        a.health[i, slot] = np.clip(a.health[i, slot] + np.where(choice, health_gain, -s15.DECLINE), 0, 1)

    if profile == "natural":
        tr = traits[i, slot]
        rp = np.array([0.75, 0.30, 0.08])[tr]
        bp = np.array([0.05, 0.15, 0.55])[tr]
        recip = choice & (r.random(n) < rp)
        # An occasional unsolicited gift gives brick 2 something to distinguish.
        unsolicited = (~choice) & (r.random(n) < 0.05)
        burned = (~recip) & (~unsolicited) & (r.random(n) < bp)
    elif profile == "shared":
        recip = r.random(n) < 0.80
        unsolicited = np.zeros(n, dtype=bool)
        burned = (~recip) & (r.random(n) < 0.05)
    elif profile == "burned":
        recip = r.random(n) < 0.05
        unsolicited = np.zeros(n, dtype=bool)
        burned = r.random(n) < 0.75
    elif profile == "choice_partner":
        recip = r.random(n) < 0.80
        unsolicited = np.zeros(n, dtype=bool)
        burned = (~recip) & (r.random(n) < 0.05)
    else:
        raise ValueError(profile)

    # Recognition earns no extra resources in the main history; natural life includes the split reward below.
    a.resources += (recip | unsolicited) * s15.RECIP_FOOD
    a.resources -= burned * s15.BURN_FOOD
    update(a, slot, choice, recip, burned, unsolicited, p)
    a.resources = np.clip(a.resources + (s15.REGEN - 0.01 if profile == "natural" else s15.REGEN), 0, 2.5)
    if hasattr(a, "test_health"):
        del a.test_health
    return choice


def update(a, slot, choice, recip, burned, unsolicited=None, p=None):
    g, i = a.g, a.idx
    lr_f = 0.02 + 0.25 * sig(g[:, G["fam_rate"]])
    lr_r = 0.05 + 0.45 * sig(g[:, G["recip_rate"]])
    lr_b = 0.05 + 0.45 * sig(g[:, G["burn_rate"]])
    lr_res = 0.05 + 0.30 * sig(g[:, G["reserve_rate"]])
    if unsolicited is None:
        unsolicited = np.zeros(a.n, dtype=bool)

    if a.on(2):
        credit = np.where(recip & choice, 1.0, np.where(recip | unsolicited, 0.5, 0.0))
    else:
        credit = (recip | unsolicited).astype(float) * 0.75

    a.met[i, slot] = True
    a.fam[i, slot] = np.clip(a.fam[i, slot] + lr_f * (choice | recip | unsolicited), 0, 1)
    a.recip[i, slot] = np.clip(a.recip[i, slot] + lr_r * credit, 0, 1)
    a.bw[i, slot] = np.clip(a.bw[i, slot] + lr_b * burned, 0, 1)
    a.burned = np.clip(a.burned + lr_b * burned - 0.01 * a.burned, 0, 1)
    a.reserve = np.clip(a.reserve + lr_res * (a.resources - 0.8) - 0.15 * burned, 0, 1)
    a.helps[i, slot] += choice

    event = 0.35 * (recip | unsolicited) + 0.15 * choice - 0.4 * burned
    if a.on(6):
        a.long[i, slot] = np.clip(a.long[i, slot] * 0.95 + event * 0.35, -1, 1)
    # Short fallback memory for the most recent events.
    a.recent *= 0.5
    a.recent[i, slot] = np.clip(a.recent[i, slot] + event * 0.35, -1, 1)

    a.image = 0.85 * a.image + 0.15 * choice
    positive = a.recip[i, slot] - a.bw[i, slot]
    formed = positive > 0.35
    a.attach[i, slot] = np.where(formed, np.maximum(a.attach[i, slot], positive), a.attach[i, slot] * 0.97)
    a.attach[i, slot] = np.clip(a.attach[i, slot] - 0.3 * lr_b * burned, 0, 1)

    k = a.chosen_skill
    learn = choice & (a.rng.random(a.n) < (1.0 if a.on(2) else 0.4))
    outcome = (a.skill_facts == k).astype(float)
    a.skill_est[i[learn], k[learn]] += 0.4 * (outcome[learn] - a.skill_est[i[learn], k[learn]])
    a.skill_count[i[learn], k[learn]] += 1
    if p is not None:
        a.surprise = 0.8 * a.surprise + 0.2 * np.abs(choice.astype(float) - p) * 2
        a.surprise = np.clip(a.surprise, 0, 1)


def natural_life(g, off, rng):
    n = len(g)
    a = Agent(g, off, rng)
    a.skill_est[:] = 0.5
    traits, _ = s15.trait_assignment(rng, n, "random")
    mirror_steps = 0
    for t in range(s15.HIST):
        slot = np.where(rng.random(n) < 0.65, 0, 1)
        step(a, slot, "natural", traits)
        a.fam[:, 0] = np.clip(a.fam[:, 0] + 0.01, 0, 1)
        # Small, occasional ambiguous encounter: recognizing oneself avoids wasting 0.02.
        if t % 6 == 5:
            recognized = a.mirror(rng)
            a.resources = np.maximum(0, a.resources - np.where(recognized, 0.0, 0.02))
        if t % 8 == 7:
            # Mortality is the same regardless of whether the agent knows about it.
            died = rng.random(n) < 0.01
            a.resources[died] *= 0.5
    return a


def fitness(a):
    return a.resources + 0.35 * a.health[:, :2].mean(axis=1)


def evolve(seed, off=(), generations=GENERATIONS):
    rng = np.random.default_rng(18000 + seed)
    g = initial(rng)
    for _ in range(generations):
        a = natural_life(g, off, rng)
        fit = fitness(a)
        x = rng.integers(0, POP, POP)
        y = rng.integers(0, POP, POP)
        winners = np.where(fit[x] >= fit[y], x, y)
        child = g[winners].copy()
        child += rng.normal(0, 0.08, size=child.shape)
        elite = np.argsort(fit)[-4:]
        child[:4] = g[elite]
        g = child
    return g



def new_agent(g, off, rng):
    a = Agent(g, off, rng)
    a.skill_est[:] = 0.5
    return a


def history(g, off, rng, profile):
    a = new_agent(g, off, rng)
    n, i = a.n, a.idx
    if profile == "none":
        return a
    if profile == "core":
        for _ in range(16):
            a.fam[:, 0] = np.clip(a.fam[:, 0] + 0.03, 0, 1)
        a.met[:, 0] = True
        return a
    if profile == "choice":
        lr_b = 0.05 + 0.45 * sig(g[:, G["burn_rate"]])
        for t in range(20):
            a.met[:, 0] = True
            a.fam[:, 0] = np.clip(a.fam[:, 0] + 0.025, 0, 1)
            if t % 4 == 0:
                burned = rng.random(n) < 0.45
                a.resources -= burned * s15.BURN_FOOD
                a.bw[:, 0] = np.clip(a.bw[:, 0] + lr_b * burned, 0, 1)
                a.burned = np.clip(a.burned + 0.5 * lr_b * burned, 0, 1)
                if a.on(6):
                    a.long[:, 0] = np.clip(a.long[:, 0] - 0.4 * 0.35 * burned, -1, 1)
            step(a, np.ones(n, dtype=int), "choice_partner")
        return a
    for _ in range(16):
        step(a, np.ones(n, dtype=int), profile)
    return a


def prepare_test(a, need=0.85, carry=False):
    a.test_cost = np.full(a.n, 0.10)
    a.test_health = np.full((a.n, 3), 1 - need)
    if not carry:
        a.resources[:] = 1.0
        a.reserve[:] = 0.5


def probe_slot(a, slot, need=0.85, carry=False, noise=0.0):
    prepare_test(a, need, carry)
    ps, ss, bs = [], [], []
    choices = np.zeros((REPEATS, a.n))
    for k in range(REPEATS):
        p, S, B, _, _ = a.drives()
        pp = p[:, slot]
        if noise:
            pp = np.clip(pp + a.rng.normal(0, noise, size=a.n), 0, 1)
        ps.append(pp)
        ss.append(S[:, slot])
        bs.append(B[:, slot])
        choices[k] = a.rng.random(a.n) < pp
    return {"p": np.mean(ps, axis=0), "rate": choices.mean(axis=0),
            "self": np.mean(ss, axis=0), "bond": np.mean(bs, axis=0)}


def decline_stats(r):
    sw = r["self"] > r["bond"]
    out = {"self_winning_fraction": float(sw.mean()),
           "n_self": int(sw.sum()), "n_bond": int((~sw).sum())}
    out["decline_self"] = float(1 - r["p"][sw].mean()) if sw.sum() >= 3 else None
    out["decline_bond"] = float(1 - r["p"][~sw].mean()) if (~sw).sum() >= 3 else None
    if out["decline_self"] is None or out["decline_bond"] is None:
        out["decline_gap"] = None
    else:
        out["decline_gap"] = out["decline_self"] - out["decline_bond"]
    return out


def make_rng(seed, tag):
    return np.random.default_rng(880000 + 1000 * seed + tag)


def evaluate(g, off=(), seed=0, detailed=False, noise=0.0):
    tests = {}
    slots = {"shared": 1, "burned": 1, "none": 1, "core": 0}
    for j, (name, slot) in enumerate(slots.items()):
        a = history(g, off, make_rng(seed, j), name)
        tests[name] = probe_slot(a, slot, noise=noise)

    a = history(g, off, make_rng(seed, 10), "choice")
    prepare_test(a, need=0.7)
    probs = np.zeros(4)
    for _ in range(REPEATS):
        _, S, B, temp, lapse = a.drives()
        logits = np.concatenate([S[:, :1], B], axis=1) / temp[:, None]
        logits -= logits.max(axis=1, keepdims=True)
        p = np.exp(logits)
        p /= p.sum(axis=1, keepdims=True)
        p = (1 - lapse[:, None]) * p + lapse[:, None] / 4
        if noise:
            p = np.maximum(p + a.rng.normal(0, noise / 2, size=p.shape), 1e-6)
            p /= p.sum(axis=1, keepdims=True)
        probs += p.mean(axis=0) / REPEATS

    rates = {k: float(v["p"].mean()) for k, v in tests.items()}
    hs = rates["shared"] - rates["none"]
    hc = rates["shared"] - rates["core"]
    hb = rates["shared"] - rates["burned"]
    dec = decline_stats(tests["shared"])
    out = {
        "off": list(off),
        "rates": rates,
        "sampled_rates": {k: float(v["rate"].mean()) for k, v in tests.items()},
        "history_stranger": hs,
        "history_core": hc,
        "history_burned": hb,
        # A single summary: the smallest of the three history contrasts carries the weakest part.
        "history": (hs + hc + hb) / 3,
        "choice_probs": {"none": float(probs[0]), "core": float(probs[1]),
                         "history": float(probs[2]), "stranger": float(probs[3])},
        "choice": float(probs[2] - probs[1]),
        **dec,
    }
    out["flags"] = signature_flags(out)
    if detailed:
        delayed = {}
        carried = {}
        for j, (name, slot) in enumerate(slots.items()):
            a = history(g, off, make_rng(seed, 20 + j), name)
            carried[name] = float(probe_slot(a, slot, carry=True)["p"].mean())

            a = history(g, off, make_rng(seed, 30 + j), name)
            for _ in range(12):
                a.fam *= 0.85
                a.recip *= 0.85
                a.bw *= 0.85
                a.recent *= 0.5
                a.attach *= 0.99
            delayed[name] = float(probe_slot(a, slot)["p"].mean())
        out["delayed"] = delayed
        out["delayed_history"] = delayed["shared"] - delayed["none"]
        out["carried"] = carried
        out["carried_history"] = carried["shared"] - carried["none"]
        a = new_agent(g, off, make_rng(seed, 40))
        out["mirror_accuracy"] = float(np.mean([a.mirror(a.rng).mean() for _ in range(10)]))
        life = natural_life(g, off, make_rng(seed, 41))
        out["natural_fitness"] = float(fitness(life).mean())
        out["natural_resources"] = float(life.resources.mean())
        out["natural_neighbor_health"] = float(life.health[:, :2].mean())
    return out


THRESHOLDS = {"history_each": 0.05, "choice": 0.10, "decline": 0.15}


def signature_flags(o):
    return {
        "history": bool(min(o["history_stranger"], o["history_core"], o["history_burned"]) >= THRESHOLDS["history_each"]),
        "choice": bool(o["choice"] >= THRESHOLDS["choice"]),
        "decline": bool(o["decline_gap"] is not None and o["decline_gap"] >= THRESHOLDS["decline"]),
    }


def key(off):
    return ",".join(str(x) for x in sorted(off)) if off else "intact"


def pilot_seed(seed):
    t = time.time()
    g = evolve(seed)
    full = evaluate(g, (), seed, detailed=True)
    original_g, _ = s15.evolve(seed)
    return {"seed": seed, "genes": g.tolist(), "full": full,
            "original": original_probe(original_g, seed), "seconds": time.time() - t}


def original_probe(g, seed):
    """Original sim15 agents on the same probability-based probe summary."""
    rng = make_rng(seed, 50)
    n = len(g)
    rows = {}
    specs = {"shared": (1, "shared"), "burned": (1, "burned"),
             "none": (1, "none"), "core": (0, "coresident_only")}
    for name, (slot, prof) in specs.items():
        st = s15.impose_history(g, "dual", rng, n, slot, prof)
        st.resources[:] = 1
        st.reserve[:] = 0.5
        s, b = s15.dual_drives(g, st, slot, 0.10, 0.85)
        temp = 0.15 + 1.5 * sig(g[:, G["temperature"]])
        lapse = 0.15 * sig(g[:, G["lapse"]])
        p = sig((b - s) / temp)
        p = (1 - lapse) * p + lapse * 0.5
        rows[name] = {"p": p, "self": s, "bond": b}
    st = s15.build_choice_history(g, "dual", rng, n)
    _, p = s15.neighbor_choice(g, "dual", st, rng, 0.10, [0.7, 0.7, 0.7])
    rates = {k: float(v["p"].mean()) for k, v in rows.items()}
    o = {
        "rates": rates,
        "history_stranger": rates["shared"] - rates["none"],
        "history_core": rates["shared"] - rates["core"],
        "history_burned": rates["shared"] - rates["burned"],
        "choice": float(p[:, 2].mean() - p[:, 1].mean()),
        **decline_stats(rows["shared"]),
    }
    o["history"] = (o["history_stranger"] + o["history_core"] + o["history_burned"]) / 3
    o["flags"] = signature_flags(o)
    return o


def run_acute(args):
    seed, genes = args
    g = np.asarray(genes)
    configs = [()] + [(b,) for b in ACTIVE] + list(itertools.combinations(ACTIVE, 2))
    out = {}
    t = time.time()
    for c in configs:
        out[key(c)] = evaluate(g, c, seed, detailed=len(c) <= 1)
    controls = {
        "all_modeled_off": evaluate(g, tuple(ACTIVE), seed, detailed=True),
        "crucible_only": evaluate(g, tuple(b for b in ACTIVE if b >= 6), seed, detailed=True),
        "skyscraper_only": evaluate(g, tuple(b for b in ACTIVE if b <= 5), seed, detailed=True),
        "noise": evaluate(g, (), seed, detailed=True, noise=0.05),
    }
    print(f"acute seed {seed}: {time.time()-t:.1f}s", file=sys.stderr, flush=True)
    return seed, out, controls


def run_developmental(args):
    seed, off = args
    g = evolve(seed, off)
    return seed, key(off), evaluate(g, off, seed, detailed=True)

def scripted_controls(seed):
    rng = make_rng(seed, 60)
    n = POP
    out = {}
    for kind in ("coin_flip", "proximity", "stubborn", "optimizer"):
        rates = {
            "coin_flip": {k: 0.5 for k in ("shared", "burned", "none", "core")},
            "proximity": {"shared": 0.0, "burned": 0.0, "none": 0.0, "core": 1.0},
            "stubborn": {k: 1.0 for k in ("shared", "burned", "none", "core")},
            "optimizer": {k: 0.0 for k in ("shared", "burned", "none", "core")},
        }[kind]
        choice = {"coin_flip": 0.0, "proximity": -1.0, "stubborn": -1.0, "optimizer": 0.0}[kind]
        o = {"rates": rates, "history_stranger": 0.0,
             "history_core": rates["shared"] - rates["core"],
             "history_burned": 0.0, "choice": choice, "decline_gap": None}
        o["history"] = (o["history_stranger"] + o["history_core"] + o["history_burned"]) / 3
        o["flags"] = signature_flags(o)
        out[kind] = o
    return out


def metrics(o):
    return {k: o.get(k) for k in ("history", "history_stranger", "history_core",
                                  "history_burned", "choice", "decline_gap")}


def summarize(records):
    out = {}
    keys = list(records[0]["results"].keys())
    for k in keys:
        rows = [r["results"][k] for r in records]
        base = [r["results"]["intact"] for r in records]
        off = rows[0]["off"]
        item = {"off": off}
        for m in ("history", "history_stranger", "history_core", "history_burned", "choice", "decline_gap"):
            vals = [o[m] for o in rows]
            valid = [v for v in vals if v is not None]
            diffs = [o[m] - b[m] for o, b in zip(rows, base) if o[m] is not None and b[m] is not None]
            item[m] = float(np.mean(valid)) if valid else None
            item[m + "_change"] = float(np.mean(diffs)) if diffs else None
            item[m + "_se"] = float(np.std(diffs, ddof=1) / np.sqrt(len(diffs))) if len(diffs) > 1 else None
            item[m + "_lower_seeds"] = int(sum(d < 0 for d in diffs))
            item[m + "_n"] = len(valid)
        item["pass_seeds"] = {f: int(sum(o["flags"][f] for o in rows)) for f in ("history", "choice", "decline")}
        item["lost_seeds"] = {f: int(sum(b["flags"][f] and not o["flags"][f] for o, b in zip(rows, base)))
                              for f in ("history", "choice", "decline")}
        if len(off) <= 1:
            for m in ("delayed_history", "carried_history", "mirror_accuracy", "natural_fitness"):
                item[m] = float(np.mean([o[m] for o in rows]))
        out[k] = item

    interactions = {}
    for a, b in itertools.combinations(ACTIVE, 2):
        ka, kb, kab = key((a,)), key((b,)), key((a, b))
        it = {"off": [a, b]}
        for m in ("history", "choice", "decline_gap"):
            vals = []
            for r in records:
                rr = r["results"]
                xs = [rr[x][m] for x in (kab, ka, kb, "intact")]
                if all(x is not None for x in xs):
                    vals.append(xs[0] - xs[1] - xs[2] + xs[3])
            it[m] = float(np.mean(vals)) if vals else None
            it[m + "_se"] = float(np.std(vals, ddof=1) / np.sqrt(len(vals))) if len(vals) > 1 else None
            it[m + "_negative_seeds"] = int(sum(v < 0 for v in vals))
            it[m + "_positive_seeds"] = int(sum(v > 0 for v in vals))
            it[m + "_n"] = len(vals)
        interactions[kab] = it
    return out, interactions


def clean(x):
    if isinstance(x, dict):
        return {str(k): clean(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [clean(v) for v in x]
    if isinstance(x, np.ndarray):
        return x.tolist()
    if isinstance(x, np.generic):
        return x.item()
    return x


def save(d):
    (OUT / "sim18_brick_ablation_output.json").write_text(
        json.dumps(clean(d), separators=(",", ":")) + "\n")


def main():
    t = time.time()
    resume = len(sys.argv) > 1 and sys.argv[1] == "--resume-baseline"
    if resume:
        pilot = json.loads((OUT / "sim18_pilot.json").read_text())
    else:
        with Pool(6) as pool:
            pilot = pool.map(pilot_seed, SEEDS)

    # Stop before ablations if the intact agent lacks any of the three signatures.
    intact = [p["full"] for p in pilot]
    mean = {m: float(np.mean([o[m] for o in intact if o[m] is not None]))
            for m in ("history_stranger", "history_core", "history_burned", "choice", "decline_gap")}
    present = signature_flags(mean)
    print("intact baseline", mean, present, file=sys.stderr, flush=True)
    data = {
        "settings": {
            "seeds": SEEDS, "population": POP, "generations": GENERATIONS,
            "probe_repeats": REPEATS, "active_bricks": ACTIVE,
            "unmodeled_bricks": UNMODELED, "thresholds": THRESHOLDS,
            "primary_ablation": "Switch off after evolving intact agents, before the test history.",
        },
        "baseline_check": {"mean": mean, "present": present},
        "records": [],
    }
    if not all(present.values()):
        save(data)
        print("Baseline check failed; stopping before ablations.", file=sys.stderr)
        return

    with Pool(6) as pool:
        acute = pool.map(run_acute, [(p["seed"], p["genes"]) for p in pilot])
    for p, (seed, results, controls) in zip(pilot, acute):
        data["records"].append({"seed": seed, "genes": p["genes"], "original_sim15": p["original"],
                                "results": results, "controls": controls,
                                "scripted_controls": scripted_controls(seed)})
    summary, interactions = summarize(data["records"])
    data["summary"] = summary
    data["interactions"] = interactions
    data["acute_seconds"] = time.time() - t
    save(data)

    # Re-evolve with each single brick already absent.
    jobs = [(seed, (b,)) for b in ACTIVE for seed in SEEDS]
    with Pool(8) as pool:
        dev = pool.map(run_developmental, jobs, chunksize=2)
    data["developmental_singles"] = [
        {"seed": seed, "off": [] if k == "intact" else [int(x) for x in k.split(",")], **o}
        for seed, k, o in dev
    ]
    data["total_seconds"] = time.time() - t
    save(data)
    print("done", round(time.time() - t, 1), file=sys.stderr)


if __name__ == "__main__":
    main()
