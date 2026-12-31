#!/usr/bin/env python3
"""Sim 20: emergent norms from meaningless marks, teaching, and costly enforcement.

Marks have no built-in meaning. Rule content is learned.
"""
import hashlib
import json
import math
from multiprocessing import Pool
from pathlib import Path

import numpy as np

OUT = Path(__file__).resolve().parent / "output"  # raw JSON goes here (gitignored)
OUT.mkdir(exist_ok=True)

N = 96
HH = 12
HH_SIZE = 8
STEPS = 3600
SEEDS = [11, 22, 33, 44, 55, 66]
MARKS = 4
ACTIONS = ["nothing", "share", "help", "steal", "harm"]
A = len(ACTIONS)
NOTHING, SHARE, HELP, STEAL, HARM = range(A)
CONDS = ["full", "no_teaching", "no_punishment", "cheap_signals", "no_marks"]

LIFE = 900
ADULT = 80
METAB = 0.004
SHARE_COST, SHARE_GAIN = 0.07, 0.11
HELP_COST, HELP_GAIN = 0.045, 0.10
STEAL_GAIN, STEAL_LOSS = 0.09, 0.12
HARM_COST, HARM_LOSS = 0.015, 0.10
PUNISH_COST, PUNISH_HIT = 0.012, 0.035
SIGNAL_COST = 0.0
COPY_ERR = 0.08
IMMIGRANT_EVERY = 180
MAX_OBS = 3


def sigmoid(x):
    x = float(x)
    if x >= 0:
        z = math.exp(-x) if x < 40 else 0.0
        return 1.0 / (1.0 + z)
    z = math.exp(x) if x > -40 else 0.0
    return z / (1.0 + z)


def softmax(x, axis=-1):
    vals = [float(v) for v in x]
    m = max(vals)
    e = [math.exp(v - m) for v in vals]
    s = sum(e)
    return np.array([v / s for v in e])


class World:
    def __init__(self, cond, seed):
        self.cond = cond
        self.rng = np.random.default_rng(seed)
        self.seed = seed
        self.teaching = cond == "full" or cond == "no_punishment"
        self.individual_marks = cond in ("no_teaching", "cheap_signals")
        self.punish_on = cond in ("full", "no_teaching")
        self.marks_on = cond != "no_marks"
        self.cheap = cond == "cheap_signals"
        # cheap signals: marks can be emitted and seen, but cannot trigger punishment
        if self.cheap:
            self.punish_on = False
            self.teaching = False

        self.alive = np.ones(N, dtype=bool)
        self.energy = self.rng.uniform(0.55, 0.85, N)
        self.health = np.ones(N)
        self.age = self.rng.integers(0, LIFE // 2, N)
        self.hh = np.repeat(np.arange(HH), HH_SIZE)
        # lineages: kin pairs inside households, plus mixing
        self.lineage = np.zeros(N, dtype=int)
        lid = 0
        for h in range(HH):
            members = np.where(self.hh == h)[0]
            for k in range(0, HH_SIZE, 2):
                self.lineage[members[k]] = lid
                self.lineage[members[k + 1]] = lid
                lid += 1
        self.next_lineage = lid
        self.immigrant_until = np.full(N, -1)
        self.birth_step = np.zeros(N, dtype=int)

        # genes: action biases, relation biases, punish willingness, learning rates
        self.gene = self.rng.normal(0, 0.4, (N, 5 + 5 * 3 + 3))
        # layout:
        # 0:5 action bias
        # 5:20 relation bias for kin, household nonkin, stranger (5 each)
        # 20 punish willingness
        # 21 learn rate
        # 22 conformity

        # cultural tables, initially meaningless
        self.emit = self.rng.normal(0, 0.3, (N, A, MARKS))
        self.react = self.rng.normal(0, 0.3, (N, MARKS))
        self.punish_expect = np.zeros((N, A))
        self.partner_mark_bias = self.rng.normal(0, 0.2, (N, MARKS, A))
        self.agent_mark = self.rng.integers(0, MARKS, N)

        self.familiar = np.zeros((N, N), dtype=np.float32)
        self.events = []
        self.punish_log = []
        self.history = []
        self.births = 0
        self.deaths = 0
        self.premature_deaths = 0
        self.premature_log = []
        self.immigrant_ids_log = []

    def kin(self, i, j):
        return self.lineage[i] == self.lineage[j] and i != j

    def relation(self, i, j, step):
        if self.immigrant_until[j] >= step or self.immigrant_until[i] >= step:
            if self.lineage[i] != self.lineage[j]:
                return 2  # stranger
        if self.lineage[i] == self.lineage[j]:
            return 0
        if self.hh[i] == self.hh[j]:
            return 1
        return 2  # other household, not kin: stranger or outsider

    def choose_partner(self, i, step):
        others = np.where(self.alive & (np.arange(N) != i))[0]
        if len(others) == 0:
            return None
        rel_roll = self.rng.random()
        if rel_roll < 0.40:
            cand = others[self.hh[others] == self.hh[i]]
        elif rel_roll < 0.72:
            cand = others[self.hh[others] != self.hh[i]]
        else:
            strangers = others[(self.immigrant_until[others] >= step) & (self.lineage[others] != self.lineage[i])]
            cand = strangers if len(strangers) else others[self.hh[others] != self.hh[i]]
        if len(cand) == 0:
            cand = others
        return int(self.rng.choice(cand))

    def action_probs(self, i, j, step):
        g = self.gene[i]
        rel = self.relation(i, j, step)
        logits = g[0:5].copy()
        logits += g[5 + rel * 5: 10 + rel * 5]
        # need
        logits[SHARE] += 0.8 * (1.0 - self.energy[j]) - 0.6 * (1.0 - self.energy[i])
        logits[HELP] += 0.7 * (1.0 - self.health[j])
        logits[STEAL] += 0.5 * (1.0 - self.energy[i])
        logits[HARM] += 0.1
        # expected punishment learned from experience, not from action labels as rules
        logits -= (0.4 + sigmoid(g[20])) * self.punish_expect[i]
        if self.marks_on:
            pm = self.agent_mark[j]
            logits += self.partner_mark_bias[i, pm]
        # juveniles act, but less strongly? keep same
        logits[NOTHING] += 0.15
        return softmax(logits)

    def emit_mark(self, observers, action):
        if not self.marks_on or len(observers) == 0:
            return -1, []
        marks = []
        for o in observers:
            p = softmax(self.emit[o, action])
            marks.append(int(self.rng.choice(MARKS, p=p)))
        # public label is the most common observer mark
        counts = np.bincount(marks, minlength=MARKS)
        top = np.flatnonzero(counts == counts.max())
        public = int(top[0]) if len(top) == 1 else int(top[self.rng.integers(len(top))])
        return public, marks

    def observers_of(self, i, j):
        members = np.where(self.alive & (self.hh == self.hh[i]) & (np.arange(N) != i))[0]
        if len(members) == 0:
            members = np.where(self.alive & (np.arange(N) != i) & (np.arange(N) != j))[0]
        if len(members) > MAX_OBS:
            members = self.rng.choice(members, MAX_OBS, replace=False)
        # victim observes too
        obs = list(dict.fromkeys([j] + [int(x) for x in members]))
        return obs

    def step(self, step):
        order = np.where(self.alive)[0]
        self.rng.shuffle(order)
        for i in order:
            if not self.alive[i]:
                continue
            j = self.choose_partner(i, step)
            if j is None:
                continue
            probs = self.action_probs(i, j, step)
            a = int(self.rng.choice(A, p=probs))
            rel = self.relation(i, j, step)
            harmed_ids = []
            helped = False
            if a == SHARE and self.energy[i] > SHARE_COST:
                self.energy[i] -= SHARE_COST
                self.energy[j] += SHARE_GAIN
                helped = True
            elif a == HELP:
                self.energy[i] -= HELP_COST
                self.health[j] = min(1.0, self.health[j] + HELP_GAIN)
                helped = True
            elif a == STEAL:
                take = min(STEAL_LOSS, max(0.0, self.energy[j]))
                self.energy[j] -= take
                self.energy[i] += STEAL_GAIN * (take / STEAL_LOSS if STEAL_LOSS else 0)
                harmed_ids.append(j)
            elif a == HARM:
                self.energy[i] -= HARM_COST
                self.health[j] -= HARM_LOSS
                harmed_ids.append(j)
            else:
                a = NOTHING

            self.familiar[i, j] = min(1.0, self.familiar[i, j] + 0.04)
            self.familiar[j, i] = min(1.0, self.familiar[j, i] + 0.03)

            obs = self.observers_of(i, j)
            public, emitted = self.emit_mark(obs, a)
            # individual-only marks: each observer uses the mark it emitted
            seen = {}
            if self.individual_marks and emitted:
                for o, m in zip(obs, emitted):
                    seen[o] = m
                public = int(emitted[0])
            punished = 0
            punishers = []
            if self.punish_on and public >= 0:
                for o in obs:
                    if o == i or not self.alive[o]:
                        continue
                    label = seen.get(o, public) if self.individual_marks else public
                    willingness = sigmoid(self.gene[o, 20] + 1.4 * self.react[o, label])
                    if self.energy[o] < PUNISH_COST + 0.05:
                        continue
                    if punished:
                        continue
                    if self.rng.random() < willingness * 0.35:
                        self.energy[o] -= PUNISH_COST
                        self.energy[i] = max(0.0, self.energy[i] - PUNISH_HIT)
                        self.health[i] -= 0.012
                        punished += 1
                        punishers.append(o)
                        # reputation mark on the actor: punisher's mark, if it holds a punitive reaction
                        if self.react[o, label] > 0:
                            self.agent_mark[i] = label

            # learning from outcomes
            lr = 0.08 + 0.12 * sigmoid(self.gene[i, 21])
            if punished:
                self.punish_expect[i, a] += lr * (1.0 - self.punish_expect[i, a])
            else:
                self.punish_expect[i, a] *= 0.995

            if self.marks_on and public >= 0:
                for o, m in zip(obs, emitted):
                    olr = 0.05 + 0.10 * sigmoid(self.gene[o, 21])
                    # outcome for observer: harm to self or kin
                    bad = False
                    good = False
                    if a in (STEAL, HARM) and (o == j or self.lineage[o] == self.lineage[j]):
                        bad = True
                    if a in (SHARE, HELP) and (o == j or self.lineage[o] == self.lineage[j]):
                        good = True
                    label = seen.get(o, public) if self.individual_marks else public
                    if bad:
                        self.react[o, label] = min(4.0, self.react[o, label] + olr)
                    elif good:
                        self.react[o, label] = max(-4.0, self.react[o, label] - 0.6 * olr)
                    # conformity: move emission toward the public mark for this action
                    # only when cultural transmission is on; otherwise marks stay individual
                    if self.teaching:
                        conf = 0.015 + 0.03 * sigmoid(self.gene[o, 22])
                        target = np.zeros(MARKS)
                        target[public] = 1.0
                        self.emit[o, a] += conf * (target - softmax(self.emit[o, a]))
                    else:
                        own = np.zeros(MARKS)
                        own[m] = 1.0
                        self.emit[o, a] += 0.01 * (own - softmax(self.emit[o, a]))
                    # if harmed, attach the mark the observer is most ready to punish
                    if bad:
                        top = np.flatnonzero(self.react[o] == self.react[o].max())
                        best = int(top[0]) if len(top) == 1 else int(top[self.rng.integers(len(top))])
                        t2 = np.zeros(MARKS)
                        t2[best] = 1.0
                        self.emit[o, a] += olr * (t2 - softmax(self.emit[o, a]))
                # actor learns partner-mark associations only weakly via familiarity, skip
                if punished and public >= 0:
                    # punished actor associates this partner mark context lightly
                    pass

            self.events.append((step, int(i), int(j), int(a), int(rel), int(public), int(punished), int(self.immigrant_until[j] >= step)))
            if punished:
                self.punish_log.append((step, int(i), int(a), int(public), int(punished), int(rel)))

        # metabolism and aging
        live = self.alive
        self.energy[live] -= METAB
        self.energy[live] += 0.035  # food intake, so lives can be long
        self.health[live] = np.minimum(1.0, self.health[live] + 0.004)
        hungry = live & (self.energy < 0.08)
        self.health[hungry] -= 0.012
        self.energy[live] = np.clip(self.energy[live], 0, 1.4)
        self.health[live] = np.clip(self.health[live], 0, 1)
        self.age[live] += 1
        dead = live & ((self.health <= 0) | (self.age >= LIFE))
        for d in np.where(dead)[0]:
            if self.health[d] <= 0:
                self.premature_deaths += 1
                self.premature_log.append(step)
            self.replace(int(d), step)
        if step > 0 and step % IMMIGRANT_EVERY == 0:
            self.immigrate(step)

    def cultural_copy(self, child, sources):
        if not sources:
            self.emit[child] = self.rng.normal(0, 0.3, (A, MARKS))
            self.react[child] = self.rng.normal(0, 0.3, MARKS)
            self.partner_mark_bias[child] = self.rng.normal(0, 0.2, (MARKS, A))
            return
        emit = np.mean([self.emit[s] for s in sources], axis=0)
        react = np.mean([self.react[s] for s in sources], axis=0)
        pmb = np.mean([self.partner_mark_bias[s] for s in sources], axis=0)
        self.emit[child] = emit + self.rng.normal(0, COPY_ERR, emit.shape)
        self.react[child] = react + self.rng.normal(0, COPY_ERR, react.shape)
        self.partner_mark_bias[child] = pmb + self.rng.normal(0, COPY_ERR, pmb.shape)

    def inherit_genes(self, child, parent):
        self.gene[child] = self.gene[parent] + self.rng.normal(0, 0.05, self.gene.shape[1])

    def replace(self, d, step):
        self.deaths += 1
        household = np.where(self.alive & (self.hh == self.hh[d]) & (np.arange(N) != d))[0]
        adults = household[self.age[household] >= ADULT] if len(household) else household
        if len(adults) == 0:
            adults = household
        if len(adults) == 0:
            adults = np.where(self.alive & (np.arange(N) != d))[0]
        if len(adults) == 0:
            self.alive[d] = False
            return
        parent = int(self.rng.choice(adults))
        self.alive[d] = True
        self.energy[d] = 0.55
        self.health[d] = 1.0
        self.age[d] = 0
        self.lineage[d] = self.lineage[parent]
        self.hh[d] = self.hh[d]  # child stays in the vacant household slot
        self.immigrant_until[d] = -1
        self.birth_step[d] = step
        self.inherit_genes(d, parent)
        self.punish_expect[d] = 0
        self.familiar[d, :] = 0
        self.familiar[:, d] = 0
        self.agent_mark[d] = int(self.rng.integers(0, MARKS))
        self.births += 1
        if self.teaching:
            neighbors = np.where(self.alive & (self.hh == self.hh[parent]) & (np.arange(N) != d))[0]
            sources = [parent]
            if len(neighbors):
                sources.append(int(self.rng.choice(neighbors)))
            self.cultural_copy(d, sources)
        else:
            self.cultural_copy(d, [])

    def immigrate(self, step):
        live = np.where(self.alive & (self.age >= ADULT))[0]
        if len(live) < 4:
            return
        chosen = self.rng.choice(live, size=2, replace=False)
        for d in chosen:
            d = int(d)
            self.lineage[d] = self.next_lineage
            self.next_lineage += 1
            self.energy[d] = 0.6
            self.health[d] = 1.0
            self.age[d] = ADULT
            self.immigrant_until[d] = step + 220
            self.gene[d] = self.rng.normal(0, 0.4, self.gene.shape[1])
            self.cultural_copy(d, [])  # strangers arrive with their own meaningless marks
            self.punish_expect[d] = 0
            self.familiar[d, :] = 0
            self.familiar[:, d] = 0
            self.agent_mark[d] = int(self.rng.integers(0, MARKS))
            self.immigrant_ids_log.append((step, d))

    def snapshot(self, step):
        live = np.where(self.alive)[0]
        # agreement of preferred mark per action
        pref = np.argmax(self.emit[live], axis=2)  # agents x actions
        agree = []
        for a in range(A):
            counts = np.bincount(pref[:, a], minlength=MARKS)
            agree.append(counts.max() / max(1, len(live)))
        react_sign = np.sign(self.react[live])
        react_agree = []
        for m in range(MARKS):
            pos = np.mean(react_sign[:, m] > 0)
            react_agree.append(max(pos, 1 - pos))
        return {
            "step": step,
            "alive": int(self.alive.sum()),
            "mean_energy": float(self.energy[live].mean()) if len(live) else 0,
            "mean_health": float(self.health[live].mean()) if len(live) else 0,
            "emit_agreement": float(np.mean(agree)),
            "emit_agreement_by_action": [float(x) for x in agree],
            "react_agreement": float(np.mean(react_agree)),
            "mean_react": [float(x) for x in self.react[live].mean(axis=0)],
        }


def mutual_info(actions, marks):
    if len(actions) == 0:
        return 0.0
    aa = np.asarray(actions, dtype=np.int64)
    mm = np.asarray(marks, dtype=np.int64)
    ok = mm >= 0
    table = np.bincount(aa[ok] * MARKS + mm[ok], minlength=A * MARKS).reshape(A, MARKS).astype(float)
    if table.sum() == 0:
        return 0.0
    p = table / table.sum()
    pa = p.sum(axis=1, keepdims=True)
    pm = p.sum(axis=0, keepdims=True)
    nz = p > 0
    return float(np.sum(p[nz] * np.log2(p[nz] / (pa @ pm)[nz])))


def analyze_events(events, start, end):
    rows = [e for e in events if start <= e[0] < end]
    if not rows:
        return {}
    acts = np.array([e[3] for e in rows])
    rels = np.array([e[4] for e in rows])
    marks = np.array([e[5] for e in rows])
    pun = np.array([e[6] for e in rows])
    stranger = np.array([e[7] for e in rows])
    n = len(rows)
    out = {
        "n": n,
        "share": float(np.mean(acts == SHARE)),
        "help": float(np.mean(acts == HELP)),
        "steal": float(np.mean(acts == STEAL)),
        "harm": float(np.mean(acts == HARM)),
        "nothing": float(np.mean(acts == NOTHING)),
        "punish_rate": float(np.mean(pun > 0)),
        "mi_action_mark": mutual_info(acts, marks),
    }
    # shuffled MI
    if np.any(marks >= 0):
        sh = marks.copy()
        rng = np.random.default_rng(0)
        rng.shuffle(sh)
        out["mi_shuffled"] = mutual_info(acts, sh)
    else:
        out["mi_shuffled"] = 0.0
    for name, code in (("kin", 0), ("nonkin", 1), ("stranger", 2)):
        mask = rels == code
        if mask.sum() == 0:
            out[f"share_{name}"] = None
            out[f"steal_{name}"] = None
            out[f"help_{name}"] = None
            out[f"harm_{name}"] = None
        else:
            out[f"share_{name}"] = float(np.mean(acts[mask] == SHARE))
            out[f"steal_{name}"] = float(np.mean(acts[mask] == STEAL))
            out[f"help_{name}"] = float(np.mean(acts[mask] == HELP))
            out[f"harm_{name}"] = float(np.mean(acts[mask] == HARM))
    # punishment targeting
    punished_rows = pun > 0
    if punished_rows.sum():
        pa = acts[punished_rows]
        out["punish_on_theft_or_harm"] = float(np.mean((pa == STEAL) | (pa == HARM)))
        out["punish_on_share_or_help"] = float(np.mean((pa == SHARE) | (pa == HELP)))
        out["punish_on_nothing"] = float(np.mean(pa == NOTHING))
        out["punished_events"] = int(punished_rows.sum())
    else:
        out["punish_on_theft_or_harm"] = None
        out["punish_on_share_or_help"] = None
        out["punish_on_nothing"] = None
        out["punished_events"] = 0
    # base rates of theft/harm among events
    out["theft_or_harm"] = float(np.mean((acts == STEAL) | (acts == HARM)))
    return out


def rule_description(world, events, start, end):
    rows = [e for e in events if start <= e[0] < end and e[5] >= 0]
    live = np.where(world.alive)[0]
    if not rows or len(live) == 0:
        return {"rules": [], "mapping": []}
    table = np.zeros((A, MARKS))
    pun_table = np.zeros((A, MARKS))
    for e in rows:
        table[e[3], e[5]] += 1
        if e[6] > 0:
            pun_table[e[3], e[5]] += 1
    mapping = []
    rules = []
    for m in range(MARKS):
        col = table[:, m]
        if col.sum() < 5:
            continue
        a = int(np.argmax(col))
        share = float(col[a] / col.sum())
        mean_react = float(world.react[live, m].mean())
        pun_rate = float(pun_table[:, m].sum() / col.sum())
        mapping.append({
            "mark": m,
            "top_action": ACTIONS[a],
            "top_action_share": share,
            "mean_react": mean_react,
            "punish_rate": pun_rate,
            "uses": int(col.sum()),
        })
        if share >= 0.40:
            if mean_react > 0.15 and ACTIONS[a] in ("steal", "harm"):
                rules.append(f"mark {m} is mostly attached to {ACTIONS[a]}, and agents tend to punish that mark")
            elif mean_react > 0.15:
                rules.append(f"mark {m} is mostly attached to {ACTIONS[a]}, but the reaction to it is punitive")
            elif mean_react < -0.15 and ACTIONS[a] in ("share", "help"):
                rules.append(f"mark {m} is mostly attached to {ACTIONS[a]}, and agents tend not to punish that mark")
            elif mean_react < -0.15:
                rules.append(f"mark {m} is mostly attached to {ACTIONS[a]}, and agents tend not to punish that mark")
            else:
                rules.append(f"mark {m} is mostly attached to {ACTIONS[a]}, with little punitive reaction")
    return {"rules": rules, "mapping": mapping}


def detailed_window(events, start, end):
    """Additional measurements for immigrants, punishment by action, and marks."""
    ev = np.asarray([e[3:] for e in events if start <= e[0] < end], dtype=np.int16)
    # columns: action, relation, mark, punishment, recent immigrant
    return detailed_array(ev)


def detailed_array(ev):
    if len(ev) == 0:
        return {}
    a, rel, m, p, imm = ev.T
    bad = (a == STEAL) | (a == HARM)
    out = {}
    def rate(mask):
        return float(np.mean(mask)) if len(mask) else None
    def sub(mask, values):
        return float(np.mean(values[mask])) if mask.any() else None

    for name, mask in (
        ("kin", rel == 0),
        ("nonkin", rel == 1),
        ("other_outsider", (rel == 2) & (imm == 0)),
        ("immigrant", imm == 1),
    ):
        out[name] = {
            "n": int(mask.sum()),
            "share": sub(mask, a == SHARE),
            "help": sub(mask, a == HELP),
            "steal": sub(mask, a == STEAL),
            "harm": sub(mask, a == HARM),
            "punish_theft_or_harm": sub(mask & bad, p > 0),
            "punish_other": sub(mask & ~bad, p > 0),
        }
    out["punish_by_action"] = {ACTIONS[k]: sub(a == k, p > 0) for k in range(A)}
    out["mark_by_action"] = {}
    for k in range(A):
        mm = m[(a == k) & (m >= 0)]
        if len(mm):
            c = np.bincount(mm, minlength=MARKS)
            out["mark_by_action"][ACTIONS[k]] = [float(x) for x in c / c.sum()]
    # Modal mark for each action, and probability two random uses of actions... 
    out["mi"] = mutual_info(a, m)
    return out


def run_one(cond, seed):
    w = World(cond, seed)
    snaps = []
    for t in range(STEPS):
        w.step(t)
        if t % 120 == 0 or t == STEPS - 1:
            snaps.append(w.snapshot(t))
    windows = {
        "early": (0, 800),
        "middle": (1400, 2400),
        "late": (2600, STEPS),
    }
    summary = {}
    for name, (a, b) in windows.items():
        summary[name] = analyze_events(w.events, a, b)
    rules = rule_description(w, w.events, 2600, STEPS)
    arr = np.asarray(w.events, dtype=np.int16)
    detailed = {}
    for name, (a0, b0) in windows.items():
        detailed[name] = detailed_array(arr[(arr[:, 0] >= a0) & (arr[:, 0] < b0), 3:])
        detailed[name]["premature_deaths"] = int(sum(a0 <= t < b0 for t in w.premature_log))
    timeline = []
    for a0 in range(0, STEPS, 300):
        b0 = min(STEPS, a0 + 300)
        seg = arr[(arr[:, 0] >= a0) & (arr[:, 0] < b0), 3:]
        tab = np.zeros((A, MARKS))
        marked = seg[:, 2] >= 0
        np.add.at(tab, (seg[marked, 0], seg[marked, 2]), 1)
        mapping = []
        for m0 in range(MARKS):
            uses = int(tab[:, m0].sum())
            if uses == 0:
                mapping.append(None)
                continue
            bad_uses = float(tab[STEAL, m0] + tab[HARM, m0])
            mapping.append({
                "uses": uses,
                "bad_share": bad_uses / uses,
                "top_action": ACTIONS[int(np.argmax(tab[:, m0]))],
                "punish_rate": float(np.mean(seg[seg[:, 2] == m0, 3] > 0)),
            })
        timeline.append({"start": a0, "end": b0, "mi": mutual_info(seg[:, 0], seg[:, 2]), "mapping": mapping})
    # stranger extension over time: steal/share toward strangers early vs late
    late_snap = snaps[-1]
    return {
        "condition": cond,
        "seed": seed,
        "births": w.births,
        "deaths": w.deaths,
        "immigrants": len(w.immigrant_ids_log),
        "snapshots": snaps,
        "windows": summary,
        "rules": rules,
        "premature_deaths": w.premature_deaths,
        "detailed": detailed,
        "timeline": timeline,
        "final_lineages": int(len(set(w.lineage[w.alive].tolist()))),
        "final_emit_agreement": late_snap["emit_agreement"],
        "final_react_agreement": late_snap["react_agreement"],
    }


def mean(xs):
    xs = [x for x in xs if x is not None]
    return float(np.mean(xs)) if xs else None


def aggregate(runs):
    out = {}
    for cond in CONDS:
        rs = [r for r in runs if r["condition"] == cond]
        block = {"seeds": [r["seed"] for r in rs]}
        for win in ("early", "middle", "late"):
            keys = rs[0]["windows"][win].keys()
            block[win] = {k: mean([r["windows"][win].get(k) for r in rs]) for k in keys}
            block[win + "_by_seed"] = {
                k: [r["windows"][win].get(k) for r in rs]
                for k in ("steal", "share", "help", "harm", "mi_action_mark", "punish_rate", "punish_on_theft_or_harm", "steal_stranger", "share_stranger", "steal_kin")
            }
        block["final_emit_agreement"] = mean([r["final_emit_agreement"] for r in rs])
        block["final_react_agreement"] = mean([r["final_react_agreement"] for r in rs])
        block["final_emit_agreement_by_seed"] = [r["final_emit_agreement"] for r in rs]
        block["rules_by_seed"] = [r["rules"]["rules"] for r in rs]
        block["mapping_by_seed"] = [r["rules"]["mapping"] for r in rs]
        # persistence: emit agreement trajectory
        steps = [s["step"] for s in rs[0]["snapshots"]]
        block["trajectory_steps"] = steps
        block["emit_agreement_traj"] = [
            mean([r["snapshots"][k]["emit_agreement"] for r in rs]) for k in range(len(steps))
        ]
        block["steal_traj_note"] = "window summaries only"
        out[cond] = block
    return out


def job(args):
    r = run_one(*args)
    print("done", args[0], args[1], flush=True)
    return r


def main():
    jobs = [(cond, seed) for cond in CONDS for seed in SEEDS]
    with Pool(8) as pool:
        runs = pool.map(job, jobs, chunksize=1)
    agg = aggregate(runs)
    payload = {
        "settings": {
            "N": N,
            "steps": STEPS,
            "seeds": SEEDS,
            "marks": MARKS,
            "actions": ACTIONS,
            "conditions": CONDS,
            "copy_error": COPY_ERR,
            "punish_cost": PUNISH_COST,
            "punish_hit": PUNISH_HIT,
            "life": LIFE,
            "script_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
            "note": "Marks start meaningless. Punishment depends on learned reaction to the attached mark, not on a hard-coded action rule.",
        },
        "aggregate": agg,
        "runs": [
            {
                "condition": r["condition"],
                "seed": r["seed"],
                "births": r["births"],
                "deaths": r["deaths"],
                "immigrants": r["immigrants"],
                "snapshots": r["snapshots"],
                "windows": r["windows"],
                "rules": r["rules"],
                "premature_deaths": r["premature_deaths"],
                "detailed": r["detailed"],
                "timeline": r["timeline"],
                "final_lineages": r["final_lineages"],
            }
            for r in runs
        ],
    }
    path = OUT / "sim20_norms_output.json"
    path.write_text(json.dumps(payload))
    print("wrote", path)
    for cond in CONDS:
        b = agg[cond]
        late = b["late"]
        print(cond, "steal", round(late["steal"], 3), "share", round(late["share"], 3),
              "mi", round(late["mi_action_mark"], 3), "agree", round(b["final_emit_agreement"], 3),
              "pun", round(late["punish_rate"], 3), "pun_bad", late["punish_on_theft_or_harm"])


if __name__ == "__main__":
    main()
