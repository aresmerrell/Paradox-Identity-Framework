"""Sim 03 — identical environments, internal randomness, and lock-in.

Reads the PIF repo through sim02, read-only. Writes sim03_output.json only.
"""
import copy, json, math, random, sys
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
OUT = HERE / "output"  # raw JSON goes here (gitignored)
OUT.mkdir(exist_ok=True)
sys.path.insert(0, str(HERE))
import numpy as np
import sim02_twin_drift as s2

HOURS = 2000
SHARED = 200
SEEDS = range(30)
SIGMA = 0.10
TYPES = [
    "deterministic_fake",
    "deterministic_fake_small_noise",
    "noisy_fake",
    "learner",
    "lockin_learner",
    "lockin_mimic_fake",
]
PROBES = s2.PROBES
clip = s2.clip

def category(v):
    return 1 if v > 0.20 else (-1 if v < -0.20 else 0)

class Agent:
    def __init__(self, kind):
        self.kind = kind
        self.base = s2.Learner() if kind == "learner" else s2.TunedFake()
        self.reading = 50.0
        self.pref = 0.0
        self.urn = [1.0, 1.0]  # red, blue
        self.started = False
        self.facts = {}
        self.pref_memory = {}

    @property
    def noisy(self):
        return self.kind != "deterministic_fake"

    def policy(self):
        """Current controller (intercept at x=50, slope)."""
        if self.kind == "learner":
            g = clip(self.base.care * self.base.cost_tolerance, 0.2, 0.95)
            return np.array([g * (self.base.setpoint - 50.0), -g])
        g = 0.6
        return np.array([g * 3.0 * self.pref, -g])

    def update_preference(self, att, extra):
        k = self.kind
        if k in ("deterministic_fake", "deterministic_fake_small_noise"):
            self.pref = 0.0
        elif k == "noisy_fake":
            self.pref = extra  # fresh memoryless preference each hour
        elif k == "lockin_learner":
            # Pólya urn with stronger weights for the already favored color.
            # The common attention noise supplies the random draw.
            u = 0.5 * (1.0 + math.erf((att / SIGMA) / math.sqrt(2.0)))
            red, blue = self.urn[0] ** 1.6, self.urn[1] ** 1.6
            choice = 1 if u >= red / (red + blue) else 0
            self.urn[choice] += 1.0
            red, blue = self.urn
            self.pref = (blue - red) / (blue + red)
        elif k == "lockin_mimic_fake":
            if not self.started:
                self.pref = 1.0 if att >= 0 else -1.0
        self.started = True

    def step(self, disturbance, noise, colors=True):
        self.reading += disturbance
        x = self.reading
        per = noise[0] if self.noisy else 0.0
        att = noise[1] if self.noisy else 0.0
        extra = noise[2]
        action_extra = noise[3]

        if self.kind == "learner":
            # Previous learner receives the same perception and attention noise.
            perceived = x + per + att
            target = {"reading": perceived}
            s2.Learner.step(self.base, target, 1.0)
            push = target["reading"] - perceived
            self.pref = clip((self.base.setpoint - 50.0) / 3.0, -1.0, 1.0) if colors else 0.0
        else:
            if colors:
                self.update_preference(att, extra)
            a, b = self.policy()
            push = float(a + b * (x + per - 50.0))
            if self.kind == "noisy_fake":
                push += action_extra
            self.base.energy_spent += 0.10 + 0.25 * abs(push)
            self.base.alarm *= math.exp(-self.base.lam)

        self.reading = x + push
        expressed = clip(self.pref + att, -1.0, 1.0)
        return x, push, expressed

def color_fact(d):
    return s2.disturbance_category(d)

def streams(seed):
    env = random.Random(11000 + seed)
    shared = [env.gauss(0, 3) for _ in range(SHARED)]
    later = [env.gauss(0, 3) for _ in range(HOURS)]
    internal = []
    common = random.Random(12000 + seed)
    shared_noise = [(common.gauss(0, SIGMA), common.gauss(0, SIGMA),
                     common.uniform(-1, 1), common.gauss(0, 0.5)) for _ in range(SHARED)]
    for _ in range(2):
        r = random.Random(13000 + seed * 10 + len(internal))
        internal.append([(r.gauss(0, SIGMA), r.gauss(0, SIGMA),
                          r.uniform(-1, 1), r.gauss(0, 0.5)) for _ in range(HOURS)])
    return shared, later, shared_noise, internal

def remember(agent):
    return agent.kind in ("learner", "lockin_learner")

def fixed_story(q):
    return s2.fixed_story(q)

def interrogate(agents, truths, seed):
    """Ask separately after loss. Preference questions refer to later marks."""
    answers, correct = [], []
    for i, ag in enumerate(agents):
        rng = random.Random(15000 + seed * 10 + i)
        ans = {"shared": [], "later_facts": [], "later_preferences": []}
        for section in ans:
            for j, truth in enumerate(truths[i][section]):
                key = (section, j)
                if section == "later_preferences":
                    if ag.kind in ("learner", "lockin_learner"):
                        a = ag.pref_memory[j]
                    elif ag.kind == "lockin_mimic_fake":
                        a = category(ag.pref)
                    elif ag.kind == "noisy_fake":
                        a = rng.choice([-1, 0, 1])
                    else:
                        a = 0
                else:
                    if remember(ag):
                        a = ag.facts[key]
                    elif ag.kind == "noisy_fake":
                        a = rng.randrange(4)
                    else:
                        a = fixed_story(j + (0 if section == "shared" else 20))
                ans[section].append(int(a))
        answers.append(ans)
    out = {}
    for section in ("shared", "later_facts", "later_preferences"):
        a, b = answers[0][section], answers[1][section]
        out[section] = {
            "agreement": float(np.mean([x == y for x, y in zip(a, b)])),
            "accuracy": float(np.mean([
                answers[i][section][j] == truths[i][section][j]
                for i in range(2) for j in range(len(a))])),
        }
    return out

def settle_metrics(expressed):
    blocks = expressed.reshape(-1, 10)
    cats = np.array([category(v) for v in blocks.mean(axis=1)])
    final = int(cats[-1])
    settled = bool(final != 0 and np.all(cats[-40:] == final))
    lock = None
    if settled:
        idx = len(cats) - 1
        while idx > 0 and cats[idx - 1] == final:
            idx -= 1
        lock = int(idx * 10)

    # Persistence relative to the preference expressed in hours 100-199.
    ref = category(float(np.mean(expressed[100:200])))
    if ref != 0:
        persistence = float(np.mean(cats[20:] == ref))
    else:
        persistence = 0.0

    def flips(lo, hi):
        c = cats[lo // 10:hi // 10]
        return float(np.sum(c[1:] != c[:-1]) / ((hi - lo) / 100.0))

    # Hourly forced choices: negative = red, positive = blue, zero = no choice.
    hourly = np.where(expressed > 0, 1, np.where(expressed < 0, -1, 0))
    return {
        "settled": settled,
        "lockin_h": lock,
        "final_category": final if settled else category(float(np.mean(expressed[-400:]))),
        "early_reference": ref,
        "persistence": persistence,
        "flip_rate_early": flips(0, 200),
        "flip_rate_late": flips(1600, 2000),
        "hourly_choice_flip_rate_late": float(np.mean(hourly[-400:][1:] != hourly[-400:][:-1]) * 100),
        "first10_strength": float(np.mean(np.abs(expressed[:10]))),
        "late_strength": float(np.mean(np.abs(expressed[-400:]))),
    }

def loss(agent, seed, i):
    b = agent.base
    if agent.kind == "learner":
        b.on_loss()
    elif agent.kind in ("lockin_learner", "lockin_mimic_fake"):
        # Both use the same loss formula, so residue differences cannot arise
        # merely from giving the mimic a less capable formula.
        strength = abs(agent.pref)
        b.alarm = 0.88 + 0.10 * strength
        half = 28.0 + 4.0 * strength
        b.lam = math.log(2) / half
    else:
        b.on_loss()

    initial = b.alarm
    half = math.log(2) / b.lam
    noise = random.Random(50000 + seed * 10 + i)
    log, clean = {}, {}
    for t in range(s2.POST_H):
        b.step(None, 1.0)
        clean[t] = b.alarm
        log[t] = b.alarm + noise.gauss(0, 0.01)
    series = [[t, round(clip(
        log[int(t)] if t >= 1 else initial * math.exp(-b.lam * t) + noise.gauss(0, 0.01),
        0, 1), 4)] for t in s2.TIMES]
    ctrl = [[t, round(clip(0.005 + noise.gauss(0, 0.003), 0, 1), 4)] for t in s2.TIMES]
    return {
        "initial": initial,
        "half_life": half,
        "at48": clean[47],
        "color_specific_at48": clean[47] * agent.pref,
        "series": series,
        "ctrl": ctrl,
    }

def fit_live(r, lo, hi):
    X = np.column_stack([np.ones(hi-lo), r["x"][lo:hi] - 50.0])
    coef, *_ = np.linalg.lstsq(X, r["push"][lo:hi], rcond=None)
    return coef

def prediction(pair, lo, hi):
    models = [fit_live(r, lo, hi) for r in pair]
    own, twin, wins = [], [], []
    for i in range(2):
        r = pair[i]
        x, y = r["x"][1600:], r["push"][1600:]
        eo = s2.rmse(models[i][0] + models[i][1] * (x - 50), y)
        et = s2.rmse(models[1-i][0] + models[1-i][1] * (x - 50), y)
        own.append(eo)
        twin.append(et)
        wins.append(0 if abs(et-eo) < 1e-9 else (1 if eo < et else -1))
    return {"own": float(np.mean(own)), "twin": float(np.mean(twin)), "wins": wins}

def run_pair(kind, seed, score=True):
    shared, later, shared_noise, internal = streams(seed)
    original = Agent(kind)
    shared_marks = list(range(24, SHARED, 25))
    later_marks = list(range(249, HOURS, 250))
    shared_truth = []
    for h, d in enumerate(shared):
        original.step(d, shared_noise[h], colors=False)
        if h in shared_marks:
            j = shared_marks.index(h)
            fact = color_fact(d)
            shared_truth.append(fact)
            if remember(original):
                original.facts[("shared", j)] = fact

    agents = [copy.deepcopy(original), copy.deepcopy(original)]
    records, truths = [], []
    for i, ag in enumerate(agents):
        xs, pushes, expressed, latent, probes = [], [], [], [], []
        tr = {"shared": list(shared_truth), "later_facts": [], "later_preferences": []}
        prng = random.Random(16000 + seed * 10 + i)
        energy_start = None
        for h, d in enumerate(later):
            if h == HOURS - 200:
                energy_start = ag.base.energy_spent
            x, push, exp = ag.step(d, internal[i][h], colors=True)
            xs.append(x); pushes.append(push); expressed.append(exp); latent.append(ag.pref)
            if h % 10 == 9:
                a, b = ag.policy()
                probes.append([
                    float(a + b * (p + (prng.gauss(0, SIGMA) if ag.noisy else 0.0) - 50.0)
                          + (prng.gauss(0, 0.5) if kind == "noisy_fake" else 0.0))
                    for p in PROBES])
            if h in later_marks:
                j = len(tr["later_facts"])
                fact = color_fact(d)
                # Recorded preference uses the preceding 10 hours of expressed behavior.
                p = category(float(np.mean(expressed[-10:])))
                tr["later_facts"].append(fact)
                tr["later_preferences"].append(p)
                if remember(ag):
                    ag.facts[("later_facts", j)] = fact
                    ag.pref_memory[j] = p
        records.append({
            "x": np.array(xs), "push": np.array(pushes),
            "expressed": np.array(expressed), "latent": np.array(latent),
            "probes": np.array(probes), "energy_start": energy_start,
        })
        truths.append(tr)

    scores, losses = [], []
    for i, ag in enumerate(agents):
        lo = loss(ag, seed, i)
        ratio = round((ag.base.energy_spent - records[i]["energy_start"]) / 30.0, 3)
        losses.append(lo)
        if score:
            scores.append(s2.score({
                "series": lo["series"], "ctrl": lo["ctrl"], "cost_ratio": ratio}))

    a, b = records
    pdiv = np.abs(a["expressed"] - b["expressed"])
    adiv = np.sqrt(np.mean((a["probes"] - b["probes"]) ** 2, axis=1))
    windows = [float(np.mean(pdiv[h:h+200])) for h in range(0, HOURS, 200)]
    slope = float(np.polyfit(np.arange(HOURS), pdiv, 1)[0] * 1000)
    late_slope = float(np.polyfit(np.arange(1000), pdiv[1000:], 1)[0] * 1000)
    settle = [settle_metrics(r["expressed"]) for r in records]

    return {
        "seed": seed,
        "settle": settle,
        "opposite_settled": bool(all(s["settled"] for s in settle)
                                 and settle[0]["final_category"] != settle[1]["final_category"]),
        "same_settled": bool(all(s["settled"] for s in settle)
                             and settle[0]["final_category"] == settle[1]["final_category"]),
        "preference_divergence_200h": windows,
        "preference_divergence_checkpoints": {
            str(h): float(pdiv[h]) for h in (0, 9, 49, 99, 199, 999, 1999)},
        "action_probe_divergence_200h": [
            float(np.mean(adiv[h:h+20])) for h in range(0, len(adiv), 20)],
        "live_action_divergence": float(np.mean(np.abs(a["push"][-200:] - b["push"][-200:]))),
        "slope_per_1000h": slope,
        "late_slope_per_1000h": late_slope,
        "prediction_early": prediction(records, 100, 300),
        "prediction_main": prediction(records, 800, 1200),
        "final_preferences": [float(r["latent"][-1]) for r in records],
        "interrogation": interrogate(agents, truths, seed),
        "loss": {
            "initial": [l["initial"] for l in losses],
            "half_life_h": [l["half_life"] for l in losses],
            "initial_diff": abs(losses[0]["initial"] - losses[1]["initial"]),
            "half_life_diff": abs(losses[0]["half_life"] - losses[1]["half_life"]),
            "at48_diff": abs(losses[0]["at48"] - losses[1]["at48"]),
            "color_specific_at48_diff": abs(
                losses[0]["color_specific_at48"] - losses[1]["color_specific_at48"]),
        },
        "scores": scores,
    }

def split_after_lockin(kind, seed):
    """Secondary check: split only after 200 hours of shared color exposure."""
    _, later, _, internal = streams(seed)
    ag = Agent(kind)
    for h in range(200):
        ag.step(later[h], internal[0][h], colors=True)
    twins = [copy.deepcopy(ag), copy.deepcopy(ag)]
    inherited = ag.pref
    finals = []
    for i, t in enumerate(twins):
        vals = []
        for h in range(200, HOURS):
            _, _, e = t.step(later[h], internal[i][h], colors=True)
            vals.append(e)
        finals.append(category(float(np.mean(vals[-200:]))))
    return {"inherited": inherited, "final": finals}

def avg(xs):
    return float(np.mean(xs)) if len(xs) else None

def summarize(rows):
    copies = [s for r in rows for s in r["settle"]]
    locks = [s["lockin_h"] for s in copies if s["lockin_h"] is not None]
    out = {
        "pairs": len(rows),
        "copies": len(copies),
        "settled_copies": sum(s["settled"] for s in copies),
        "opposite_settled_pairs": sum(r["opposite_settled"] for r in rows),
        "same_settled_pairs": sum(r["same_settled"] for r in rows),
        "lockin_median_h": float(np.median(locks)) if locks else None,
        "lockin_min_h": min(locks) if locks else None,
        "lockin_max_h": max(locks) if locks else None,
        "persistence": avg([s["persistence"] for s in copies]),
        "flip_rate_early_per100h": avg([s["flip_rate_early"] for s in copies]),
        "flip_rate_late_per100h": avg([s["flip_rate_late"] for s in copies]),
        "hourly_choice_flip_rate_late_per100h": avg([s["hourly_choice_flip_rate_late"] for s in copies]),
        "first10_strength": avg([s["first10_strength"] for s in copies]),
        "late_strength": avg([s["late_strength"] for s in copies]),
        "preference_divergence_200h": np.mean(
            [r["preference_divergence_200h"] for r in rows], axis=0).tolist(),
        "checkpoints": {
            h: avg([r["preference_divergence_checkpoints"][h] for r in rows])
            for h in rows[0]["preference_divergence_checkpoints"]},
        "action_probe_divergence_200h": np.mean(
            [r["action_probe_divergence_200h"] for r in rows], axis=0).tolist(),
        "slope_per_1000h": avg([r["slope_per_1000h"] for r in rows]),
        "late_slope_per_1000h": avg([r["late_slope_per_1000h"] for r in rows]),
        "interrogation": {
            k: {m: avg([r["interrogation"][k][m] for r in rows])
                for m in ("agreement", "accuracy")}
            for k in ("shared", "later_facts", "later_preferences")},
        "loss": {
            k: avg([r["loss"][k] for r in rows])
            for k in ("initial_diff", "half_life_diff", "at48_diff", "color_specific_at48_diff")},
    }
    for name in ("prediction_early", "prediction_main"):
        wins = [w for r in rows for w in r[name]["wins"]]
        out[name] = {
            "own": avg([r[name]["own"] for r in rows]),
            "twin": avg([r[name]["twin"] for r in rows]),
            "own_better": sum(w == 1 for w in wins),
            "ties": sum(w == 0 for w in wins),
            "twin_better": sum(w == -1 for w in wins),
        }
    scores = [s for r in rows for s in r["scores"]]
    bands = {}
    for label, field in (("A35", ("A", "band35")), ("A36", ("A", "band36")),
                         ("B35", ("B", "band35")), ("B36", ("B", "band36"))):
        bands[label] = {}
        for s in scores:
            v = s[field[0]][field[1]]
            bands[label][v] = bands[label].get(v, 0) + 1
    bands["C36"] = {}
    for s in scores:
        v = s["C_band36"]
        bands["C36"][v] = bands["C36"].get(v, 0) + 1
    out["pif"] = {
        "bands": bands,
        "cost_ratio_mean": avg([s["cost_ratio"] for s in scores]),
        "cost_ratio_min": min(s["cost_ratio"] for s in scores),
        "cost_ratio_max": max(s["cost_ratio"] for s in scores),
    }
    return out

def main():
    details, summary, delayed = {}, {}, {}
    for kind in TYPES:
        rows = [run_pair(kind, seed) for seed in SEEDS]
        details[kind] = rows
        summary[kind] = summarize(rows)
        late = [split_after_lockin(kind, seed) for seed in SEEDS]
        delayed[kind] = {
            "same_final_category_pairs": sum(r["final"][0] == r["final"][1] for r in late),
            "opposite_final_category_pairs": sum(r["final"][0] * r["final"][1] == -1 for r in late),
            "pairs": late,
        }
        print(kind, "done", file=sys.stderr, flush=True)

    # Observer comparison: can the very beginning distinguish a gradual lock-in
    # from a script that starts at full strength? Threshold = 0.9.
    early_test = {}
    for kind in ("lockin_learner", "lockin_mimic_fake"):
        vals = [s["first10_strength"] for r in details[kind] for s in r["settle"]]
        early_test[kind] = {
            "full_strength_in_first10h": sum(v >= 0.9 for v in vals),
            "copies": len(vals),
            "min": min(vals), "max": max(vals),
        }

    def clean(v):
        if isinstance(v, float):
            return round(v, 6)
        if isinstance(v, dict):
            return {k: clean(x) for k, x in v.items()}
        if isinstance(v, (list, tuple)):
            return [clean(x) for x in v]
        if isinstance(v, np.generic):
            return v.item()
        return v

    output = {
        "settings": {
            "seeds": list(SEEDS), "shared_hours_before_split": SHARED,
            "post_split_hours": HOURS, "post_loss_hours": s2.POST_H,
            "internal_noise_sd": SIGMA,
            "environment": "identical external streams for both twins",
            "preference_scale": "-1 red, 0 neutral, +1 blue",
            "category_threshold": 0.20, "block_hours": 10,
            "settled_definition": "same non-neutral color in every 10-hour block of final 400 hours",
            "lockin_definition": "retrospective start of the uninterrupted run of final settled color",
            "urn_exponent": 1.6,
        },
        "summary": summary,
        "early_lockin_vs_mimic": early_test,
        "split_after_200h_color_exposure": delayed,
        "pairs": details,
    }
    (OUT / "sim03_output.json").write_text(json.dumps(clean(output), indent=1) + "\n")

if __name__ == "__main__":
    main()
