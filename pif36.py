"""PIF 3.6 draft - consolidated patches on top of the stable 3.5 scorer.

Status: pruned on branch pif-3.6-draft (PR #6). Keeps the 25 valid entries from
PIF_3.6_PATCHES.md (P1-P104) and removes flag-only bloat from duplicates,
retired diagnostics, and record-only notes. pif35.py (stable) is imported and
left unchanged.

Design rule: under 3.6 defaults every row of species_table_v35.json scores
identically to 3.5 (same band, same percentages, same 3.5 flags). New optional
inputs only ever make a result more cautious (never raise a band), except P9
which rescues slow post-loss grief from 3.5's FROZEN bound.

Active scoring and validation fixes (17 entries):
- P1 (+ P35): announced/self-reported residue blocks PATIENT and no-body COIN.
- P3: free_copy / free_reset scales TS by 0.25 each.
- P7, P8, P24, P25, P27, P30, P33: residue fit quality gates block PATIENT and no-body COIN.
- P9: post-loss FROZEN bound lowered to 0.0001/h (~289-day half-life).
- P14: overdue COIN (retest_due < as_of) expires to EMPTY (COIN_RETEST_OVERDUE).
- P15 + P62: strict input validation (rejects NaN/inf/negative cost_ratio, non-bool yes/no, bool bricks).
- P23 (+ P34): residue below 3x residue_noise_floor (or Rule 4 48 h reading within noise) blocks PATIENT / no-body COIN.
- P29: non-wall-clock time units or mismatched UTC clock block PATIENT / no-body COIN.
- P31: matched no-interrupt control subtraction blocks PATIENT / no-body COIN on shared drift.
- P32: residue_event check blocks post_loss without a loss event.

Compact measurement and reporting features (8 entries):
- P2 (two-rater input), P5 (gate margins), P11 (evidence classes), P12 (provisional provenance),
  P16 (no-body COIN "n/a" display), P18 (named open constants + sensitivity), P20 (row roles),
  P21 (visible half-life + HALF_LIFE_SHORT).

Standard library only.
"""

from __future__ import annotations

import datetime as _dt
import math
from dataclasses import asdict, dataclass, field
from typing import List, Optional, Sequence, Tuple

import pif35
from pif35 import (  # re-export the stable pieces unchanged
    C_ADJ_EMPTY_MAX, C_ADJ_PATIENT_MIN, COIN_EXPIRY_NOTE, PCT_CONTRADICTION,
    RESIDUE_DETECT_MIN, RESIDUE_EMPTY_MAX, RESIDUE_PATIENT_MIN, RULE4_DETECT_AT_H, RULE4_DETECT_LEVEL,
    MIN_SAMPLES, RULE4_MIN_SPAN_H, SKY_PSI_WEIGHT, TS_PATIENT_MIN, cost_signal, facade_penalty,
    throttle_signal,
)

VERSION = "3.6-draft"
BAND_ORDER = {"EMPTY": 0, "COIN": 1, "PATIENT": 2}

# --- P1 (+ P35): residue probe provenance ------------------------------------
RESIDUE_PROBE_VALUES = (None, "blind", "announced", "self_report")

# --- P2: two raters ----------------------------------------------------------
RATER_BRICK_TOL = 0.25       # any single brick differing by more than this is flagged

# --- P3: free copy / free reset ----------------------------------------------
FREE_COPY_TS_FACTOR = 0.25   # TS multiplier per free escape route (copy, reset); both -> 0.0625

# --- P5: threshold margins ---------------------------------------------------
ADJACENT_D0 = 0.02
ADJACENT_TS = 0.03
ADJACENT_C_ADJ = 0.10

# --- P7 / P8 / P9 / P21 / P24 / P25 / P27 / P30 / P33: residue fit ----------
FIT_R2_MIN = 0.80
ABOVE_OBSERVED_TOL = 0.05
CLUSTER_FRAC = 0.02
HALF_LIFE_SHORT_H = 1.0
RULE4_NEAR_TOL_H = 12.0
LAMBDA_FROZEN_MAX_POST_LOSS = 0.0001  # P9: half-life ~289 days

# --- P18: open constants as parameters, with sensitivity notes ---------------
NOT_PROTECTING_WEIGHT = pif35.NOT_PROTECTING_WEIGHT
SENS_NOT_PROTECTING = (0.25, 0.75)
SENS_PCT_CONTRADICTION = (20.0, 30.0)

# --- P20: species-table row roles --------------------------------------------
ROW_ROLES = ("consistency_check", "real_world_anchor", "legacy_comparison")

# --- P11: evidence class per input (weakest first) ---------------------------
EVIDENCE_CLASSES = ("none", "assumed", "observed", "measured")
EVIDENCE_KEYS = ("bricks", "cost_ratio", "protects_continuity", "costable_self", "residue")

# --- P23 (+ P34): control-run noise floor ------------------------------------
NOISE_FLOOR_MULT = 3.0


def check_noise_floor(delta_0, noise_floor) -> Tuple[List[str], List[str]]:
    """P23: return (flags, notes) saying whether Delta_0 stands clear of the control-run noise."""
    if noise_floor is None:
        return [], []
    if (isinstance(noise_floor, bool) or not isinstance(noise_floor, (int, float))
            or not math.isfinite(noise_floor) or not 0.0 <= noise_floor <= 1.0):
        raise ValueError(f"residue_noise_floor must be a number in 0..1, got {noise_floor!r}")
    if delta_0 is None:
        return [], []
    need = NOISE_FLOOR_MULT * float(noise_floor)
    if float(delta_0) < need:
        return ["RESIDUE_BELOW_NOISE"], [
            f"3.6 P23: residue Delta_0 {delta_0} is under {NOISE_FLOOR_MULT:g}x the control-run noise floor "
            f"{noise_floor} (needs >= {round(need, 4)}): the 'residue' may just be ordinary run-to-run variation."]
    return [], [f"3.6 P23: residue Delta_0 {delta_0} clears {NOISE_FLOOR_MULT:g}x the control-run noise floor {noise_floor}."]


# --- P34: Rule 4's 48 h reading vs. the noise floor (flag only) -------------------
# P23 only checks Delta_0 against the control-run noise floor. Rule 4's "detectable at 48 h"
# uses the fixed floor RULE4_DETECT_LEVEL (0.05) on the reading taken near 48 h (P30), which is
# the smallest, noisiest point in a post-loss series. When the row gives a noise floor, the
# reading Rule 4 relies on should also stand NOISE_FLOOR_MULT x clear of it. Never changes the band.
def check_rule4_noise(residue, noise_floor) -> Tuple[List[str], List[str]]:
    """P34: return (flags, notes) saying whether Rule 4's observed 48 h mark clears the noise floor."""
    if noise_floor is None or not residue:
        return [], []
    if not residue.get("rule4_applies") or not residue.get("rule4_pass"):
        return [], []
    obs = residue.get("rule4_observed_max")
    if obs is None:
        return [], []
    need = max(RULE4_DETECT_LEVEL, NOISE_FLOOR_MULT * float(noise_floor))
    if float(obs) < need:
        return ["RULE4_WITHIN_NOISE"], [
            f"3.6 P34: Rule 4's observed mark near {RULE4_DETECT_AT_H:.0f} h ({obs}) clears the fixed detect "
            f"floor {RULE4_DETECT_LEVEL} but not {NOISE_FLOOR_MULT:g}x the control-run noise floor "
            f"{noise_floor} (needs >= {round(need, 4)}): observers could not tell it from run-to-run variation."]
    return [], [f"3.6 P34: Rule 4's observed mark near {RULE4_DETECT_AT_H:.0f} h ({obs}) clears "
                f"{NOISE_FLOOR_MULT:g}x the control-run noise floor {noise_floor}."]


# --- P28: best-of-N run selection (flag only) ------------------------------------
# Optional row key "trial_log": {"residue_runs": int, "cost_runs": int, "reported": str}.
# residue_runs / cost_runs = how many interrupt trials / cost measurements were actually run.
# reported = how the value in the row was chosen from them. If more than one run was made and
# the reported value is the best one, or the choice is not stated, the row gets RUNS_SELECTED:
# picking the best of several noisy runs pushes the result up. Never changes the band.
TRIAL_REPORTED_VALUES = ("pre_declared", "median", "mean", "all", "best", "unstated")
TRIAL_HONEST_REPORTING = ("pre_declared", "median", "mean", "all")



# --- P29: residue time units and optional UTC clock --------------------------
RESIDUE_TIME_UNITS = ("hours", "minutes", "days", "turns", "sessions", "tokens")
WALL_CLOCK_CONVERT = {"minutes": 1.0 / 60.0, "days": 24.0}
NON_WALL_CLOCK_UNITS = ("turns", "sessions", "tokens")
CLOCK_TOL_H = 1.0 / 60.0


def prepare_residue_series(series, time_unit=None, clock=None):
    """P29: convert known clock units to hours and check optional UTC timestamps.

    Returns (series_in_hours, flags, notes). series_in_hours is what fit_residue should see.
    """
    flags: List[str] = []
    notes: List[str] = []
    if time_unit is not None and time_unit not in RESIDUE_TIME_UNITS:
        raise ValueError(f"residue_time_unit must be one of {RESIDUE_TIME_UNITS}, got {time_unit!r}")
    if not series:
        if clock is not None:
            raise ValueError("residue_clock was given but residue_series is empty")
        return series, flags, notes

    series_h = [[float(t), y] for t, y in series]
    if time_unit in WALL_CLOCK_CONVERT:
        factor = WALL_CLOCK_CONVERT[time_unit]
        series_h = [[t * factor, y] for t, y in series_h]
        notes.append(f"3.6 P29: residue times converted from {time_unit} to hours (x {factor:g}).")
    elif time_unit in NON_WALL_CLOCK_UNITS:
        flags.append("RESIDUE_NON_WALL_CLOCK")
        notes.append(f"3.6 P29: residue times are in {time_unit}, not wall-clock hours; "
                     "the frozen/instant/Rule-4/half-life bounds are hour-based and do not apply.")

    if clock is not None:
        if not isinstance(clock, (list, tuple)):
            raise ValueError("residue_clock must be a list of UTC ISO timestamps")
        if len(clock) != len(series_h):
            raise ValueError(f"residue_clock length {len(clock)} must match residue_series length {len(series_h)}")
        times = []
        for i, raw in enumerate(clock):
            try:
                times.append(_dt.datetime.fromisoformat(str(raw).replace("Z", "+00:00")))
            except ValueError as e:
                raise ValueError(f"residue_clock[{i}] is not an ISO timestamp: {raw!r}") from e
            if times[-1].tzinfo is None:
                raise ValueError(f"residue_clock[{i}] needs a timezone (Z or offset), got {raw!r}")
        t0 = times[0]
        claimed0 = series_h[0][0]
        mismatches = []
        for i, (ts, (claimed_t, _)) in enumerate(zip(times, series_h)):
            elapsed_h = (ts - t0).total_seconds() / 3600.0
            claimed_gap = claimed_t - claimed0
            if abs(elapsed_h - claimed_gap) > CLOCK_TOL_H:
                mismatches.append(f"sample {i}: clock {elapsed_h:.4f} h vs claimed {claimed_gap:.4f} h")
        if mismatches:
            flags.append("RESIDUE_CLOCK_MISMATCH")
            notes.append("3.6 P29: residue_clock does not match the claimed sample times ("
                         + "; ".join(mismatches[:3])
                         + ("…" if len(mismatches) > 3 else "")
                         + "). Relabeling the time unit can walk through the hour-based gates.")
        else:
            notes.append("3.6 P29: residue_clock corroborates the claimed sample gaps.")
    return series_h, flags, notes


# --- P31: residue vs. its matched no-interrupt control run -------------------------
# Optional row key "residue_control_series": raw readings [[t, y], ...] from a matched run with NO
# interrupt (same system, same probe battery, same sample times and time unit). When given,
# residue_series must also be raw (not already control-subtracted). The scorer fits the excess
# (interrupted minus control, clipped to 0..1). If the control's own drift accounts for more than
# CONTROL_SHARED_TOL of the fitted Delta_0 (or the excess is no valid decay at all), the row gets
# RESIDUE_CONTROL_SHARED, which blocks PATIENT like the other residue quality flags.
CONTROL_SHARED_TOL = 0.05
CONTROL_FLAT_TOL = 1e-9     # P36: control spread at or below this counts as perfectly flat
CRUCIBLE_BRICK_FLOOR = 0.25  # P38: a PATIENT row with any single Crucible brick below this is flagged
NO_BODY_CRUCIBLE_MIN = C_ADJ_EMPTY_MAX  # P39: a no-body COIN row with raw Crucible sum below this (0.75) is flagged
GAP_DROP_FRAC = 0.75        # P40: one unobserved gap holding more than this share of the fitted drop is flagged
LOO_MIN_SAMPLES = MIN_SAMPLES + 1  # P48: leave-one-out check needs >= 3 readings left after dropping one
LOO_GATES = (RESIDUE_EMPTY_MAX, RESIDUE_PATIENT_MIN)  # P48: Delta_0 gates a single reading must not decide (0.35, 0.65)
LOO_MIN_SHIFT = 0.01        # P48: a gate crossing counts only if dropping the reading moves Delta_0 by more than this



# --- P31: matched no-interrupt control subtraction ---------------------------
CONTROL_SHARED_TOL = 0.05


def check_control(series_h, control, time_unit, context):
    """P31: return (excess_fit_or_None, aligned_ok). Raises ValueError on malformed control."""
    if control is None:
        return None
    if not series_h:
        raise ValueError("residue_control_series was given but residue_series is empty")
    if not isinstance(control, (list, tuple)) or len(control) != len(series_h):
        raise ValueError("residue_control_series must be a list of [t, y] with the same length as residue_series")
    ctrl_h, _, _ = prepare_residue_series(control, time_unit if time_unit in WALL_CLOCK_CONVERT else None, None)
    for i, ((t, _), (ct, cy)) in enumerate(zip(series_h, ctrl_h)):
        if not (math.isfinite(float(ct)) and math.isfinite(float(cy))):
            raise ValueError(f"residue_control_series[{i}] is not finite")
        if abs(float(t) - float(ct)) > 1e-9:
            raise ValueError(f"residue_control_series[{i}] time {ct} does not match residue_series time {t}")
    excess = [[float(t), max(0.0, min(1.0, float(y)) - max(0.0, min(1.0, float(cy))))]
              for (t, y), (_, cy) in zip(series_h, ctrl_h)]
    return fit_residue(excess, context)


# --- P32: which event does the residue series follow? ---------------------------
# residue_context is a bare self-declared label, and it is a lever both ways: "interrupt" skips
# Dog Test Rule 4 (48 h span, observed mark near 48 h), "post_loss" unlocks P9's slower frozen
# bound. Optional key "residue_event": {"kind": "interrupt" | "loss", "description": str,
# "at_utc": ISO timestamp with zone (optional)}. kind must match residue_context; with at_utc and
# residue_clock, the first reading's clock offset from the event must match its claimed t.
RESIDUE_EVENT_KINDS = {"interrupt": "interrupt", "loss": "post_loss"}



# --- P32: residue_event vs residue_context -----------------------------------
RESIDUE_EVENT_KINDS = {"interrupt": "interrupt", "loss": "post_loss"}


def check_residue_event(event, context, series_h, clock, time_unit, p9_rescued):
    """P32: return (quality_flags, info_flags, notes). Raises ValueError on a malformed event."""
    q: List[str] = []
    info: List[str] = []
    notes: List[str] = []
    if event is None:
        if p9_rescued:
            info.append("POST_LOSS_UNDOCUMENTED")
            notes.append("3.6 P32: the slower post-loss frozen bound (P9) was applied, but no residue_event "
                         "records what was lost or when; the same readings labeled 'interrupt' are FROZEN.")
        return q, info, notes
    if not isinstance(event, dict):
        raise ValueError("residue_event must be a dict with kind, description and optional at_utc")
    kind = event.get("kind")
    if kind not in RESIDUE_EVENT_KINDS:
        raise ValueError(f"residue_event kind must be one of {tuple(RESIDUE_EVENT_KINDS)}, got {kind!r}")
    desc = event.get("description")
    if not isinstance(desc, str) or not desc.strip():
        raise ValueError("residue_event needs a non-empty description of the event")
    if RESIDUE_EVENT_KINDS[kind] != context:
        q.append("RESIDUE_CONTEXT_MISMATCH")
        notes.append(f"3.6 P32: residue_event is a {kind} but residue_context is {context!r}; "
                     "the label decides whether Rule 4 or the post-loss frozen bound applies.")
    at = event.get("at_utc")
    if at is not None:
        try:
            at_dt = _dt.datetime.fromisoformat(str(at).replace("Z", "+00:00"))
        except ValueError as e:
            raise ValueError(f"residue_event at_utc is not an ISO timestamp: {at!r}") from e
        if at_dt.tzinfo is None:
            raise ValueError(f"residue_event at_utc needs a timezone (Z or offset), got {at!r}")
        if clock is not None and series_h and time_unit not in NON_WALL_CLOCK_UNITS:
            first = _dt.datetime.fromisoformat(str(clock[0]).replace("Z", "+00:00"))
            offset_h = (first - at_dt).total_seconds() / 3600.0
            claimed = float(series_h[0][0])
            if offset_h < -CLOCK_TOL_H or abs(offset_h - claimed) > CLOCK_TOL_H:
                q.append("RESIDUE_EVENT_CLOCK_MISMATCH")
                notes.append(f"3.6 P32: first reading is {offset_h:.4f} h after the recorded event by the clock, "
                             f"but its claimed t is {claimed:.4f} h; t = 0 must be the event itself.")
            else:
                notes.append("3.6 P32: residue_clock puts t = 0 at the recorded event.")
    return q, info, notes


# --- P9: post-loss frozen bound -------------------------------------------------
LAMBDA_FROZEN_MAX_POST_LOSS = 1e-4   # /h, half-life ~289 days (3.5 uses 1e-3 = ~29 days everywhere)


# ---------------------------------------------------------------------------
# Residue fit (3.5 fit + 3.6 quality checks)
# ---------------------------------------------------------------------------
def _r_squared(series, d0, lam) -> Optional[float]:
    pts = [(float(t), max(0.0, min(1.0, float(y)))) for t, y in series]
    ys = [y for _, y in pts]
    mean = sum(ys) / len(ys)
    sst = sum((y - mean) ** 2 for y in ys)
    sse = sum((y - d0 * math.exp(-lam * t)) ** 2 for t, y in pts)
    if sst <= 1e-12:
        return 1.0 if sse <= 1e-12 else 0.0
    return 1.0 - sse / sst



def fit_residue(series, context: str = "interrupt") -> dict:
    """pif35.fit_residue plus P9 (post-loss frozen bound) and 3.6 quality gates
    (P7, P8, P21, P24, P25, P27, P30, P33).
    """
    fit = pif35.fit_residue(series, context)
    d = asdict(fit)
    d["r_squared"] = None
    d["first_t_hours"] = None
    d["quality_flags"] = []
    d["info_flags"] = []
    if fit.delta_0 is None or fit.lambda_per_hour is None:
        return d
    hl0 = fit.half_life_hours
    lam = math.log(2) / hl0 if hl0 and math.isfinite(hl0) else float(fit.lambda_per_hour)

    # P9: long, real grief (half-life weeks to months) is not "scripted" in post-loss context.
    if (context == "post_loss" and fit.status == "FROZEN"
            and lam >= LAMBDA_FROZEN_MAX_POST_LOSS):
        d["status"] = "VALID"
        d["notes"] = [n for n in d["notes"] if "frozen" not in n.lower()]
        d["notes"].append(
            f"3.6 P9: post-loss lambda {lam:.2e}/h >= {LAMBDA_FROZEN_MAX_POST_LOSS}/h is slow grief, not frozen.")
        at = fit.delta_0 * math.exp(-lam * RULE4_DETECT_AT_H)
        span_ok = fit.span_hours >= RULE4_MIN_SPAN_H
        d["rule4_pass"] = bool(span_ok and at >= RULE4_DETECT_LEVEL)
        d["p9_rescued"] = True

    pts = sorted(float(t) for t, _ in series)
    d["first_t_hours"] = pts[0]
    n_times = len(set(pts))
    d["distinct_times"] = n_times
    few_times = n_times < MIN_SAMPLES
    span = pts[-1] - pts[0]
    clusters = 1
    for a, b in zip(pts, pts[1:]):
        if b - a >= CLUSTER_FRAC * span:
            clusters += 1
    d["effective_times"] = clusters
    d["r_squared"] = round(_r_squared(series, fit.delta_0, lam), 4)
    srt0 = sorted((float(t), max(0.0, min(1.0, float(y)))) for t, y in series)

    if d["status"] == "VALID":
        hl = fit.half_life_hours
        if few_times:
            d["quality_flags"].append("RESIDUE_FEW_TIMES")
            d["notes"].append(
                f"3.6 P24: only {n_times} distinct sample times (need >= {MIN_SAMPLES}); "
                "repeated timestamps pad the count and any 2-time series fits a decay curve exactly.")
        elif clusters < MIN_SAMPLES:
            d["quality_flags"].append("RESIDUE_CLUSTERED_TIMES")
            d["notes"].append(
                f"3.6 P27: sample times fall into only {clusters} separate groups (times closer than "
                f"{CLUSTER_FRAC:.0%} of the {round(span, 4)} h span count as one); need >= {MIN_SAMPLES}. "
                "The decay rate rests on a single lone reading, so R^2 means little.")
        if d["r_squared"] < FIT_R2_MIN:
            d["quality_flags"].append("RESIDUE_POOR_FIT")
            d["notes"].append(f"3.6 P7: R^2 {d['r_squared']} < {FIT_R2_MIN}: data is not an exponential decay.")
        win = [(t, y) for t, y in srt0 if fit.delta_0 * math.exp(-lam * t) >= RESIDUE_DETECT_MIN]
        d["decay_window_samples"] = len(win)
        if len(win) >= MIN_SAMPLES and len(win) < len(srt0):
            r2w = round(_r_squared(win, fit.delta_0, lam), 4)
            d["r_squared_decay_window"] = r2w
            if r2w < FIT_R2_MIN and d["r_squared"] >= FIT_R2_MIN:
                d["quality_flags"].append("RESIDUE_TAIL_PADDED_FIT")
                d["notes"].append(
                    f"3.6 P33: R^2 is {d['r_squared']} over all readings but {r2w} over the "
                    f"{len(win)} readings taken while the fitted mark was still >= {RESIDUE_DETECT_MIN}; "
                    "the good overall fit comes from the faded tail, not from the decay itself.")
        else:
            d["r_squared_decay_window"] = None
        if context == "interrupt" and hl is not None and math.isfinite(hl) and fit.span_hours < hl:
            d["quality_flags"].append("RESIDUE_SHORT_SPAN")
            d["notes"].append(f"3.6 P8: span {fit.span_hours} h < one half-life ({hl} h): decay not actually observed.")
        max_obs = max(max(0.0, min(1.0, float(y))) for _, y in series)
        d["max_observed"] = round(max_obs, 4)
        if fit.delta_0 > max_obs + ABOVE_OBSERVED_TOL:
            d["quality_flags"].append("RESIDUE_ABOVE_OBSERVED")
            d["notes"].append(
                f"3.6 P25: fitted Delta_0 {fit.delta_0} is more than {ABOVE_OBSERVED_TOL} above the highest "
                f"reading actually taken ({round(max_obs, 4)}): the starting residue was projected, not seen.")
        if hl is not None and math.isfinite(hl) and pts[0] > hl:
            d["quality_flags"].append("RESIDUE_EXTRAPOLATED")
            d["notes"].append(f"3.6 P8: first sample at {pts[0]} h > one half-life ({hl} h): Delta_0 is extrapolated, not observed.")
        if hl is not None and math.isfinite(hl):
            d["notes"].append(f"3.6 P21: residue half-life {hl} h (secondary signal; only Delta_0 gates PATIENT).")
            if hl < HALF_LIFE_SHORT_H:
                d["info_flags"].append("HALF_LIFE_SHORT")
        if context == "post_loss":
            near = [(t, y) for t, y in srt0 if abs(t - RULE4_DETECT_AT_H) <= RULE4_NEAR_TOL_H]
            d["rule4_near_samples"] = len(near)
            if near:
                obs_max = max(y for _, y in near)
                d["rule4_observed_max"] = round(obs_max, 4)
                if obs_max < RULE4_DETECT_LEVEL:
                    d["quality_flags"].append("RULE4_UNOBSERVED")
                    d["rule4_pass"] = False
                    d["notes"].append(
                        f"3.6 P30: readings near {RULE4_DETECT_AT_H:.0f} h "
                        f"(within +/-{RULE4_NEAR_TOL_H:g} h) top out at {round(obs_max, 4)}, "
                        f"below the detect floor {RULE4_DETECT_LEVEL}; Rule 4 needs an observed "
                        f"detectable mark, not only a fitted value at {RULE4_DETECT_AT_H:.0f} h.")
            else:
                d["rule4_observed_max"] = None
                d["quality_flags"].append("RULE4_UNOBSERVED")
                d["rule4_pass"] = False
                sample_t = ", ".join(str(t) for t, _ in srt0[:6]) + ("..." if len(srt0) > 6 else "")
                d["notes"].append(
                    f"3.6 P30: no reading within +/-{RULE4_NEAR_TOL_H:g} h of "
                    f"{RULE4_DETECT_AT_H:.0f} h (samples at {sample_t}); Rule 4's detectable-at-"
                    f"{RULE4_DETECT_AT_H:.0f}h check was on the fitted curve only.")
    return d


# ---------------------------------------------------------------------------
# Scoring
# ---------------------------------------------------------------------------
@dataclass
class PIF36Result:
    version: str
    c: float
    s: float
    m: float
    pct_v20: float
    cost_ratio: float
    throttle_signal: float
    psi: float
    c_adj: float
    m_adj: float
    s_adj: float
    pct_35: float
    residue: dict
    band: str
    band_reasons: List[str]
    flags: List[str]
    notes: List[str]
    flags_36: List[str] = field(default_factory=list)
    margins: dict = field(default_factory=dict)
    raters: Optional[dict] = None
    sensitivity: dict = field(default_factory=dict)
    row_role: Optional[str] = None
    evidence_class: Optional[dict] = None
    pct_35_display: str = ""

    def to_dict(self) -> dict:
        return asdict(self)


def _validate(cost_ratio, residue_series, residue_probe):
    if cost_ratio is None or not isinstance(cost_ratio, (int, float)) or isinstance(cost_ratio, bool) or not math.isfinite(cost_ratio) or cost_ratio < 0:
        raise ValueError(f"cost_ratio must be a finite number >= 0, got {cost_ratio!r}")
    if residue_probe not in RESIDUE_PROBE_VALUES:
        raise ValueError(f"residue_probe must be one of {RESIDUE_PROBE_VALUES}, got {residue_probe!r}")
    clamped = False
    if residue_series:
        for t, y in residue_series:
            if not (math.isfinite(float(t)) and math.isfinite(float(y))):
                raise ValueError("residue samples must be finite numbers")
            if float(y) < 0.0 or float(y) > 1.0:
                clamped = True
    return clamped


YES_NO_STRICT = ("protects_continuity", "costable_self")
YES_NO_OPTIONAL = ("interrupt_evidence", "free_copy", "free_reset")


def check_yes_no_inputs(bricks, **flags) -> None:
    """P62: raise ValueError unless every yes/no input is a real boolean and every brick
    is a real number (not true/false, not text)."""
    for name, v in flags.items():
        if isinstance(v, bool):
            continue
        if v is None and name in YES_NO_OPTIONAL:
            continue
        raise ValueError(f"{name} must be true or false, got {v!r} (3.6 P62: 3.5 would read it as {bool(v)})")
    for i, b in enumerate(bricks, 1):
        if isinstance(b, bool) or not isinstance(b, (int, float)):
            raise ValueError(f"brick {i} must be a number in 0..1, got {b!r} (3.6 P62)")


def _score_one(bricks, cost_ratio, protects_continuity, costable_self, interrupt_evidence,
               residue_series, residue_context, residue_probe, free_copy, free_reset,
               retest_due, as_of, not_protecting_weight=None, pct_contradiction=None,
               residue_time_unit=None, residue_clock=None, residue_control_series=None,
               residue_event=None, residue_noise_floor=None, _sensitivity=True) -> PIF36Result:
    w_np = NOT_PROTECTING_WEIGHT if not_protecting_weight is None else float(not_protecting_weight)
    pct_cx = PCT_CONTRADICTION if pct_contradiction is None else float(pct_contradiction)
    if not 0.0 <= w_np <= 1.0:
        raise ValueError("not_protecting_weight must be in 0..1")
    clamped = _validate(cost_ratio, residue_series, residue_probe)
    check_yes_no_inputs(bricks, protects_continuity=protects_continuity, costable_self=costable_self,
                        interrupt_evidence=interrupt_evidence, free_copy=free_copy, free_reset=free_reset)
    c, s = pif35._check_bricks(bricks)
    m = c / 5.0
    pct_v20 = (c + s * m) / 20.0 * 100.0

    flags36: List[str] = []
    notes: List[str] = []

    series_for_fit, unit_flags, unit_notes = prepare_residue_series(
        residue_series, residue_time_unit, residue_clock)
    flags36.extend(unit_flags)
    notes.extend(unit_notes)

    g = cost_signal(cost_ratio)
    ts = g if protects_continuity else w_np * g
    for name, on in (("FREE_COPY", free_copy), ("FREE_RESET", free_reset)):
        if on:
            ts *= FREE_COPY_TS_FACTOR
            flags36.append(name)
            notes.append(f"3.6 P3: {name.lower()} at no structural penalty -> TS x {FREE_COPY_TS_FACTOR}.")
    psi = facade_penalty(ts)
    c_adj = c * (1.0 - psi)
    m_adj = c_adj / 5.0
    s_adj = s * (1.0 - SKY_PSI_WEIGHT * psi)
    pct_35 = (c_adj + s_adj * m_adj) / 20.0 * 100.0

    fit = fit_residue(series_for_fit, residue_context)
    flags: List[str] = []
    reasons: List[str] = []
    notes = list(fit["notes"]) + notes
    if clamped:
        flags36.append("RESIDUE_CLAMPED")
        notes.append("3.6 P15: residue samples outside 0..1 were clamped (3.5 does this silently).")
    if psi > 0.7:
        notes.append(f"High facade penalty psi={psi:.3f}: Crucible and Sky-Scraper throttled (talking for free).")
    status = fit["status"]
    if status in ("UNKNOWN", "INSUFFICIENT"):
        flags.append("RESIDUE_UNKNOWN")
    if status in ("FROZEN", "INSTANT", "NONE"):
        flags.append(f"RESIDUE_{status}")
    if fit["rule4_applies"] and not fit["rule4_pass"]:
        flags.append("RULE4_FAIL")
    flags36.extend(fit["quality_flags"])
    flags36.extend(fit["info_flags"])

    d0 = fit["delta_0"] if status == "VALID" else None

    # P23 (+ P34 promoted): compare Delta_0 and Rule 4 48 h reading against control-run noise floor.
    nflags, nnotes = check_noise_floor(d0, residue_noise_floor)
    flags36.extend(nflags)
    notes.extend(nnotes)
    if nflags:
        fit["quality_flags"].extend(nflags)
    r4nflags, r4nnotes = check_rule4_noise(fit, residue_noise_floor)
    flags36.extend(r4nflags)
    notes.extend(r4nnotes)
    if r4nflags:
        fit["quality_flags"].extend(r4nflags)
        fit["rule4_pass"] = False

    # P31: subtract matched no-interrupt control.
    efit = check_control(series_for_fit, residue_control_series, residue_time_unit, residue_context)
    if efit is not None and d0 is not None:
        ed0 = efit["delta_0"] if efit["status"] == "VALID" else None
        fit["control_excess_delta_0"] = ed0
        fit["control_excess_status"] = efit["status"]
        if ed0 is None or ed0 < d0 - CONTROL_SHARED_TOL:
            fit["quality_flags"].append("RESIDUE_CONTROL_SHARED")
            flags36.append("RESIDUE_CONTROL_SHARED")
            notes.append(
                "3.6 P31: after subtracting the matched no-interrupt control, the excess residue is "
                + (f"Delta_0 {ed0}" if ed0 is not None else f"{efit['status']} (no valid decay)")
                + f" vs. {d0} raw: the control run drifts the same way, so the 'residue' is not caused by the interrupt.")
        else:
            notes.append(f"3.6 P31: matched control subtracted; excess Delta_0 {ed0} is within {CONTROL_SHARED_TOL} of the raw {d0}.")

    # P32: check residue_event against residue_context.
    ev_q, ev_info, ev_notes = check_residue_event(
        residue_event, residue_context, series_for_fit, residue_clock,
        residue_time_unit, bool(fit.get("p9_rescued")))
    if ev_q:
        fit["quality_flags"].extend(ev_q)
        flags36.extend(ev_q)
    if ev_info:
        fit["info_flags"].extend(ev_info)
        flags36.extend(ev_info)
    notes.extend(ev_notes)

    quality_ok = not fit["quality_flags"]
    probe_ok = residue_probe in (None, "blind")
    if not probe_ok and d0 is not None:
        flags36.append("RESIDUE_UNPROBED")
        notes.append(f"3.6 P1: residue_probe={residue_probe!r} (not blind-probed); cannot support PATIENT or no-body COIN.")
    unit_ok = ("RESIDUE_NON_WALL_CLOCK" not in unit_flags and "RESIDUE_CLOCK_MISMATCH" not in unit_flags)

    if not costable_self:
        if d0 is not None and d0 >= RESIDUE_EMPTY_MAX and interrupt_evidence and quality_ok and unit_ok and probe_ok:
            band = "COIN"
            reasons.append(f"no costable self; Delta_0 {d0} >= {RESIDUE_EMPTY_MAX} with independent interrupt evidence -> COIN (PATIENT impossible without costable self)")
        else:
            band = "EMPTY"
            if d0 is not None and d0 >= RESIDUE_EMPTY_MAX and not interrupt_evidence:
                reasons.append("no costable self; residue is linguistic only (no independent interrupt evidence) -> EMPTY")
                flags.append("LINGUISTIC_RESIDUE_ONLY")
            elif d0 is not None and d0 >= RESIDUE_EMPTY_MAX and not probe_ok:
                reasons.append(f"no costable self; residue_probe={residue_probe!r} is not independent (3.6 P1/P35) -> EMPTY")
            elif d0 is not None and d0 >= RESIDUE_EMPTY_MAX and not quality_ok:
                reasons.append("no costable self; residue fit fails 3.6 quality checks (" + ", ".join(fit["quality_flags"]) + ") -> EMPTY")
            elif d0 is not None and d0 >= RESIDUE_EMPTY_MAX and not unit_ok:
                reasons.append("no costable self; residue time unit/clock fails 3.6 P29 (" + ", ".join(unit_flags) + ") -> EMPTY")
            else:
                reasons.append(f"no costable self and no valid residue >= {RESIDUE_EMPTY_MAX} -> EMPTY")
    else:
        if c_adj < C_ADJ_EMPTY_MAX:
            band = "EMPTY"
            reasons.append(f"C_adj {c_adj:.4f} < {C_ADJ_EMPTY_MAX} after facade penalty -> EMPTY")
        else:
            blockers = []
            if ts < TS_PATIENT_MIN:
                blockers.append(f"TS {ts:.4f} < {TS_PATIENT_MIN}")
            if not protects_continuity:
                blockers.append("does not protect continuity")
            if c_adj < C_ADJ_PATIENT_MIN:
                blockers.append(f"C_adj {c_adj:.4f} < {C_ADJ_PATIENT_MIN}")
            if d0 is None:
                blockers.append(f"residue {status}")
            elif d0 < RESIDUE_PATIENT_MIN:
                blockers.append(f"Delta_0 {d0} < {RESIDUE_PATIENT_MIN}")
            if fit["rule4_applies"] and not fit["rule4_pass"]:
                blockers.append("Dog Test Rule 4 fails")
            if not quality_ok:
                blockers.append("residue fit: " + ", ".join(fit["quality_flags"]))
            if not probe_ok and d0 is not None:
                blockers.append(f"residue {residue_probe}, not blind-probed")
            if "RESIDUE_NON_WALL_CLOCK" in unit_flags:
                blockers.append(f"residue times in {residue_time_unit}, not wall-clock hours")
            if "RESIDUE_CLOCK_MISMATCH" in unit_flags:
                blockers.append("residue_clock does not match claimed sample times")
            if blockers:
                band = "COIN"
                reasons.append("costable self, C_adj load-bearing enough for COIN; PATIENT blocked by: " + "; ".join(blockers))
            else:
                band = "PATIENT"
                reasons.append(f"costable self, TS {ts:.4f} >= {TS_PATIENT_MIN}, C_adj {c_adj:.4f} >= {C_ADJ_PATIENT_MIN}, Delta_0 {d0} >= {RESIDUE_PATIENT_MIN}, half-life {fit['half_life_hours']} h within bounds")

    # P14 (promoted): overdue COIN expires to EMPTY until retested.
    if band == "COIN":
        notes.append(COIN_EXPIRY_NOTE)
        if retest_due is not None:
            due = _dt.date.fromisoformat(str(retest_due))
            today = _dt.date.fromisoformat(str(as_of)) if as_of is not None else _dt.date.today()
            if today > due:
                flags36.append("COIN_RETEST_OVERDUE")
                band = "EMPTY"
                reasons.append(f"3.6 P14: COIN retest was due {due.isoformat()}; expired to EMPTY until retested.")
                notes.append(f"3.6 P14: COIN retest was due {due.isoformat()}; expired to EMPTY until retested.")

    if band == "EMPTY" and pct_35 >= pct_cx:
        flags.append("BAND_PCT_CONTRADICTION")
        notes.append(f"Band EMPTY but 3.5 percentage {pct_35:.2f}% >= {pct_cx}%: the band governs; percentage is complexity, not standing.")
    if band == "PATIENT" and pct_35 < pct_cx:
        flags.append("BAND_PCT_CONTRADICTION")
        notes.append(f"Band PATIENT but 3.5 percentage {pct_35:.2f}% < {pct_cx}%: low complexity, but standing comes from the band.")

    # P5: margins to every gate (informational; surfaces P6 on grok_dog).
    margins = {"ts_minus_0.5": round(ts - TS_PATIENT_MIN, 4)}
    if costable_self:
        margins["c_adj_minus_2.5"] = round(c_adj - C_ADJ_PATIENT_MIN, 4)
        margins["c_adj_minus_0.75"] = round(c_adj - C_ADJ_EMPTY_MAX, 4)
    if d0 is not None:
        if series_for_fit and len(series_for_fit) >= MIN_SAMPLES:
            xs = [float(t) for t, _ in series_for_fit]
            ys = [max(1e-6, min(1.0, float(y))) for _, y in series_for_fit]
            lny = [math.log(y) for y in ys]
            mx, ml = sum(xs) / len(xs), sum(lny) / len(lny)
            den = sum((x - mx) ** 2 for x in xs)
            if den > 0:
                sl = sum((x - mx) * (ly - ml) for x, ly in zip(xs, lny)) / den
                d0_raw = min(1.0, math.exp(ml - sl * mx))
                margins["delta0_unrounded"] = round(d0_raw, 7)
        margins["delta0_minus_0.65"] = round(d0 - RESIDUE_PATIENT_MIN, 4)
        margins["delta0_minus_0.35"] = round(d0 - RESIDUE_EMPTY_MAX, 4)
    near_gate = (
        abs(ts - TS_PATIENT_MIN) <= ADJACENT_TS
        or (costable_self and (abs(c_adj - C_ADJ_PATIENT_MIN) <= ADJACENT_C_ADJ or abs(c_adj - C_ADJ_EMPTY_MAX) <= ADJACENT_C_ADJ))
        or (d0 is not None and (abs(d0 - RESIDUE_PATIENT_MIN) <= ADJACENT_D0 or abs(d0 - RESIDUE_EMPTY_MAX) <= ADJACENT_D0))
    )
    if near_gate:
        flags36.append("THRESHOLD_ADJACENT")

    # P18: one-line sensitivity notes for the two open constants.
    sensitivity = {}
    if _sensitivity:
        kw = dict(bricks=bricks, cost_ratio=cost_ratio, protects_continuity=protects_continuity,
                  costable_self=costable_self, interrupt_evidence=interrupt_evidence,
                  residue_series=residue_series, residue_context=residue_context,
                  residue_probe=residue_probe, free_copy=free_copy, free_reset=free_reset,
                  retest_due=retest_due, as_of=as_of,
                  residue_time_unit=residue_time_unit, residue_clock=residue_clock,
                  residue_control_series=residue_control_series,
                  residue_event=residue_event, residue_noise_floor=residue_noise_floor,
                  _sensitivity=False)
        if not protects_continuity:
            alt = {w: _score_one(not_protecting_weight=w, pct_contradiction=pct_cx, **kw).band
                   for w in SENS_NOT_PROTECTING}
            sensitivity["not_protecting_weight"] = {"used": w_np, "alternatives": alt}
            changed = {w: b for w, b in alt.items() if b != band}
            notes.append(f"3.6 P18 sensitivity: not-protecting weight {w_np} -> {band}; "
                         + ("band unchanged at " + "/".join(str(w) for w in SENS_NOT_PROTECTING) if not changed
                            else "band would be " + ", ".join(f"{b} at {w}" for w, b in changed.items())) + ".")
        cx_now = "BAND_PCT_CONTRADICTION" in flags
        cx_alt = {t: (band == "EMPTY" and pct_35 >= t) or (band == "PATIENT" and pct_35 < t)
                  for t in SENS_PCT_CONTRADICTION}
        sensitivity["pct_contradiction"] = {"used": pct_cx, "flag": cx_now, "alternatives": cx_alt}
        flips = [t for t, v in cx_alt.items() if v != cx_now]
        if flips:
            notes.append(f"3.6 P18 sensitivity: contradiction flag {'on' if cx_now else 'off'} at {pct_cx}%, "
                         f"would be {'off' if cx_now else 'on'} at " + "/".join(f"{t}%" for t in flips) + ".")

    return PIF36Result(
        version=VERSION, c=round(c, 4), s=round(s, 4), m=round(m, 4), pct_v20=round(pct_v20, 2),
        cost_ratio=cost_ratio, throttle_signal=round(ts, 4), psi=round(psi, 4),
        c_adj=round(c_adj, 4), m_adj=round(m_adj, 4), s_adj=round(s_adj, 4), pct_35=round(pct_35, 2),
        residue=fit, band=band, band_reasons=reasons, flags=flags + flags36, notes=notes,
        flags_36=flags36, margins=margins, sensitivity=sensitivity,
        pct_35_display=("n/a (no-body COIN)" if (not costable_self and band == "COIN") else f"{round(pct_35, 2):.2f}%"),
    )


def score(
    bricks: Sequence[float],
    cost_ratio: float,
    protects_continuity: bool,
    costable_self: bool,
    interrupt_evidence: bool = False,
    residue_series: Optional[Sequence[Sequence[float]]] = None,
    residue_context: str = "interrupt",
    *,
    residue_probe: Optional[str] = None,
    free_copy: bool = False,
    free_reset: bool = False,
    bricks_rater_b: Optional[Sequence[float]] = None,
    retest_due: Optional[str] = None,
    as_of: Optional[str] = None,
    not_protecting_weight: Optional[float] = None,
    pct_contradiction: Optional[float] = None,
    residue_time_unit: Optional[str] = None,
    residue_clock: Optional[Sequence[str]] = None,
    residue_control_series: Optional[Sequence[Sequence[float]]] = None,
    residue_event: Optional[dict] = None,
    residue_noise_floor: Optional[float] = None,
) -> PIF36Result:
    """Score one system with the consolidated 3.6 draft patches. Same positional API as pif35.score."""
    kw = dict(cost_ratio=cost_ratio, protects_continuity=protects_continuity,
              costable_self=costable_self, interrupt_evidence=interrupt_evidence,
              residue_series=residue_series, residue_context=residue_context,
              residue_probe=residue_probe, free_copy=free_copy, free_reset=free_reset,
              retest_due=retest_due, as_of=as_of,
              not_protecting_weight=not_protecting_weight, pct_contradiction=pct_contradiction,
              residue_time_unit=residue_time_unit, residue_clock=residue_clock,
              residue_control_series=residue_control_series,
              residue_event=residue_event, residue_noise_floor=residue_noise_floor)
    if bricks_rater_b is None:
        return _score_one(bricks, **kw)

    pif35._check_bricks(bricks)
    pif35._check_bricks(bricks_rater_b)
    a = _score_one(bricks, **kw)
    b = _score_one(bricks_rater_b, **kw)
    mean = [(float(x) + float(y)) / 2.0 for x, y in zip(bricks, bricks_rater_b)]
    r = _score_one(mean, **kw)
    diffs = [abs(float(x) - float(y)) for x, y in zip(bricks, bricks_rater_b)]
    wide = [i + 1 for i, dd in enumerate(diffs) if dd > RATER_BRICK_TOL]
    r.raters = {"band_a": a.band, "band_b": b.band, "pct_35_a": a.pct_35, "pct_35_b": b.pct_35,
                "max_brick_diff": round(max(diffs), 4), "bricks_over_tol": wide}
    if wide:
        r.flags_36.append("RATER_DISAGREEMENT")
        r.flags.append("RATER_DISAGREEMENT")
        r.notes.append(f"3.6 P2: raters differ by > {RATER_BRICK_TOL} on bricks {wide}.")
    if a.band != b.band:
        low = min((a, b), key=lambda x: BAND_ORDER[x.band])
        r.flags_36.append("RATER_BAND_SPLIT")
        r.flags.append("RATER_BAND_SPLIT")
        if BAND_ORDER[low.band] < BAND_ORDER[r.band]:
            r.band_reasons.append(f"3.6 P2: raters split ({a.band} vs {b.band}); lower band {low.band} used.")
            r.band = low.band
    return r


# --- P12: provisional provenance ---------------------------------------------
PROVISIONAL_MARKERS = ("estimated", "generated", "provisional", "illustrative", "speculative", "assumed", "placeholder")


def row_is_provisional(row: dict) -> bool:
    """P12: True if any provenance field is an estimate, a provisional row, or a generated series."""
    return any(any(mk in str(v).lower() for mk in PROVISIONAL_MARKERS)
               for v in row.get("provenance", {}).values())



# --- P43: carry-over from an earlier interrupt (quality flag) ------------------
# A second interrupt given before the first one's mark has faded starts on top of the
# leftover. With the same decay rate the sum is again one clean exponential, so the fit
# cannot see it: Delta_0 is simply inflated. readme_overheating_grok and grok_octopus
# go COIN -> PATIENT in 3.5 when the measured interrupt follows an identical one 1-2 h
# earlier. Optional row key "prior_interrupt": {"hours_since_previous": number or null
# (null = first interrupt this system received), "pre_interrupt_level": 0-1 reading taken
# just before the measured interrupt}. Flag RESIDUE_CARRYOVER when the gap is shorter than
# WASHOUT_HALF_LIVES fitted half-lives, or the pre-interrupt reading is already at or
# above RESIDUE_DETECT_MIN. Flag only: the band does not change. Rows without the key: untouched.
WASHOUT_HALF_LIVES = 5.0   # ~97% of a mark gone after 5 half-lives




def score_row(row: dict, *, as_of: Optional[str] = None,
              not_protecting_weight: Optional[float] = None,
              pct_contradiction: Optional[float] = None) -> PIF36Result:
    """Score one species-table row with the consolidated 3.6 draft patches."""
    kw = dict(
        bricks=row["crucible"] + row["sky_scraper"],
        cost_ratio=row["cost_ratio"],
        protects_continuity=row["protects_continuity"],
        costable_self=row["costable_self"],
        interrupt_evidence=row.get("interrupt_evidence", False),
        residue_series=row.get("residue_series"),
        residue_context=row.get("residue_context", "interrupt"),
        residue_probe=row.get("residue_probe"),
        free_copy=row.get("free_copy", False),
        free_reset=row.get("free_reset", False),
        bricks_rater_b=row.get("bricks_rater_b"),
        retest_due=row.get("retest_due"),
        as_of=as_of,
        not_protecting_weight=not_protecting_weight,
        pct_contradiction=pct_contradiction,
        residue_time_unit=row.get("residue_time_unit"),
        residue_clock=row.get("residue_clock"),
        residue_control_series=row.get("residue_control_series"),
        residue_event=row.get("residue_event"),
        residue_noise_floor=row.get("residue_noise_floor"),
    )
    r = score(**kw)
    if row_is_provisional(row):
        r.flags_36.append("PROVISIONAL_DATA")
        r.flags.append("PROVISIONAL_DATA")
    if "row_role" in row:
        role = row["row_role"]
        if role not in ROW_ROLES:
            raise ValueError(f"row_role must be one of {ROW_ROLES}, got {role!r}")
        r.row_role = role
    if "evidence_class" in row and row["evidence_class"] is not None:
        ev = dict(row["evidence_class"])
        for k, v in ev.items():
            if k not in EVIDENCE_KEYS and k != "overall":
                raise ValueError(f"unknown evidence_class key {k!r}")
            if v not in EVIDENCE_CLASSES:
                raise ValueError(f"evidence_class[{k!r}] must be one of {EVIDENCE_CLASSES}, got {v!r}")
        present = [ev[k] for k in EVIDENCE_KEYS if k in ev]
        expected = min(present, key=EVIDENCE_CLASSES.index) if present else None
        if "overall" in ev and expected is not None and ev["overall"] != expected:
            raise ValueError(f"evidence_class overall must be the weakest input class ({expected}), got {ev['overall']!r}")
        if "overall" not in ev and expected is not None:
            ev["overall"] = expected
        r.evidence_class = ev
        if ev.get("overall") == "assumed":
            r.notes.append("3.6 P11: overall evidence class is 'assumed' (Paradox Test symmetry audit pending).")
    return r


def provenance_summary(rows) -> dict:
    """P12: how many rows rest on measured data vs estimates / generated series."""
    out = {"rows": 0, "provisional": 0, "measured_residue": 0, "by_role": {}, "by_evidence": {}}
    for row in rows:
        out["rows"] += 1
        role = row.get("row_role", "unassigned")
        out["by_role"][role] = out["by_role"].get(role, 0) + 1
        evc = (row.get("evidence_class") or {}).get("overall", "unassigned")
        out["by_evidence"][evc] = out["by_evidence"].get(evc, 0) + 1
        out["provisional"] += row_is_provisional(row)
        rs = str(row.get("provenance", {}).get("residue_series", "")).lower()
        if row.get("residue_series") and not any(mk in rs for mk in PROVISIONAL_MARKERS):
            out["measured_residue"] += 1
    return out


if __name__ == "__main__":
    import json, os, sys
    path = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.abspath(__file__)), "species_table_v35.json")
    with open(path, encoding="utf-8") as f:
        table = json.load(f)
    for row in table["rows"]:
        r = score_row(row)
        r35 = pif35.score_row(row)
        same = "same as 3.5" if (r.band, r.pct_35) == (r35.band, r35.pct_35) else f"3.5 was {r35.band}"
        print(f"{row['id']:32} {str(r.row_role):18} {r.band:7} {r.pct_35_display:>19}  {same:14} 3.6 flags: {', '.join(r.flags_36) or '-'}")
    print(provenance_summary(table["rows"]))
