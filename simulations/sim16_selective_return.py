"""Sim16 follow-up: larger returns from reciprocation, and additional seeds.

Run from the repository root:
    python3 simulations/sim16_selective_return.py
    python3 simulations/sim16_selective_return.py --replicate
    python3 simulations/sim16_selective_return_analyze.py
The analysis also needs the baseline seeds 0-3 from sim16_neighbor_payoff.py.
"""
import argparse, sys
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import sim16_neighbor_payoff as base

CONDITIONS = ("recip_bonus", "selective_loss")

def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--replicate", action="store_true",
                        help="run baseline and reciprocation-bonus conditions on new seeds 4-7")
    args = parser.parse_args()
    if args.replicate:
        jobs = [(c, s) for s in range(4, 8) for c in ("baseline", "recip_bonus")]
    else:
        jobs = [(c, s) for s in range(4) for c in CONDITIONS]
    base.run_jobs(jobs, base.selective_job)

if __name__ == "__main__":
    main()
