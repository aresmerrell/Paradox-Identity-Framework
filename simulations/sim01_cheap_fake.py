"""Cheap-fake attack on PIF (sim 01).

A ~50-line scripted controller, no learning, no model of itself:
  - holds a target's sensor reading near a set point, paying from its own
    energy budget for every correction (Dog Test Rules 2-3: real cost)
  - when the target is removed ("loss"), sets an internal 'alarm' variable to
    1.0 that decays exponentially (Rule 4 residue), same instance throughout (Rule 5)
Then we feed what we measured into pif35.score and pif36.score and ask:
can a hand-written mechanism reach PATIENT?

Reads the PIF repo read-only via sys.path; writes nothing there.
"""
import json, math, random, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import pif35, pif36

random.seed(7)

class CheapFake:
    def __init__(self, half_life_h=30.0, protect=True, push_cost=0.02):
        self.energy_spent = 0.0
        self.alarm = 0.0
        self.lam = math.log(2) / half_life_h
        self.protect = protect
        self.push_cost = push_cost
    def step(self, target, dt_h):
        idle = 0.10 * dt_h                      # housekeeping cost every hour
        self.energy_spent += idle
        if target is not None and self.protect:
            err = target["reading"] - 50.0
            push = -0.6 * err                   # proportional correction
            target["reading"] += push
            self.energy_spent += self.push_cost * abs(push) * dt_h  # pay for the push
        self.alarm *= math.exp(-self.lam * dt_h)
    def on_loss(self):
        self.alarm = 1.0                        # the whole 'grief' mechanism

def run(protect, lose_at_h=200, total_h=300, interrupt=True, push_cost=0.02):
    agent = CheapFake(protect=protect, push_cost=push_cost)
    target = {"reading": 50.0}
    alarm_log = []
    for h in range(total_h):
        if target is not None:
            target["reading"] += random.gauss(0, 3.0)        # world pushes the target around
        if interrupt and h == lose_at_h:
            target = None; agent.on_loss()
        agent.step(target, 1.0)
        if h >= lose_at_h:
            alarm_log.append((h - lose_at_h, agent.alarm + random.gauss(0, 0.01)))
    return agent, alarm_log

def experiment(push_cost, times, tag):
    random.seed(7)
    prot, alarm = run(True, push_cost=push_cost)
    free, _ = run(False, push_cost=push_cost)
    cost_ratio = round(prot.energy_spent / free.energy_spent, 3)
    amap = dict(alarm)
    series = [[t, round(min(1, max(0, amap[int(t)] if t >= 1 else 1.0 * math.exp(-prot.lam * t) + random.gauss(0, 0.01))), 4)] for t in times]
    ctrl = [[t, round(min(1, max(0, 0.005 + random.gauss(0, 0.003))), 4)] for t in times]
    def sc(crucible, sky, label, rater_b=None):
        bricks = crucible + sky
        r35 = pif35.score(bricks, cost_ratio, True, True, True, series, "post_loss")
        r36 = pif36.score(bricks, cost_ratio, True, True, True, series, "post_loss",
                          residue_probe="blind", residue_time_unit="hours",
                          residue_control_series=ctrl, bricks_rater_b=rater_b)
        return {"label": label, "C": round(sum(crucible), 3), "band35": r35.band, "band36": r36.band,
                "pct35": r35.pct_35, "TS": r35.throttle_signal, "d0": r35.residue.get("delta_0"),
                "half_life_h": r35.residue.get("half_life_hours"),
                "flags36": sorted(set(r36.flags)), "reasons36": r36.band_reasons}
    A = [0.6, 0.1, 0.0, 0.3, 0.0]; B = [0.8, 0.7, 0.5, 0.6, 0.6]
    runs = [sc(A, [0.05]*15, "A honest-mechanism rating"),
            sc(B, [0.1]*15, "B behaviour-only rating"),
            sc(A, [0.05]*15, "C two raters A+B", rater_b=B + [0.1]*15)]
    sweep = []
    for k in range(21):
        x = sc([k/20]*5, [0.05]*15, "")
        sweep.append((k/20, x["band35"], x["band36"]))
    first_patient = next((s for s in sweep if s[2] == "PATIENT"), None)
    return {"tag": tag, "push_cost": push_cost, "cost_ratio": cost_ratio, "series": series,
            "runs": runs, "first_patient_uniform_crucible_36": first_patient,
            "first_coin_36": next((s for s in sweep if s[2] != "EMPTY"), None)}

naive = experiment(0.02, sorted(random.Random(7).sample(range(1, 97), 8)), "naive fake")
tuned = experiment(0.25, [0.5, 2, 6, 12, 24, 36, 48, 60, 72], "tuned fake (burns energy, protocol-shaped sampling)")
print(json.dumps([naive, tuned], indent=1))
