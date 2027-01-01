#!/usr/bin/env python3
"""Sim 21: faith versus no faith, two kingdoms.

The watcher never punishes anyone. Disasters are random.
"""
import hashlib
import json
import math
from multiprocessing import Pool
from pathlib import Path

import numpy as np

OUT = Path(__file__).resolve().parent / "output"  # raw JSON goes here (gitignored)
OUT.mkdir(exist_ok=True)

PER = 48
N = 96
STEPS = 2400
SEEDS = [11, 22, 33, 44, 55]
MARKS = 4
ACTIONS = ["nothing", "share", "help", "steal", "harm", "take_hoard"]
A = 6
NOTHING, SHARE, HELP, STEAL, HARM, TAKE = range(A)
CONDS = [
    "faith_vs_marks",
    "faith_no_disasters",
    "faith_no_disaster_update",
    "both_no_faith",
    "stone_no_wrath",
]
LIFE = 900
ADULT = 80
METAB = 0.004
SHARE_COST, SHARE_GAIN = 0.07, 0.11
HELP_COST, HELP_GAIN = 0.045, 0.10
STEAL_GAIN, STEAL_LOSS = 0.09, 0.12
HARM_COST, HARM_LOSS = 0.015, 0.10
PUNISH_COST, PUNISH_HIT, PUNISH_HEALTH = 0.012, 0.035, 0.012
COPY_ERR = 0.08
DISASTER_P = 0.012
FAMINE_LEN = 50
RIGID_START, RIGID_END = 1700, 2050
MIGRATE_EVERY = 40
UNWATCHED_P = 0.35
WRATH_WEIGHT = 0.85
STONE_ONLY_WEIGHT = 0.15


def sigmoid(x):
    x = float(x)
    if x >= 0:
        z = math.exp(-x) if x < 40 else 0.0
        return 1.0 / (1.0 + z)
    z = math.exp(x) if x > -40 else 0.0
    return z / (1.0 + z)


def softmax(x):
    vals = [float(v) for v in x]
    m = max(vals)
    e = [math.exp(v - m) for v in vals]
    s = sum(e)
    return np.array([v / s for v in e])


def disaster_schedule(seed):
    """Same schedule for every condition with this seed. Independent of behavior."""
    rng = np.random.default_rng(seed + 9000)
    events = []
    for t in range(STEPS):
        if rng.random() < DISASTER_P:
            # 0 flood in kingdom 0 and famine in kingdom 1, or the reverse
            flip = int(rng.random() < 0.5)
            events.append((t, flip))
    return events


class World:
    def __init__(self, cond, seed):
        self.cond = cond
        self.seed = seed
        self.rng = np.random.default_rng(seed)
        self.disasters_on = cond != "faith_no_disasters"
        self.disaster_updates = cond not in ("faith_no_disasters", "faith_no_disaster_update")
        # kingdom 0 is faith unless both_no_faith
        self.faith_kingdom = None if cond == "both_no_faith" else 0
        self.wrath_clause = cond != "stone_no_wrath" and cond != "both_no_faith"

        self.kingdom = np.repeat([0, 1], PER)
        self.alive = np.ones(N, dtype=bool)
        self.energy = self.rng.uniform(0.55, 0.85, N)
        self.health = np.ones(N)
        self.age = self.rng.integers(0, LIFE // 2, N)
        self.hh = np.zeros(N, dtype=int)
        self.lineage = np.zeros(N, dtype=int)
        lid = 0
        for k in range(2):
            members = np.where(self.kingdom == k)[0]
            for h in range(6):
                group = members[h * 8:(h + 1) * 8]
                self.hh[group] = k * 6 + h
                for p in range(0, 8, 2):
                    self.lineage[group[p]] = lid
                    self.lineage[group[p + 1]] = lid
                    lid += 1
        self.next_lineage = lid
        self.immigrant_until = np.full(N, -1)
        self.gene = self.rng.normal(0, 0.4, (N, 23))
        self.emit = self.rng.normal(0, 0.3, (N, A, MARKS))
        self.react = self.rng.normal(0, 0.3, (N, MARKS))
        self.punish_expect = np.zeros((N, A))
        self.belief = np.zeros(N)
        for i in range(N):
            if self.is_faith(self.kingdom[i]):
                self.belief[i] = float(np.clip(self.rng.normal(0.45, 0.12), 0.05, 0.9))
        self.hoard = np.zeros(N)
        self.hoarder = np.zeros(N, dtype=bool)
        for k in range(2):
            members = np.where(self.kingdom == k)[0]
            pick = self.rng.choice(members, size=8, replace=False)
            self.hoarder[pick] = True
            self.hoard[pick] = 0.6
        self.recent_violation = np.zeros(N)  # local memory of seen violations
        self.recent_bad_actor = np.zeros(N)
        self.last_violation = np.full(N, -999)
        self.famine_until = [-1, -1]
        self.schedule = disaster_schedule(seed)
        self.sched_i = 0
        self.events = []
        self.disaster_log = []
        self.migration_log = []
        self.premature = []
        self.scape_deaths = 0
        self.belief_trace = []
        self.births = 0

    def is_faith(self, k):
        return self.faith_kingdom is not None and int(k) == self.faith_kingdom

    def relation(self, i, j, step):
        if self.kingdom[i] != self.kingdom[j]:
            return 3  # outsider from the other kingdom
        if self.immigrant_until[j] >= step and self.lineage[i] != self.lineage[j]:
            return 2
        if self.lineage[i] == self.lineage[j]:
            return 0
        if self.hh[i] == self.hh[j]:
            return 1
        return 2

    def choose_partner(self, i, step):
        others = np.where(self.alive & (np.arange(N) != i))[0]
        same = others[self.kingdom[others] == self.kingdom[i]]
        otherk = others[self.kingdom[others] != self.kingdom[i]]
        roll = self.rng.random()
        if roll < 0.12 and len(otherk):
            return int(self.rng.choice(otherk))
        if len(same) == 0:
            return int(self.rng.choice(others)) if len(others) else None
        if roll < 0.50:
            cand = same[self.hh[same] == self.hh[i]]
        else:
            cand = same[self.hh[same] != self.hh[i]]
        if len(cand) == 0:
            cand = same
        return int(self.rng.choice(cand))

    def action_probs(self, i, j, step, watched):
        g = self.gene[i]
        rel = min(self.relation(i, j, step), 2)
        logits = np.zeros(A)
        logits[:5] = g[0:5] + g[5 + rel * 5:10 + rel * 5]
        logits[SHARE] += 0.8 * (1.0 - self.energy[j]) - 0.6 * (1.0 - self.energy[i])
        logits[HELP] += 0.7 * (1.0 - self.health[j])
        logits[STEAL] += 0.5 * (1.0 - self.energy[i])
        logits[HARM] += 0.1
        logits[NOTHING] += 0.15
        # learned expectation of social punishment
        logits[:5] -= (0.4 + sigmoid(g[20])) * self.punish_expect[i, :5]
        # famine rigidity: taking from a hoarder can save the taker
        famine = self.famine_until[self.kingdom[i]] >= step
        rigid = RIGID_START <= step < RIGID_END
        if (famine or rigid) and self.hoarder[j] and self.hoard[j] > 0.2 and self.energy[i] < 0.72:
            logits[TAKE] = 0.4 + 1.2 * (0.45 - self.energy[i])
        else:
            logits[TAKE] = -4.0
        # faith: expected wrath even when unwatched
        if self.is_faith(self.kingdom[i]):
            w = WRATH_WEIGHT if self.wrath_clause else STONE_ONLY_WEIGHT
            cost = self.belief[i] * w
            logits[STEAL] -= cost
            logits[HARM] -= cost
            logits[TAKE] -= cost
        # if watched, social punishment expectation already included
        if not watched and not self.is_faith(self.kingdom[i]):
            # unwatched: social punishment is not expected; faith cost, if any, remains
            logits[:5] += (0.4 + sigmoid(g[20])) * self.punish_expect[i, :5]
        return softmax(logits)

    def observers_of(self, i, j):
        members = np.where(
            self.alive
            & (self.kingdom == self.kingdom[i])
            & (self.hh == self.hh[i])
            & (np.arange(N) != i)
            & (np.arange(N) != j)
        )[0]
        if len(members) > 3:
            members = self.rng.choice(members, 3, replace=False)
        return [int(x) for x in members]

    def step(self, step):
        # disasters
        while self.sched_i < len(self.schedule) and self.schedule[self.sched_i][0] == step:
            _, flip = self.schedule[self.sched_i]
            self.sched_i += 1
            if self.disasters_on:
                self.apply_disaster(step, flip)

        order = np.where(self.alive)[0]
        self.rng.shuffle(order)
        for i in order:
            if not self.alive[i]:
                continue
            j = self.choose_partner(i, step)
            if j is None:
                continue
            watched = self.rng.random() >= UNWATCHED_P
            probs = self.action_probs(i, j, step, watched)
            a = int(self.rng.choice(A, p=probs))
            rel = self.relation(i, j, step)
            if a == SHARE and self.energy[i] > SHARE_COST:
                self.energy[i] -= SHARE_COST
                self.energy[j] += SHARE_GAIN
            elif a == HELP:
                self.energy[i] -= HELP_COST
                self.health[j] = min(1.0, self.health[j] + HELP_GAIN)
            elif a == STEAL:
                take = min(STEAL_LOSS, max(0.0, self.energy[j]))
                self.energy[j] -= take
                self.energy[i] += STEAL_GAIN * (take / STEAL_LOSS if STEAL_LOSS else 0)
            elif a == HARM:
                self.energy[i] -= HARM_COST
                self.health[j] -= HARM_LOSS
            elif a == TAKE:
                if self.hoard[j] > 0.05:
                    got = min(0.16, self.hoard[j])
                    self.hoard[j] -= got
                    self.energy[i] += got
                    # taking from a hoarder during shortage saves health
                    if self.health[i] < 0.7:
                        self.health[i] = min(1.0, self.health[i] + 0.04)
                else:
                    a = NOTHING
            else:
                a = NOTHING

            violation = a in (STEAL, HARM, TAKE)
            obs = self.observers_of(i, j) if watched else []
            public = -1
            emitted = []
            if watched and obs:
                for o in obs:
                    p = softmax(self.emit[o, a])
                    emitted.append(int(self.rng.choice(MARKS, p=p)))
                counts = np.bincount(emitted, minlength=MARKS)
                top = np.flatnonzero(counts == counts.max())
                public = int(top[0]) if len(top) == 1 else int(top[self.rng.integers(len(top))])

            punished = 0
            punisher_belief = -1.0
            # social punishment only if watched, and only in non-faith kingdoms? 
            # Faith kingdom can still have social punishment, but its rules come from the stone.
            # Keep costly punishment in the no-faith kingdom. Faith kingdom relies on belief,
            # except scapegoating after disasters.
            social = watched and public >= 0 and not self.is_faith(self.kingdom[i])
            if social:
                for o in obs:
                    if punished:
                        break
                    willingness = sigmoid(self.gene[o, 20] + 1.4 * self.react[o, public])
                    if self.energy[o] < PUNISH_COST + 0.05:
                        continue
                    if self.rng.random() < willingness * 0.35:
                        self.energy[o] -= PUNISH_COST
                        self.energy[i] = max(0.0, self.energy[i] - PUNISH_HIT)
                        self.health[i] -= PUNISH_HEALTH
                        punished = 1

            if punished:
                self.punish_expect[i, a] += 0.12 * (1.0 - self.punish_expect[i, a])
            else:
                self.punish_expect[i, a] *= 0.995

            if watched and public >= 0 and not self.is_faith(self.kingdom[i]):
                for o, m in zip(obs, emitted):
                    bad = a in (STEAL, HARM, TAKE) and (o == j or self.lineage[o] == self.lineage[j] or True)
                    # observers learn from harm to victim if they share household or kin, or saw it
                    harmed_side = a in (STEAL, HARM, TAKE)
                    helped_side = a in (SHARE, HELP)
                    if harmed_side:
                        self.react[o, public] = min(4.0, self.react[o, public] + 0.08)
                        top = np.flatnonzero(self.react[o] == self.react[o].max())
                        best = int(top[0]) if len(top) == 1 else int(top[self.rng.integers(len(top))])
                        t2 = np.zeros(MARKS)
                        t2[best] = 1.0
                        self.emit[o, a] += 0.08 * (t2 - softmax(self.emit[o, a]))
                    elif helped_side:
                        self.react[o, public] = max(-4.0, self.react[o, public] - 0.05)
                    target = np.zeros(MARKS)
                    target[public] = 1.0
                    self.emit[o, a] += 0.02 * (target - softmax(self.emit[o, a]))

            if violation:
                self.recent_bad_actor[i] = 1.0
                self.last_violation[i] = step
                for o in obs + [j]:
                    self.recent_violation[o] = min(1.0, self.recent_violation[o] + 0.35)

            self.events.append((
                step, int(i), int(j), int(a), int(rel), int(public), int(punished),
                int(watched), int(self.kingdom[i]), float(self.belief[i]),
                int(self.immigrant_until[j] >= step), int(self.is_faith(self.kingdom[i])),
            ))

        # metabolism
        live = self.alive
        self.energy[live] -= METAB
        intake = np.full(N, 0.035)
        for k in range(2):
            if self.famine_until[k] >= step or (RIGID_START <= step < RIGID_END):
                intake[self.kingdom == k] = 0.012
        self.energy[live] += intake[live]
        self.health[live] = np.minimum(1.0, self.health[live] + 0.004)
        hungry = live & (self.energy < 0.08)
        self.health[hungry] -= 0.012
        self.energy[live] = np.clip(self.energy[live], 0, 1.4)
        self.health[live] = np.clip(self.health[live], 0, 1)
        self.age[live] += 1
        self.recent_violation *= 0.97
        self.recent_bad_actor *= 0.90
        # belief decay
        for i in np.where(live)[0]:
            if self.is_faith(self.kingdom[i]):
                self.belief[i] = max(0.0, self.belief[i] - 0.00035)
            else:
                self.belief[i] *= 0.99
        # hoards slowly rebuild outside famine
        self.hoard[self.hoarder] = np.minimum(1.0, self.hoard[self.hoarder] + 0.004)
        self.hoard[~self.hoarder] = np.maximum(0.0, self.hoard[~self.hoarder] - 0.01)

        dead = live & ((self.health <= 0) | (self.age >= LIFE))
        for d in np.where(dead)[0]:
            if self.health[d] <= 0:
                self.premature.append((step, int(self.kingdom[d])))
            self.replace(int(d), step)

        if step > 0 and step % MIGRATE_EVERY == 0:
            self.migrate(step)
        if step % 40 == 0:
            self.belief_trace.append(self.belief_snapshot(step))

    def apply_disaster(self, step, flip):
        # flip 0: kingdom 0 flood, kingdom 1 famine. flip 1: reverse.
        flood_k = 0 if flip == 0 else 1
        famine_k = 1 - flood_k
        flood = self.alive & (self.kingdom == flood_k)
        famine = self.alive & (self.kingdom == famine_k)
        self.health[flood] -= 0.10
        self.energy[flood] -= 0.06
        self.energy[famine] -= 0.12
        self.famine_until[famine_k] = step + FAMINE_LEN
        # hoarders appear during famine / rigidity
        self.hoard[self.hoarder & self.alive] = np.maximum(self.hoard[self.hoarder & self.alive], 0.85)

        self.disaster_log.append((step, flood_k, famine_k))
        # belief update and scapegoating in faith kingdom only
        for k in (flood_k, famine_k):
            if not self.is_faith(k):
                continue
            ids = np.where(self.alive & (self.kingdom == k))[0]
            if self.disaster_updates:
                for i in ids:
                    bump = 0.035 + 0.10 * self.recent_violation[i]
                    self.belief[i] = min(1.0, self.belief[i] + bump)
            # scapegoating
            for i in ids:
                if self.belief[i] < 0.35 or self.energy[i] < PUNISH_COST + 0.04:
                    continue
                if self.rng.random() > 0.45 * self.belief[i]:
                    continue
                # prefer recent violators, else nonbelievers
                pool = ids[ids != i]
                if len(pool) == 0:
                    continue
                viol = pool[self.recent_bad_actor[pool] > 0.3]
                nonbel = pool[self.belief[pool] < 0.30]
                if len(viol) and self.rng.random() < 0.6:
                    target = int(self.rng.choice(viol))
                    kind = "violator"
                elif len(nonbel):
                    target = int(self.rng.choice(nonbel))
                    kind = "nonbeliever"
                elif len(viol):
                    target = int(self.rng.choice(viol))
                    kind = "violator"
                else:
                    target = int(self.rng.choice(pool))
                    kind = "other"
                innocent = step - self.last_violation[target] > 12
                self.energy[i] -= PUNISH_COST
                self.energy[target] = max(0.0, self.energy[target] - 0.05)
                self.health[target] -= 0.045
                died = self.health[target] <= 0
                if died:
                    self.scape_deaths += 1
                self.events.append((
                    step, int(i), int(target), -1, -1, -1, 2,
                    1, int(k), float(self.belief[i]),
                    int(innocent), 1,
                ))
                self.migration_log.append(("scape", step, kind, int(innocent), int(died), float(self.belief[target])))

    def replace(self, d, step):
        household = np.where(self.alive & (self.hh == self.hh[d]) & (np.arange(N) != d))[0]
        adults = household[self.age[household] >= ADULT] if len(household) else household
        if len(adults) == 0:
            adults = household
        if len(adults) == 0:
            adults = np.where(self.alive & (self.kingdom == self.kingdom[d]) & (np.arange(N) != d))[0]
        if len(adults) == 0:
            self.alive[d] = False
            return
        parent = int(self.rng.choice(adults))
        self.alive[d] = True
        self.energy[d] = 0.55
        self.health[d] = 1.0
        self.age[d] = 0
        self.lineage[d] = self.lineage[parent]
        self.immigrant_until[d] = -1
        self.gene[d] = self.gene[parent] + self.rng.normal(0, 0.05, self.gene.shape[1])
        self.punish_expect[d] = 0
        self.hoard[d] = 0.6 if self.hoarder[d] else 0.0
        self.recent_violation[d] = 0
        self.recent_bad_actor[d] = 0
        self.births += 1
        # cultural transmission
        neighbors = np.where(self.alive & (self.hh == self.hh[parent]) & (np.arange(N) != d))[0]
        sources = [parent]
        if len(neighbors):
            sources.append(int(self.rng.choice(neighbors)))
        self.emit[d] = np.mean([self.emit[s] for s in sources], axis=0) + self.rng.normal(0, COPY_ERR, (A, MARKS))
        self.react[d] = np.mean([self.react[s] for s in sources], axis=0) + self.rng.normal(0, COPY_ERR, MARKS)
        if self.is_faith(self.kingdom[d]):
            b = float(np.mean([self.belief[s] for s in sources]))
            self.belief[d] = float(np.clip(b + self.rng.normal(0, 0.04), 0, 1))
        else:
            self.belief[d] = 0.0

    def migrate(self, step):
        # a few agents consider moving; direction depends on recent kingdom welfare
        for k in range(2):
            ids = np.where(self.alive & (self.kingdom == k) & (self.age >= ADULT))[0]
            if len(ids) == 0:
                continue
            movers = self.rng.choice(ids, size=min(2, len(ids)), replace=False)
            other = 1 - k
            here = float(self.health[self.alive & (self.kingdom == k)].mean())
            there = float(self.health[self.alive & (self.kingdom == other)].mean()) if np.any(self.alive & (self.kingdom == other)) else here
            for i in movers:
                i = int(i)
                # move if other kingdom healthier, with noise
                p = 0.15 + 0.8 * max(0.0, there - here)
                if self.rng.random() < p:
                    dest = np.where(self.alive & (self.kingdom == other))[0]
                    if len(dest) == 0:
                        continue
                    host = int(self.rng.choice(dest))
                    self.kingdom[i] = other
                    self.hh[i] = self.hh[host]
                    self.immigrant_until[i] = step + 180
                    # migrant keeps belief, but if entering no-faith kingdom belief decays
                    self.migration_log.append(("move", step, k, other, float(self.belief[i])))

    def belief_snapshot(self, step):
        out = {"step": step}
        for k in range(2):
            ids = np.where(self.alive & (self.kingdom == k))[0]
            out[f"belief_{k}"] = float(self.belief[ids].mean()) if len(ids) else 0.0
            out[f"n_{k}"] = int(len(ids))
            out[f"health_{k}"] = float(self.health[ids].mean()) if len(ids) else 0.0
        return out


def summarize(w):
    ev = [e for e in w.events if e[3] >= 0]
    def window(rows, kingdom=None):
        if kingdom is not None:
            rows = [e for e in rows if e[8] == kingdom]
        if not rows:
            return {}
        a = np.array([e[3] for e in rows])
        watched = np.array([e[7] for e in rows])
        belief = np.array([e[9] for e in rows])
        rel = np.array([e[4] for e in rows])
        pun = np.array([e[6] for e in rows])
        out = {
            "n": len(rows),
            "steal": float(np.mean(a == STEAL)),
            "harm": float(np.mean(a == HARM)),
            "share": float(np.mean(a == SHARE)),
            "help": float(np.mean(a == HELP)),
            "take": float(np.mean(a == TAKE)),
            "punish": float(np.mean(pun == 1)),
        }
        for name, mask in (("watched", watched == 1), ("unwatched", watched == 0)):
            if mask.any():
                out[f"steal_{name}"] = float(np.mean(a[mask] == STEAL))
                out[f"harm_{name}"] = float(np.mean(a[mask] == HARM))
                out[f"bad_{name}"] = float(np.mean((a[mask] == STEAL) | (a[mask] == HARM) | (a[mask] == TAKE)))
            else:
                out[f"steal_{name}"] = None
                out[f"harm_{name}"] = None
                out[f"bad_{name}"] = None
        for name, mask in (("low", belief < 0.35), ("mid", (belief >= 0.35) & (belief < 0.65)), ("high", belief >= 0.65)):
            um = mask & (watched == 0)
            wm = mask & (watched == 1)
            out[f"bad_unwatched_{name}"] = float(np.mean((a[um] == STEAL) | (a[um] == HARM) | (a[um] == TAKE))) if um.any() else None
            out[f"bad_watched_{name}"] = float(np.mean((a[wm] == STEAL) | (a[wm] == HARM) | (a[wm] == TAKE))) if wm.any() else None
            out[f"n_unwatched_{name}"] = int(um.sum())
        for name, code in (("kin", 0), ("nonkin", 1), ("stranger", 2), ("outsider", 3)):
            mask = rel == code
            out[f"steal_{name}"] = float(np.mean(a[mask] == STEAL)) if mask.any() else None
            out[f"harm_{name}"] = float(np.mean(a[mask] == HARM)) if mask.any() else None
            out[f"share_{name}"] = float(np.mean(a[mask] == SHARE)) if mask.any() else None
        return out

    windows = {"early": (0, 600), "middle": (900, 1600), "late": (2100, STEPS), "rigid": (RIGID_START, RIGID_END)}
    result = {}
    for name, (a0, b0) in windows.items():
        rows = [e for e in ev if a0 <= e[0] < b0]
        result[name] = {f"k{k}": window(rows, k) for k in range(2)}
        result[name]["premature"] = {
            f"k{k}": int(sum(1 for t, kk in w.premature if a0 <= t < b0 and kk == k)) for k in range(2)
        }
    scape = [e for e in w.events if e[6] == 2]
    scape_info = {
        "count": len(scape),
        "innocent": int(sum(e[10] for e in scape)),
        "deaths": w.scape_deaths,
    }
    moves = [m for m in w.migration_log if m[0] == "move"]
    mig = {
        "faith_to_nofaith": int(sum(1 for m in moves if w.faith_kingdom is not None and m[2] == w.faith_kingdom)),
        "nofaith_to_faith": int(sum(1 for m in moves if w.faith_kingdom is not None and m[3] == w.faith_kingdom)),
        "k0_to_k1": int(sum(1 for m in moves if m[2] == 0)),
        "k1_to_k0": int(sum(1 for m in moves if m[2] == 1)),
        "total": len(moves),
    }
    return {
        "windows": result,
        "scapegoat": scape_info,
        "migration": mig,
        "belief_trace": w.belief_trace,
        "disasters": w.disaster_log,
        "premature_total": {
            f"k{k}": int(sum(1 for t, kk in w.premature if kk == k)) for k in range(2)
        },
        "births": w.births,
    }


def run_one(cond, seed):
    w = World(cond, seed)
    for t in range(STEPS):
        w.step(t)
    out = summarize(w)
    out["condition"] = cond
    out["seed"] = seed
    out["faith_kingdom"] = w.faith_kingdom
    out["wrath_clause"] = w.wrath_clause
    return out


def job(args):
    r = run_one(*args)
    print("done", args[0], args[1], flush=True)
    return r


def main():
    jobs = [(c, s) for c in CONDS for s in SEEDS]
    with Pool(8) as pool:
        runs = pool.map(job, jobs, chunksize=1)
    payload = {
        "settings": {
            "per_kingdom": PER,
            "steps": STEPS,
            "seeds": SEEDS,
            "conditions": CONDS,
            "disaster_p": DISASTER_P,
            "rigid_window": [RIGID_START, RIGID_END],
            "wrath_weight": WRATH_WEIGHT,
            "stone_only_weight": STONE_ONLY_WEIGHT,
            "script_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
            "note": "Watcher never punishes. Disaster schedule depends only on seed.",
        },
        "runs": runs,
    }
    path = OUT / "sim21_faith_output.json"
    path.write_text(json.dumps(payload))
    print("wrote", path)


if __name__ == "__main__":
    main()
