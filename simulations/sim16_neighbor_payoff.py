"""Sim16 follow-up: does making neighbor help beneficial restore a positive history effect?

Run from the repository root:
    python3 simulations/sim16_neighbor_payoff.py
    python3 simulations/sim16_neighbor_payoff_analyze.py
Uses the draft PR #7 scorer pinned to d7dbbb2 through sim16's loader.
"""
import os, sys, json, time, inspect, types, hashlib
from pathlib import Path
from multiprocessing import Pool

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
OUT = HERE / "output" / "sim16_neighbor_payoff"
SELECTIVE_OUT = HERE / "output" / "sim16_selective_return"
sys.dont_write_bytecode = True
for k in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ[k] = "1"
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
if str(REPO) not in sys.path:
    sys.path.insert(1, str(REPO))

CONDITIONS = ("baseline", "direct_return", "neighbor_health", "no_burns")

def replace_once(src, old, new):
    if src.count(old) != 1:
        raise RuntimeError(f"Expected one match for: {old!r}, found {src.count(old)}")
    return src.replace(old, new)

def load(selective=False):
    dst = SELECTIVE_OUT if selective else OUT
    dst.mkdir(parents=True, exist_ok=True)
    # The original module creates its output directory on import. Redirect it
    # by loading a separate copy whose HERE still points at the repository.
    path = REPO / "simulations" / "sim16_dual_kingdoms.py"
    src = path.read_text()
    src = replace_once(src, "OUT = HERE / \"output\"  # raw JSON goes here (gitignored)", f"OUT = Path({str(dst)!r})")
    mod = types.ModuleType("sim16_variant")
    mod.__file__ = str(path)
    sys.modules["sim16_variant"] = mod
    exec(compile(src, str(path), "exec"), mod.__dict__)

    sim = inspect.getsource(mod.simulate)
    sim = replace_once(sim, "    directed = np.zeros((n, n))\n",
                       "    directed = np.zeros((n, n))\n    tracked_health = np.ones((n, 2))\n")
    sim = replace_once(sim, "            np.add.at(resources, partner[helped], HELP_GIFT)\n",
        """            np.add.at(resources, partner[helped], HELP_GIFT)
            if MODE == "direct_return":
                resources += np.where(helped, DIRECT_RETURN, 0.0)
            if MODE == "neighbor_health":
                tracked_health[idx[meet], sl[meet]] = np.clip(
                    tracked_health[idx[meet], sl[meet]] + np.where(helped[meet], 0.12, -0.012), 0, 1)
""")
    sim = replace_once(sim, "    fitness = np.where(alive, np.maximum(resources, 0) * factor, 0.0)\n",
        """    fitness = np.where(alive, np.maximum(resources, 0) * factor, 0.0)
    if MODE == "neighbor_health":
        fitness += np.where(alive & (roles == "farmer"), 0.35 * tracked_health.mean(axis=1), 0.0)
""")
    if selective:
        sim = replace_once(sim, "            recip = can\n",
            """            recip = can
            if MODE in ("recip_bonus", "selective_loss"):
                resources += np.where(recip, 0.30, 0.0)
            if MODE == "selective_loss":
                extra_loss = np.minimum(0.15, np.maximum(resources, 0.0))
                resources -= np.where(helped & burn, extra_loss, 0.0)
""")
    mod.MODE = "baseline"
    mod.DIRECT_RETURN = 0.12
    exec(compile(sim, str(path), "exec"), mod.__dict__)

    evo = inspect.getsource(mod.evolve)
    a = "        ev = s8.evaluate_genome(np.concatenate([care[i], [0.0, 0.0]]), seed=i + 5*run_id)\n        tests.append(ev)"
    evo = replace_once(evo, a, "        pass  # Legacy evaluations are not used by this follow-up.")
    evo = replace_once(evo, '"legacy": legacy_summary(tests, roles),\n', '"legacy": None,\n')
    exec(compile(evo, str(path), "exec"), mod.__dict__)
    return mod

def load_pinned_scorer(m):
    override = os.environ.get("PIF_PR7_SCORER")
    if override and hashlib.sha256(Path(override).read_bytes()).hexdigest() != m.PR7_SHA256:
        raise RuntimeError("PIF_PR7_SCORER does not match draft PR #7 at commit " + m.PR7_COMMIT)
    return m.load_pr7()

def job(args):
    return run_job(args, selective=False)

def selective_job(args):
    return run_job(args, selective=True)

def run_job(args, selective):
    mode, seed = args
    start = time.time()
    dst = SELECTIVE_OUT if selective else OUT
    m = load(selective=selective)
    import numpy as np
    m.MODE = mode
    if mode == "no_burns":
        m.TRAIT_BURN = np.zeros(3)
    run, state = m.evolve("B_medium", seed, mind="dual", social=True)
    genomes, roles, bonded, kingdoms, plots = state
    roles = np.array(roles, dtype=object)
    pr7 = load_pinned_scorer(m)
    if selective:
        np.savez(dst / f"{mode}_{seed}_genomes.npz", genomes=genomes, roles=np.asarray(roles, dtype=str))
    out = {"mode": mode, "seed": seed, "probes": {}}
    for name, control in [("dual", None)] + [(c, c) for c in m.CONTROLS]:
        rows = m.probe_agents(genomes, roles, "dual", 55000 + 101 * seed + len(name), control)
        scored = m.score_agents(rows, pr7)
        out["probes"][name] = {
            "summary": m.probe_summary(rows),
            "pif": m.summarize_scores(scored),
            "rows": rows, "scored": scored,
        }
    life = m.simulate(genomes, kingdoms, roles, plots, "B_medium", seed=770000 + seed,
                      bonded=bonded, mind="dual", social=True)
    out["life_social"] = life["social"]
    out["late_social"] = [h["social"] for h in run["history"][-15:]]
    dg = genomes[:, m.BASE_SIZE+m.NM+m.NFE+m.NI:m.BASE_SIZE+m.NM+m.NFE+m.NI+m.ND]
    farmers = roles == "farmer"
    out["genes"] = {g: float(dg[farmers, m.DG[g]].mean())
                    for g in ("b_bias", "b_need", "b_familiar", "b_recip", "b_burned_with", "s_bias", "s_burned")}
    out["seconds"] = time.time() - start
    cleaned = m.s4.clean(m.jsonable(out))
    (dst / f"{mode}_{seed}.json").write_text(json.dumps(cleaned))
    print(mode, seed, round(out["seconds"], 1), flush=True)
    return mode, seed

def run_jobs(jobs, worker=job):
    with Pool(min(8, max(1, os.cpu_count() or 1), len(jobs))) as p:
        p.map(worker, jobs, chunksize=1)

if __name__ == "__main__":
    jobs = [(c, s) for s in range(4) for c in CONDITIONS]
    run_jobs(jobs)
