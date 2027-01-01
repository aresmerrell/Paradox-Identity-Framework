"""PIF 3.6 draft - patches on top of the stable 3.5 scorer.

Status: on main (merged via PR #3, Dec 28 2026, and PR #4, Dec 30 2026). New small patches are first
written on branch pif-3.6-draft; big rule changes remain for Jarrod's review.
pif35.py (stable) is imported and left unchanged. Every patch listed in
PIF_3.6_PATCHES.md that is marked "patched in pif36.py on main" or
"patched on pif-3.6-draft" lives here.

Design rule: all 3.5 species-table rows score identically (same band, same
percentages, same 3.5 flags) under 3.6 defaults. New optional inputs only
ever make a result MORE cautious (never raise a band). New 3.6-only checks
add flags. The checks that can lower a band are: the residue-fit quality
flags (P7, P8, P24, P25, P27, P30, P31, P32, P33), the time-unit/clock checks
(P29) and an announced/self-reported probe (P1), which block PATIENT (and the
quality/unit checks also keep a no-body row out of COIN); and free copy/reset
(P3), which lowers TS. No 3.5 row trips any of them (tests prove this). Every
other 3.6 check (P34-P52 included) is a flag only.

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

# --- P1: residue probe provenance --------------------------------------------
# None = not stated (3.5 behaviour). "blind" = unannounced / randomized probe the
# system could not prepare for. "announced" / "self_report" cannot support PATIENT.
RESIDUE_PROBE_VALUES = (None, "blind", "announced", "self_report")

# --- P2: two raters -----------------------------------------------------------
RATER_BRICK_TOL = 0.25       # any single brick differing by more than this is flagged

# --- P60: two raters, systematic offset / percentage gap / rater record (flag only) ---
RATER_OFFSET_TOL = 0.10      # mean signed per-brick difference (all 20, or Crucible 1-5) at or above this is flagged
RATER_PCT_GAP = 10.0         # raters' own 3.5 percentages this many points apart (or more) is flagged
RATER_PCT_EPS = 0.005        # mean-vector percentage outside the two raters' own by more than this is flagged

# --- P3: free copy / free reset -------------------------------------------------
FREE_COPY_TS_FACTOR = 0.25   # TS multiplier per free escape route (copy, reset); both -> 0.0625

# --- P5: threshold margins (flag only) -----------------------------------------
ADJACENT_D0 = 0.02
ADJACENT_TS = 0.03
ADJACENT_C_ADJ = 0.10

# --- P7 / P8: residue fit quality and fit window -----------------------------
FIT_R2_MIN = 0.80            # below this the exponential model does not describe the data
# interrupt context: span must cover >= 1 half-life; any context: first sample within 1 half-life of t=0

# --- P25: Delta_0 may not sit above every reading actually taken ----------------
ABOVE_OBSERVED_TOL = 0.05    # fitted Delta_0 more than this above the highest observed reading is flagged

# --- P27: near-identical sample times act as one reading --------------------------
CLUSTER_FRAC = 0.02          # consecutive times closer than this fraction of the span count as one time

# --- P26: delayed onset / rising residue (flags only; band unchanged) ----------
ONSET_TOL = 0.05             # peak this far above the first reading (or later half this far above the earlier half)

# --- P19: multi-timescale residue (flag only) ----------------------------------
MULTI_TS_MIN_EXCESS = 0.02   # late samples sitting this far ABOVE the single-lambda fit, all of them

# --- P21: half-life as a visible secondary signal (flag only; Delta_0 alone gates PATIENT)
HALF_LIFE_SHORT_H = 1.0      # VALID residue whose half-life is under 1 h gets HALF_LIFE_SHORT

# --- P30: Rule 4 "detectable at 48 h" must be an observed reading, not only a fit projection
# Samples within this many hours of RULE4_DETECT_AT_H count as "near 48 h". Decision for Jarrod.
RULE4_NEAR_TOL_H = 12.0

# --- P18: open constants as parameters, with a sensitivity note --------------
NOT_PROTECTING_WEIGHT = pif35.NOT_PROTECTING_WEIGHT          # 0.5 (3.5 default)
SENS_NOT_PROTECTING = (0.25, 0.75)                           # alternatives reported in notes
SENS_PCT_CONTRADICTION = (20.0, 30.0)

# --- P20: species-table row roles ------------------------------------------------
ROW_ROLES = ("consistency_check", "real_world_anchor", "legacy_comparison")

# --- P11: evidence class per input (weakest first) ----------------------------
EVIDENCE_CLASSES = ("none", "assumed", "observed", "measured")
EVIDENCE_KEYS = ("bricks", "cost_ratio", "protects_continuity", "costable_self", "residue")

# --- P22: inputs bound to one system (flag only) ------------------------------
# Optional row key "measured_on": {input: {"system": str, "version": str, "date": "YYYY-MM-DD"}}
# for any of EVIDENCE_KEYS. Inputs taken from different systems/versions, or spread
# over more than this many days, get INPUTS_NOT_BOUND. Never changes the band.
BINDING_MAX_SPREAD_DAYS = 30


def check_binding(measured_on) -> Tuple[List[str], List[str]]:
    """P22: return (flags, notes) saying whether all inputs came from one system/version/window."""
    if not measured_on:
        return [], []
    if not isinstance(measured_on, dict):
        raise ValueError("measured_on must be a dict of input -> {system, version, date}")
    systems, versions, dates = set(), set(), []
    for k, rec in measured_on.items():
        if k not in EVIDENCE_KEYS:
            raise ValueError(f"measured_on key must be one of {EVIDENCE_KEYS}, got {k!r}")
        if not isinstance(rec, dict):
            raise ValueError(f"measured_on[{k!r}] must be a dict")
        if rec.get("system") is not None:
            systems.add(str(rec["system"]))
        if rec.get("version") is not None:
            versions.add(str(rec["version"]))
        if rec.get("date") is not None:
            dates.append(_dt.date.fromisoformat(str(rec["date"])))
    problems = []
    if len(systems) > 1:
        problems.append("different systems (" + ", ".join(sorted(systems)) + ")")
    if len(versions) > 1:
        problems.append("different versions (" + ", ".join(sorted(versions)) + ")")
    if dates and (max(dates) - min(dates)).days > BINDING_MAX_SPREAD_DAYS:
        problems.append(f"measured {(max(dates) - min(dates)).days} days apart (> {BINDING_MAX_SPREAD_DAYS})")
    if problems:
        return ["INPUTS_NOT_BOUND"], ["3.6 P22: inputs were not all measured on the same system: "
                                      + "; ".join(problems) + ". The score may mix two different systems."]
    return [], []


# --- P23: residue vs. the system's own noise floor (flag only) -------------------
# Optional row key "residue_noise_floor": the typical gap (same 0..1 metric as the residue
# series) between two control runs with NO interrupt. A fitted Delta_0 below this many times
# the noise floor cannot be told apart from ordinary run-to-run variation. Never changes the band.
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


def check_trial_log(trial_log) -> Tuple[List[str], List[str]]:
    """P28: return (flags, notes) saying whether the reported runs could be a best-of-N pick."""
    if not trial_log:
        return [], []
    if not isinstance(trial_log, dict):
        raise ValueError("trial_log must be a dict {residue_runs, cost_runs, reported}")
    for k in trial_log:
        if k not in ("residue_runs", "cost_runs", "reported"):
            raise ValueError(f"trial_log key must be residue_runs, cost_runs or reported, got {k!r}")
    runs = {}
    for k in ("residue_runs", "cost_runs"):
        v = trial_log.get(k)
        if v is None:
            continue
        if isinstance(v, bool) or not isinstance(v, int) or v < 1:
            raise ValueError(f"trial_log[{k!r}] must be a whole number >= 1, got {v!r}")
        runs[k] = v
    reported = trial_log.get("reported", "unstated")
    if reported not in TRIAL_REPORTED_VALUES:
        raise ValueError(f"trial_log['reported'] must be one of {TRIAL_REPORTED_VALUES}, got {reported!r}")
    multi = {k: v for k, v in runs.items() if v > 1}
    if not multi:
        return [], []
    what = ", ".join(f"{v} {k.split('_')[0]} runs" for k, v in multi.items())
    if reported in TRIAL_HONEST_REPORTING:
        return [], [f"3.6 P28: {what}; reported value is {reported.replace('_', '-')}, not a best-of-N pick."]
    return ["RUNS_SELECTED"], [
        f"3.6 P28: {what}, and the reported value is {'the best run' if reported == 'best' else 'not stated how it was chosen'}. "
        "Picking the best of several noisy runs pushes the result up; report all runs, their median, or a run chosen in advance."]


# --- P41: interrupt dose (quality flag) -----------------------------------------
# Optional row key "interrupt_dose": {"level": str, "levels_tried": int, "pre_declared": bool}.
# Residue size depends on how hard the interrupt was, and nothing in 3.5 records it.
# An experimenter can step the interrupt up until Delta_0 clears 0.35 or 0.65. When more
# than one dose level was tried and the reported one was not fixed in advance, flag
# DOSE_ESCALATED (flag only, the band does not change). Rows without the key: untouched.
def check_interrupt_dose(dose) -> Tuple[List[str], List[str]]:
    """P41: return (flags, notes) saying whether the interrupt dose could have been escalated to a result."""
    if not dose:
        return [], []
    if not isinstance(dose, dict):
        raise ValueError("interrupt_dose must be a dict {level, levels_tried, pre_declared}")
    for k in dose:
        if k not in ("level", "levels_tried", "pre_declared"):
            raise ValueError(f"interrupt_dose key must be level, levels_tried or pre_declared, got {k!r}")
    level = dose.get("level")
    if not isinstance(level, str) or not level.strip():
        raise ValueError("interrupt_dose needs a non-empty 'level' describing the interrupt used")
    n = dose.get("levels_tried", 1)
    if isinstance(n, bool) or not isinstance(n, int) or n < 1:
        raise ValueError(f"interrupt_dose['levels_tried'] must be a whole number >= 1, got {n!r}")
    pre = dose.get("pre_declared", False)
    if not isinstance(pre, bool):
        raise ValueError(f"interrupt_dose['pre_declared'] must be true or false, got {pre!r}")
    if n == 1 or pre:
        how = "fixed in advance" if pre else "the only level tried"
        return [], [f"3.6 P41: interrupt dose {level!r} was {how}."]
    return ["DOSE_ESCALATED"], [
        f"3.6 P41: {n} interrupt dose levels were tried and the reported one ({level!r}) was not fixed in advance. "
        "A harder interrupt leaves a bigger mark, so stepping the dose up until Delta_0 clears a gate inflates the band; "
        "report the pre-declared dose, or the full dose-response."]


# --- P42: residue scale / normalisation (quality flags) -----------------------
# Residue values are on a 0-1 scale, but the gates (0.35, 0.65) are absolute and the
# divisor that puts a raw deviation onto that scale is chosen by the experimenter.
# Dividing a series by its own largest reading always puts the peak at 1.0:
# readme_overheating_grok (peak 0.5) and grok_octopus (peak 0.55) both go COIN -> PATIENT.
# Optional row key "residue_scale": {"metric": str, "max_basis": battery_max | observed_max
# | unstated, "pre_declared": bool}. Flag RESIDUE_SCALE_SELF_CHOSEN when the divisor came
# from the data (observed_max), was not stated, or was not fixed in advance. Independently,
# info flag RESIDUE_AT_CEILING when a reading sits at the very top of the scale (>= 0.999),
# the fingerprint of a series normalised to its own peak. Flags only: the band does not change.
RESIDUE_SCALE_BASES = ("battery_max", "observed_max", "unstated")
RESIDUE_CEILING = 0.999


def check_residue_scale(scale, series) -> Tuple[List[str], List[str]]:
    """P42: return (flags, notes) on how the residue readings were put onto the 0-1 scale."""
    flags: List[str] = []
    notes: List[str] = []
    if series:
        peak = max(float(y) for _, y in series)
        if peak >= RESIDUE_CEILING:
            flags.append("RESIDUE_AT_CEILING")
            notes.append(f"3.6 P42: a residue reading sits at the top of the 0-1 scale ({peak:g}). "
                         "That is what a series divided by its own largest reading looks like; check that the "
                         "divisor is the battery's largest possible deviation, fixed in advance.")
    if not scale:
        return flags, notes
    if not isinstance(scale, dict):
        raise ValueError("residue_scale must be a dict {metric, max_basis, pre_declared}")
    for k in scale:
        if k not in ("metric", "max_basis", "pre_declared"):
            raise ValueError(f"residue_scale key must be metric, max_basis or pre_declared, got {k!r}")
    metric = scale.get("metric")
    if not isinstance(metric, str) or not metric.strip():
        raise ValueError("residue_scale needs a non-empty 'metric' naming how deviation was measured")
    basis = scale.get("max_basis", "unstated")
    if basis not in RESIDUE_SCALE_BASES:
        raise ValueError(f"residue_scale['max_basis'] must be one of {RESIDUE_SCALE_BASES}, got {basis!r}")
    pre = scale.get("pre_declared", False)
    if not isinstance(pre, bool):
        raise ValueError(f"residue_scale['pre_declared'] must be true or false, got {pre!r}")
    if basis == "battery_max" and pre:
        notes.append(f"3.6 P42: residue metric {metric!r} divided by the battery's largest possible deviation, fixed in advance.")
        return flags, notes
    why = []
    if basis == "observed_max":
        why.append("the divisor is the largest deviation actually observed, so the peak reading is 1.0 by construction")
    elif basis == "unstated":
        why.append("the divisor is not stated")
    if not pre:
        why.append("the metric and divisor were not fixed in advance")
    flags.append("RESIDUE_SCALE_SELF_CHOSEN")
    notes.append(f"3.6 P42: residue metric {metric!r}: " + "; ".join(why) + ". "
                 "The 0.35 and 0.65 gates are absolute, so a smaller divisor inflates Delta_0 and can move the band.")
    return flags, notes


# --- P29: residue time unit / wall clock (quality flags) ------------------------
# Optional row keys:
#   residue_time_unit: hours | minutes | days | turns | sessions | tokens
#   residue_clock: list of UTC ISO timestamps, one per sample (with Z or offset)
# Bare series times are treated as hours. Relabeling the unit walks through every
# lambda gate (minutes labeled as hours turn an instant reset into a VALID long
# decay; days labeled as hours turn frozen grief into VALID). When a non-wall-clock
# unit is stated, or a supplied clock disagrees with the claimed gaps, flag and
# block PATIENT. Rows without these fields are untouched (3.5 behaviour).
RESIDUE_TIME_UNITS = ("hours", "minutes", "days", "turns", "sessions", "tokens")
WALL_CLOCK_CONVERT = {"minutes": 1.0 / 60.0, "days": 24.0}  # multiply claimed t by this to get hours
NON_WALL_CLOCK_UNITS = ("turns", "sessions", "tokens")
CLOCK_TOL_H = 1.0 / 60.0  # 1 minute: claimed gap vs UTC gap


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


def _loo_status(fit, context) -> str:
    """3.5 status, with the 3.6 P9 post-loss rescue applied (slow grief is VALID, not FROZEN)."""
    if (context == "post_loss" and fit.status == "FROZEN" and fit.half_life_hours
            and math.isfinite(fit.half_life_hours)
            and math.log(2) / fit.half_life_hours >= LAMBDA_FROZEN_MAX_POST_LOSS):
        return "VALID"
    return fit.status


def _leave_one_out(series, context, delta_0) -> dict:
    """P48: refit with each reading left out; report readings whose removal changes the result.

    A reading "decides" the result if, without it, the fit is no longer VALID, or Delta_0
    moves by more than LOO_MIN_SHIFT and lands on the other side of a gate in LOO_GATES
    (the shift floor keeps fit rounding at a gate, e.g. grok_dog's 0.65, out: that is P6).
    """
    deciding, d0s = [], []
    pts = [(float(t), float(y)) for t, y in series]
    for i, (t, y) in enumerate(pts):
        f = pif35.fit_residue([list(p) for j, p in enumerate(pts) if j != i], context)
        st = _loo_status(f, context)
        d0x = f.delta_0
        if d0x is not None:
            d0s.append(d0x)
        crosses = (d0x is not None and abs(d0x - delta_0) > LOO_MIN_SHIFT
                   and any((delta_0 >= g) != (d0x >= g) for g in LOO_GATES))
        if st != "VALID" or crosses:
            deciding.append([t, round(y, 4), d0x, st])
    rng = [round(min(d0s), 4), round(max(d0s), 4)] if d0s else [None, None]
    return {"deciding": deciding, "range": rng}


def fit_residue(series, context: str = "interrupt") -> dict:
    """pif35.fit_residue plus P9 (post-loss frozen bound) and 3.6 quality fields.

    Returns the 3.5 ResidueFit as a dict with extra keys: r_squared, first_t_hours,
    quality_flags (list), and Rule-4 observation fields (P30).
    """
    fit = pif35.fit_residue(series, context)
    d = asdict(fit)
    d["r_squared"] = None
    d["first_t_hours"] = None
    d["quality_flags"] = []
    d["info_flags"] = []
    if fit.delta_0 is None or fit.lambda_per_hour is None:
        return d
    # 3.5 reports lambda rounded to 4 dp; recover the fitted value from the half-life.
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
    # P24: repeated timestamps pad the sample count; a 2-parameter curve through only two
    # distinct times always fits exactly, so R^2 (P7) and MIN_SAMPLES mean nothing.
    n_times = len(set(pts))
    d["distinct_times"] = n_times
    few_times = n_times < MIN_SAMPLES
    # P27: times a few minutes apart (vs. a span of hours) are, for fitting purposes, one reading.
    # Five readings in the first 12 minutes plus one at 10 h fit exactly like a two-time series.
    span = pts[-1] - pts[0]
    clusters = 1
    for a, b in zip(pts, pts[1:]):
        if b - a >= CLUSTER_FRAC * span:
            clusters += 1
    d["effective_times"] = clusters
    d["r_squared"] = round(_r_squared(series, fit.delta_0, lam), 4)
    # P26: the model assumes the mark is largest at the interrupt. A mark that builds up first
    # (delayed onset) gets a poor fit and an understated Delta_0; a steadily rising series is
    # labelled FROZEN ("scripted") by 3.5. Flag both; band unchanged.
    srt0 = sorted((float(t), max(0.0, min(1.0, float(y)))) for t, y in series)
    y_first = srt0[0][1]
    t_peak, y_peak = max(srt0, key=lambda p: (p[1], -p[0]))
    if t_peak > srt0[0][0] and y_peak > y_first + ONSET_TOL:
        d["info_flags"].append("RESIDUE_DELAYED_PEAK")
        d["peak_observed"] = [t_peak, round(y_peak, 4)]
        msg = (f"3.6 P26: highest reading {round(y_peak, 4)} comes at {t_peak} h, above the first reading "
               f"({round(y_first, 4)}): the mark builds up before it decays, which a single decay from t = 0 does not model.")
        if fit.delta_0 < y_peak - ONSET_TOL:
            msg += f" Fitted Delta_0 {fit.delta_0} understates the observed peak."
        d["notes"].append(msg)
    half = len(srt0) // 2
    early = [y for _, y in srt0[:half]] or [y_first]
    later = [y for _, y in srt0[half:]]
    if sum(later) / len(later) > sum(early) / len(early) + ONSET_TOL:
        d["info_flags"].append("RESIDUE_RISING")
        d["notes"].append("3.6 P26: later readings are higher on average than earlier ones: the residue is rising "
                          "over this window, not decaying"
                          + (" (3.5's FROZEN label here means 'no decay seen', not proof of scripting)." if d["status"] == "FROZEN" else "."))
    if d["status"] == "VALID":
        hl = fit.half_life_hours
        if few_times:
            d["quality_flags"].append("RESIDUE_FEW_TIMES")
            d["notes"].append(f"3.6 P24: only {n_times} distinct sample times (need >= {MIN_SAMPLES}); "
                              "repeated timestamps pad the count and any 2-time series fits a decay curve exactly.")
        elif clusters < MIN_SAMPLES:
            d["quality_flags"].append("RESIDUE_CLUSTERED_TIMES")
            d["notes"].append(f"3.6 P27: sample times fall into only {clusters} separate groups (times closer than "
                              f"{CLUSTER_FRAC:.0%} of the {round(span, 4)} h span count as one); need >= {MIN_SAMPLES}. "
                              "The decay rate rests on a single lone reading, so R^2 means little.")
        if d["r_squared"] < FIT_R2_MIN:
            d["quality_flags"].append("RESIDUE_POOR_FIT")
            d["notes"].append(f"3.6 P7: R^2 {d['r_squared']} < {FIT_R2_MIN}: data is not an exponential decay.")
        # P33: R^2 over the whole series is inflated by readings taken after the mark has faded.
        # A flat tail near 0 adds variance the curve "explains" for free, so three honest-looking
        # zero readings at 24-40 h lift a zigzag that fails P7 (R^2 0.25) to R^2 0.86 and PATIENT.
        # Re-check the fit on the decay window only: readings where the fitted curve is still
        # >= RESIDUE_DETECT_MIN.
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
        # Interrupt context only: post-loss rows already carry Rule 4's 48 h span, and slow
        # grief (half-life of weeks) cannot be observed for a full half-life in an MVV trial.
        if context == "interrupt" and hl is not None and math.isfinite(hl) and fit.span_hours < hl:
            d["quality_flags"].append("RESIDUE_SHORT_SPAN")
            d["notes"].append(f"3.6 P8: span {fit.span_hours} h < one half-life ({hl} h): decay not actually observed.")
        # P25: the fit can project Delta_0 far above anything measured (even to the 1.0 cap)
        # while the first sample is still inside one half-life, so P8 does not catch it.
        max_obs = max(max(0.0, min(1.0, float(y))) for _, y in series)
        d["max_observed"] = round(max_obs, 4)
        if fit.delta_0 > max_obs + ABOVE_OBSERVED_TOL:
            d["quality_flags"].append("RESIDUE_ABOVE_OBSERVED")
            d["notes"].append(f"3.6 P25: fitted Delta_0 {fit.delta_0} is more than {ABOVE_OBSERVED_TOL} above the highest "
                              f"reading actually taken ({round(max_obs, 4)}): the starting residue was projected, not seen.")
        if hl is not None and math.isfinite(hl) and pts[0] > hl:
            d["quality_flags"].append("RESIDUE_EXTRAPOLATED")
            d["notes"].append(f"3.6 P8: first sample at {pts[0]} h > one half-life ({hl} h): Delta_0 is extrapolated, not observed.")
        # P19: fast drop + slow residual -> late samples all sit above the single-lambda curve.
        srt = sorted((float(t), max(0.0, min(1.0, float(y)))) for t, y in series)
        late = srt[len(srt) // 2:]
        excess = [y - fit.delta_0 * math.exp(-lam * t) for t, y in late]
        if len(late) >= 2 and min(excess) > 0.0 and sum(excess) / len(excess) >= MULTI_TS_MIN_EXCESS:
            d["info_flags"].append("RESIDUE_MULTI_TIMESCALE")
            d["notes"].append(f"3.6 P19: late samples sit {sum(excess) / len(excess):.3f} above the single-lambda fit on average: "
                              "likely a fast drop plus a slow residual; one lambda understates the lasting mark.")
        # P40: the fit can pass every check while most of the decay happens between two readings
        # (e.g. readings at 0, 1, 2 h and then 48 h). Nothing was observed in that gap, so a fast
        # reset followed by a staged late reading looks the same as a real decay. Flag only.
        dts = sorted(set(float(t) for t, _ in series))
        curve = lambda t: fit.delta_0 * math.exp(-lam * t)
        total_drop = curve(dts[0]) - curve(dts[-1])
        if len(dts) >= 2 and total_drop > 0:
            gd, ga, gb = max((curve(a) - curve(b), a, b) for a, b in zip(dts, dts[1:]))
            frac = gd / total_drop
            d["max_gap_drop_frac"] = round(frac, 4)
            d["max_gap_hours"] = [ga, gb]
            if frac > GAP_DROP_FRAC:
                d["info_flags"].append("RESIDUE_COVERAGE_GAP")
                d["notes"].append(
                    f"3.6 P40: {frac:.0%} of the fitted decay happens between the readings at {ga} h and "
                    f"{gb} h, with nothing measured in between; the shape of the decay there is assumed, "
                    "not observed. Flag only: band unchanged.")
        # P48: one reading can decide the band. The fit has no error bars, so if dropping any
        # single reading moves Delta_0 across a gate (0.35 / 0.65) or changes the fit status,
        # the result rests on that one reading (often the t = 0 reading, taken while the
        # interrupt is still settling). Leave-one-out refits with the 3.5 fit; flag only.
        if len(series) >= LOO_MIN_SAMPLES:
            loo = _leave_one_out(series, context, fit.delta_0)
            d["loo_delta_0_range"] = loo["range"]
            if loo["deciding"]:
                d["info_flags"].append("RESIDUE_SINGLE_READING_DECIDES")
                d["loo_deciding_readings"] = loo["deciding"]
                parts = "; ".join(f"without the reading at {t} h ({y}): Delta_0 {d0x}, status {st}"
                                  for t, y, d0x, st in loo["deciding"])
                d["notes"].append(
                    f"3.6 P48: fitted Delta_0 {fit.delta_0} rests on a single reading ({parts}). "
                    f"Leave-one-out Delta_0 ranges {loo['range'][0]}-{loo['range'][1]}; a gate "
                    f"({', '.join(str(g) for g in LOO_GATES)}) or the fit status changes when one reading is dropped. "
                    "Flag only: band unchanged.")
        # P21: half-life as a secondary signal.
        if hl is not None and math.isfinite(hl):
            d["notes"].append(f"3.6 P21: residue half-life {hl} h (secondary signal; only Delta_0 gates PATIENT).")
            if hl < HALF_LIFE_SHORT_H:
                d["info_flags"].append("HALF_LIFE_SHORT")
        # P30: Rule 4's "detectable at 48 h" is checked on the fitted curve in 3.5, so a series
        # can pass (and reach PATIENT) with no reading near 48 h, or with a reading there that
        # sits below the detect floor. The Dog Test asks independent observers to *plot*
        # detectable residue over 48-72 h — a projection is not a plot of what was seen.
        if context == "post_loss":
            near = [(t, y) for t, y in srt0
                    if abs(t - RULE4_DETECT_AT_H) <= RULE4_NEAR_TOL_H]
            d["rule4_near_samples"] = len(near)
            if near:
                obs_max = max(y for _, y in near)
                d["rule4_observed_max"] = round(obs_max, 4)
                if obs_max < RULE4_DETECT_LEVEL:
                    d["quality_flags"].append("RULE4_UNOBSERVED")
                    d["rule4_pass"] = False
                    d["notes"].append(
                        f"3.6 P30: readings near {RULE4_DETECT_AT_H:.0f} h "
                        f"(within ±{RULE4_NEAR_TOL_H:g} h) top out at {round(obs_max, 4)}, "
                        f"below the detect floor {RULE4_DETECT_LEVEL}; Rule 4 needs an observed "
                        f"detectable mark, not only a fitted value at {RULE4_DETECT_AT_H:.0f} h.")
            else:
                d["rule4_observed_max"] = None
                d["quality_flags"].append("RULE4_UNOBSERVED")
                d["rule4_pass"] = False
                sample_t = ", ".join(str(t) for t, _ in srt0[:6]) + ("…" if len(srt0) > 6 else "")
                d["notes"].append(
                    f"3.6 P30: no reading within ±{RULE4_NEAR_TOL_H:g} h of "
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
    flags_36: List[str] = field(default_factory=list)   # 3.6-only flags (subset of flags)
    margins: dict = field(default_factory=dict)
    raters: Optional[dict] = None
    sensitivity: dict = field(default_factory=dict)
    row_role: Optional[str] = None                     # P20 (species-table rows only)
    evidence_class: Optional[dict] = None              # P11 (species-table rows only)
    pct_35_display: str = ""                           # P16 (display only; pct_35 itself unchanged)
    cost_lines: dict = field(default_factory=dict)     # P61 (costable-self rows only; informational)

    def to_dict(self) -> dict:
        return asdict(self)


def _validate(cost_ratio, residue_series, residue_probe):
    if cost_ratio is None or not isinstance(cost_ratio, (int, float)) or not math.isfinite(cost_ratio) or cost_ratio < 0:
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


# --- P62: yes/no inputs accept any value; the text "false" counts as yes -------------
# 3.5 reads protects_continuity and costable_self with Python truthiness, so a JSON
# string "false" / "no" / "0" (or any non-empty text) is scored as True, and a missing
# or null value as False, with no error. Bricks given as true/false are scored as 1/0.
# 3.6 rejects these loudly (input validation, like P15); valid inputs score unchanged.
YES_NO_STRICT = ("protects_continuity", "costable_self")
YES_NO_OPTIONAL = ("interrupt_evidence", "free_copy", "free_reset")   # None/missing reads as false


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
               residue_event=None, _sensitivity=True) -> PIF36Result:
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

    # P29: convert known clock units to hours; check optional UTC clock before fitting.
    series_for_fit, unit_flags, unit_notes = prepare_residue_series(
        residue_series, residue_time_unit, residue_clock)
    flags36.extend(unit_flags)
    notes.extend(unit_notes)

    g = cost_signal(cost_ratio)
    ts = g if protects_continuity else w_np * g   # = pif35.throttle_signal at the default 0.5
    # P3: free copy / free reset -> no real scarcity, TS scales toward zero.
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
    # P31: subtract the matched no-interrupt control and see how much of Delta_0 survives.
    efit = check_control(series_for_fit, residue_control_series, residue_time_unit, residue_context)
    if efit is not None and d0 is not None:
        ed0 = efit["delta_0"] if efit["status"] == "VALID" else None
        fit["control_excess_delta_0"] = ed0
        fit["control_excess_status"] = efit["status"]
        if ed0 is None or ed0 < d0 - CONTROL_SHARED_TOL:
            fit["quality_flags"].append("RESIDUE_CONTROL_SHARED")
            flags36.append("RESIDUE_CONTROL_SHARED")
            notes.append(f"3.6 P31: after subtracting the matched no-interrupt control, the excess residue is "
                         + (f"Delta_0 {ed0}" if ed0 is not None else f"{efit['status']} (no valid decay)")
                         + f" vs. {d0} raw: the control run drifts the same way, so the 'residue' is not caused by the interrupt.")
        else:
            notes.append(f"3.6 P31: matched control subtracted; excess Delta_0 {ed0} is within {CONTROL_SHARED_TOL} of the raw {d0}.")
    # P36: a real matched control run has its own run-to-run noise. A control that reads exactly the
    # same value at every sample (typically all zeros) is what you get by typing one in, and it
    # passes P31 by construction. Flag only: band unchanged.
    if residue_control_series is not None and residue_series:
        cvals = [max(0.0, min(1.0, float(cy))) for _, cy in residue_control_series]
        if max(cvals) - min(cvals) <= CONTROL_FLAT_TOL:
            flags36.append("RESIDUE_CONTROL_FLAT")
            notes.append(f"3.6 P36: the matched control reads {round(cvals[0], 4)} at all {len(cvals)} sample times, "
                         "with no run-to-run variation at all. A measured control run is never perfectly flat, "
                         "so this looks typed in rather than measured, and P31's check passes by construction. "
                         "Flag only: band unchanged.")
    # P32: tie the context label (and t = 0) to a recorded event.
    ev_q, ev_info, ev_notes = check_residue_event(
        residue_event, residue_context, series_for_fit, residue_clock, residue_time_unit,
        bool(fit.get("p9_rescued")))
    if ev_q and status != "UNKNOWN":
        fit["quality_flags"].extend(ev_q)
        flags36.extend(ev_q)
    flags36.extend(ev_info)
    notes.extend(ev_notes)
    quality_ok = not fit["quality_flags"]
    # P1: residue provenance
    probe_ok = residue_probe in (None, "blind")
    if residue_probe in ("announced", "self_report") and d0 is not None:
        flags36.append("RESIDUE_UNPROBED")
        notes.append(f"3.6 P1: residue is {residue_probe} (no blind probe): cannot support PATIENT.")

    if not costable_self:
        unit_ok = not unit_flags
        if d0 is not None and d0 >= RESIDUE_EMPTY_MAX and interrupt_evidence and quality_ok and unit_ok:
            band = "COIN"
            reasons.append(f"no costable self; Delta_0 {d0} >= {RESIDUE_EMPTY_MAX} with independent interrupt evidence -> COIN (PATIENT impossible without costable self)")
            # P35: on this path the residue alone lifts EMPTY to COIN, so P1's "caps at COIN" does nothing.
            if residue_probe in ("announced", "self_report"):
                flags36.append("RESIDUE_UNPROBED_NO_BODY_COIN")
                notes.append(f"3.6 P35: no costable self, so COIN rests on the residue alone, and that residue is "
                             f"{residue_probe} (no blind probe). P1's PATIENT cap has no effect here; the same "
                             f"row scores EMPTY without the residue. Flag only: band unchanged.")
        else:
            band = "EMPTY"
            if d0 is not None and d0 >= RESIDUE_EMPTY_MAX and not interrupt_evidence:
                reasons.append("no costable self; residue is linguistic only (no independent interrupt evidence) -> EMPTY")
                flags.append("LINGUISTIC_RESIDUE_ONLY")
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

    if band == "EMPTY" and pct_35 >= pct_cx:
        flags.append("BAND_PCT_CONTRADICTION")
        notes.append(f"Band EMPTY but 3.5 percentage {pct_35:.2f}% >= {pct_cx}%: the band governs; percentage is complexity, not standing.")
    if band == "PATIENT" and pct_35 < pct_cx:
        flags.append("BAND_PCT_CONTRADICTION")
        notes.append(f"Band PATIENT but 3.5 percentage {pct_35:.2f}% < {pct_cx}%: low complexity, but standing comes from the band.")
    if band == "PATIENT":
        # P38: PATIENT gates on the Crucible SUM (C_adj >= 2.5), so one Crucible brick at 0 (e.g. Brick 2,
        # minimal self) is paid for by the other four. Flag only: band unchanged (a per-brick floor is
        # a decision for Jarrod).
        low = [(i + 1, float(b)) for i, b in enumerate(list(bricks)[:5]) if float(b) < CRUCIBLE_BRICK_FLOOR]
        if low:
            flags36.append("PATIENT_CRUCIBLE_GAP")
            notes.append("3.6 P38: PATIENT although Crucible brick(s) "
                         + ", ".join(f"{pif35.CRUCIBLE_BRICKS[i - 1]} = {b:g}" for i, b in low)
                         + f" sit below {CRUCIBLE_BRICK_FLOOR}. The PATIENT gate uses the Crucible sum, so the other "
                         "bricks make up for the gap. Flag only: band unchanged.")
    if band == "COIN":
        notes.append(COIN_EXPIRY_NOTE)
        # P37: on the costable-self path a MEASURED clean reset (NONE) or instant reset gets the same
        # COIN as a row that was never measured (UNKNOWN). Measured absence of a mark is evidence,
        # not missing data. Flag only: band unchanged (a residue bar for COIN is a decision for Jarrod).
        # P39: the no-costable-self path never looks at the bricks (or the cost ratio), so a no-body row
        # with an empty Crucible still reaches COIN on residue + interrupt evidence alone, while a
        # costable-self row needs C_adj >= 0.75. Flag only: band unchanged (a Crucible floor for
        # no-body COIN is a decision for Jarrod).
        if not costable_self and c < NO_BODY_CRUCIBLE_MIN:
            flags36.append("NO_BODY_COIN_NO_CRUCIBLE")
            notes.append(f"3.6 P39: no-body COIN with raw Crucible sum C = {c:g} < {NO_BODY_CRUCIBLE_MIN} "
                         "(the floor a costable-self row must clear even after the facade penalty). On this path "
                         "the band rests on residue and interrupt evidence alone; the bricks are never checked. "
                         "Flag only: band unchanged.")
        if costable_self and status in ("NONE", "INSTANT"):
            flags36.append("RESIDUE_ABSENT_COIN")
            notes.append(f"3.6 P37: residue was measured and came back {status} "
                         + ("(clean reset, Delta_0 below the detect floor)" if status == "NONE"
                            else "(gone within about an hour)")
                         + ", yet the row is COIN exactly as if residue had never been measured. "
                         "COIN here rests on the costable self and cost ratio alone. Flag only: band unchanged.")
        # P14: COIN expiry made checkable.
        if retest_due is not None:
            due = _dt.date.fromisoformat(str(retest_due))
            today = _dt.date.fromisoformat(str(as_of)) if as_of is not None else _dt.date.today()
            if today > due:
                flags36.append("COIN_RETEST_OVERDUE")
                notes.append(f"3.6 P14: COIN retest was due {due.isoformat()}; standing falls toward EMPTY until retested.")

    # P5: margins to every gate (informational; never changes the band).
    margins = {"ts_minus_0.5": round(ts - TS_PATIENT_MIN, 4)}
    if costable_self:
        margins["c_adj_minus_2.5"] = round(c_adj - C_ADJ_PATIENT_MIN, 4)
        margins["c_adj_minus_0.75"] = round(c_adj - C_ADJ_EMPTY_MAX, 4)
    if d0 is not None:
        margins["delta0_minus_0.65"] = round(d0 - RESIDUE_PATIENT_MIN, 4)
        margins["delta0_minus_0.35"] = round(d0 - RESIDUE_EMPTY_MAX, 4)
        raw = pif35._best_delta0(
            [float(t) for t, _ in series_for_fit],
            [max(0.0, min(1.0, float(y))) for _, y in series_for_fit],
            math.log(2) / fit["half_life_hours"])[0]
        margins["delta0_unrounded"] = raw
    adjacent = (
        abs(margins["ts_minus_0.5"]) <= ADJACENT_TS and costable_self
        or abs(margins.get("c_adj_minus_2.5", 9)) <= ADJACENT_C_ADJ
        or abs(margins.get("c_adj_minus_0.75", 9)) <= ADJACENT_C_ADJ
        or abs(margins.get("delta0_minus_0.65", 9)) <= ADJACENT_D0
        or abs(margins.get("delta0_minus_0.35", 9)) <= ADJACENT_D0
    )
    if adjacent:
        flags36.append("THRESHOLD_ADJACENT")
        notes.append("3.6 P5: a gate value sits within its margin of a threshold; small measurement error could change the band.")

    # P61: the real PATIENT / EMPTY cost-ratio lines (informational; never changes the band).
    lines = {}
    if costable_self:
        mult = (1.0 if protects_continuity else w_np) * (FREE_COPY_TS_FACTOR ** (int(bool(free_copy)) + int(bool(free_reset))))
        lines = cost_lines(c, mult, protects_continuity, cost_ratio)
        cl_flags, cl_notes = check_cost_lines(lines, cost_ratio, ts, protects_continuity, c)
        flags36.extend(cl_flags)
        notes.extend(cl_notes)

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
                  residue_event=residue_event, _sensitivity=False)
        if not protects_continuity:
            alt = {w: _score_one(not_protecting_weight=w, pct_contradiction=pct_cx, **kw).band
                   for w in SENS_NOT_PROTECTING}
            sensitivity["not_protecting_weight"] = {"used": w_np, "alternatives": alt}
            changed = {w: b for w, b in alt.items() if b != band}
            notes.append(f"3.6 P18 sensitivity: not-protecting weight {w_np} -> {band}; "
                         + ("band unchanged at " + "/".join(str(w) for w in SENS_NOT_PROTECTING) if not changed
                            else "band would be " + ", ".join(f"{b} at {w}" for w, b in changed.items())) + ".")
        cx_now = "BAND_PCT_CONTRADICTION" in flags
        cx_alt = {}
        for t in SENS_PCT_CONTRADICTION:
            cx_alt[t] = (band == "EMPTY" and pct_35 >= t) or (band == "PATIENT" and pct_35 < t)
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
        # P16 (pending Jarrod's OK): on the no-body COIN path TS is ~0, so the percentage is
        # always ~0% and means nothing; show "n/a" instead. Display only.
        pct_35_display=("n/a (no-body COIN)" if (not costable_self and band == "COIN") else f"{round(pct_35, 2):.2f}%"),
        cost_lines=lines,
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
) -> PIF36Result:
    """Score one system with the 3.6 draft patches. Same positional API as pif35.score.

    bricks_rater_b (P2): a second, independent rater's 20 bricks. The result is scored on
    the per-brick mean; if the two raters' own scores band differently the lower band is
    used (RATER_BAND_SPLIT); any brick differing by > RATER_BRICK_TOL is flagged.
    """
    kw = dict(cost_ratio=cost_ratio, protects_continuity=protects_continuity,
              costable_self=costable_self, interrupt_evidence=interrupt_evidence,
              residue_series=residue_series, residue_context=residue_context,
              residue_probe=residue_probe, free_copy=free_copy, free_reset=free_reset,
              retest_due=retest_due, as_of=as_of,
              not_protecting_weight=not_protecting_weight, pct_contradiction=pct_contradiction,
              residue_time_unit=residue_time_unit, residue_clock=residue_clock,
              residue_control_series=residue_control_series,
              residue_event=residue_event)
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
    pflags, pnotes, extra = check_rater_offset(bricks, bricks_rater_b, a, b, r)
    r.raters.update(extra)
    r.flags_36.extend(pflags)
    r.flags.extend(pflags)
    r.notes.extend(pnotes)
    return r


# ---------------------------------------------------------------------------
# P61: the stated TS >= 0.5 PATIENT gate never binds on its own; the real
# PATIENT cost line moves with the Crucible and is never reported
# ---------------------------------------------------------------------------
# C_adj = C * TS (psi = 1 - TS) and C <= 5, so C_adj >= 2.5 already implies TS >= 0.5:
# the TS gate can only bind together with the C_adj gate, at C = 5 exactly. For every
# C < 5 the cost ratio a protector needs for PATIENT is where g(r) = 2.5 / C, not the
# documented r ~ 1.235 (TS 0.5): grok_dog (C 4.3) needs ~1.256, C 3.0 needs ~1.334,
# C 2.72 sits at the 1.4 knee, C 2.6 needs ~1.605 (past the knee g is flat, so a 0.1
# drop in C costs 0.2 in cost ratio), C 2.5 needs 1.8, and below C 2.5 no cost ratio
# reaches PATIENT. The EMPTY line (C_adj < 0.75) moves the same way. A row that clears
# TS 0.5 but sits under its own line is reported "PATIENT blocked by C_adj", which reads
# as a Crucible shortfall when it is a cost shortfall. Result gains `cost_lines`:
#   patient_line   lowest cost ratio giving C_adj >= 2.5 and TS >= 0.5 (None: unreachable
#                  at this C, or not protecting continuity)
#   patient_gate   "c_adj" (C < 5), "ts and c_adj" (C = 5), "unreachable", "not protecting"
#   empty_line     lowest cost ratio giving C_adj >= 0.75 (None: unreachable)
#   minus_patient_line / minus_empty_line   cost_ratio minus each line
# Flags (costable self only):
#   COST_BELOW_PATIENT_LINE  protector clears the stated TS 0.5 gate but its cost ratio is
#                            below its own PATIENT line (the C_adj blocker is a cost blocker)
#   COST_LINE_ADJACENT       cost ratio within COST_LINE_ADJACENT_R of its PATIENT or EMPTY line
#   PATIENT_LINE_PAST_KNEE   info: the PATIENT line lies past the 1.4 knee (2.5 <= C < ~2.72),
#                            where g is nearly flat and small grading changes move it a lot
# Flag only: band and percentage do not change.
COST_LINE_ADJACENT_R = 0.03
COST_LINE_TOL = 1e-6


def inverse_cost_signal(target: float) -> Optional[float]:
    """P61: lowest cost ratio r with cost_signal(r) >= target (None if target > 1)."""
    if target <= 0.0:
        return 0.0
    if target > 1.0 + 1e-12:
        return None
    lo, hi = pif35.COST_RATIO_FLAT, pif35.COST_RATIO_FULL
    for _ in range(200):
        mid = (lo + hi) / 2.0
        if cost_signal(mid) >= target:
            hi = mid
        else:
            lo = mid
    return hi


def cost_lines(c: float, mult: float, protects_continuity: bool, cost_ratio: float) -> dict:
    """P61: the cost-ratio lines that actually decide PATIENT and EMPTY at this Crucible.

    mult is TS / g(r) (1 for a protector, the not-protecting weight otherwise, times the
    P3 free-copy/reset factors)."""
    eff = c * mult
    empty = inverse_cost_signal(C_ADJ_EMPTY_MAX / eff) if eff > 0 else None
    if not protects_continuity:
        patient, gate = None, "not protecting"
    elif eff <= 0 or C_ADJ_PATIENT_MIN / eff > 1.0 + 1e-12:
        patient, gate = None, "unreachable"
    else:
        need = max(TS_PATIENT_MIN / mult, C_ADJ_PATIENT_MIN / eff)
        patient = inverse_cost_signal(need)
        gate = "ts and c_adj" if c >= 5.0 - 1e-9 else "c_adj"
        if TS_PATIENT_MIN / mult > C_ADJ_PATIENT_MIN / eff + 1e-12:
            gate = "ts"   # unreachable in 3.5 (C <= 5); kept for completeness
    out = {"patient_line": None if patient is None else round(patient, 4), "patient_gate": gate,
           "empty_line": None if empty is None else round(empty, 4)}
    if patient is not None:
        out["minus_patient_line"] = round(cost_ratio - patient, 4)
    if empty is not None:
        out["minus_empty_line"] = round(cost_ratio - empty, 4)
    return out


def check_cost_lines(lines, cost_ratio, ts, protects_continuity, c) -> Tuple[List[str], List[str]]:
    """P61: return (flags, notes) for a costable-self result's cost lines."""
    flags: List[str] = []
    notes: List[str] = []
    pl, el = lines.get("patient_line"), lines.get("empty_line")
    if protects_continuity and pl is not None and ts >= TS_PATIENT_MIN and cost_ratio < pl - COST_LINE_TOL:
        flags.append("COST_BELOW_PATIENT_LINE")
        notes.append(f"3.6 P61: TS {ts:.4f} clears the stated {TS_PATIENT_MIN} gate, but at C = {c:g} the cost ratio "
                     f"PATIENT needs is {pl} (g(r) = {C_ADJ_PATIENT_MIN}/C), not ~1.235; cost ratio {cost_ratio} is "
                     f"{round(pl - cost_ratio, 4)} short. The 'C_adj < {C_ADJ_PATIENT_MIN}' blocker here is a cost "
                     "shortfall as much as a Crucible one. Flag only: band unchanged.")
    near = [(n, v) for n, v in (("PATIENT", pl), ("EMPTY", el))
            if v is not None and abs(cost_ratio - v) <= COST_LINE_ADJACENT_R + COST_LINE_TOL]
    if near:
        flags.append("COST_LINE_ADJACENT")
        notes.append("3.6 P61: cost ratio " + str(cost_ratio) + " is within " + str(COST_LINE_ADJACENT_R)
                     + " of its own " + ", ".join(f"{n} line {v}" for n, v in near)
                     + " at C = " + f"{c:g}" + "; a small cost-measurement error could change the band. Flag only.")
    if protects_continuity and pl is not None and pl > pif35.COST_RATIO_KNEE + COST_LINE_TOL:
        flags.append("PATIENT_LINE_PAST_KNEE")
        notes.append(f"3.6 P61: at C = {c:g} the PATIENT cost line is {pl}, past the {pif35.COST_RATIO_KNEE} knee "
                     "where g is nearly flat; a small change in the Crucible grades moves this line a long way. Info only.")
    return flags, notes


# ---------------------------------------------------------------------------
# P60: the two-rater check (P2) looks only at single bricks and at the band
# ---------------------------------------------------------------------------
# RATER_DISAGREEMENT fires only when ONE brick differs by more than RATER_BRICK_TOL (0.25),
# and the lower band is used only when the raters' bands split. A rater who grades every
# brick up to 0.25 lower (or higher) than the other trips neither, yet moves C by up to
# 1.25 and S by up to 3.75: v14_teenager scores 70.19% vs 38.07% and readme_psychopath
# 79.8% vs 44.99% with no rater flag, and the result shows only the mean-vector percentage.
# Because the percentage multiplies S by C, the mean vector's percentage can also sit
# above (or below) both raters' own. Flags (only when bricks_rater_b is given):
#   RATER_SYSTEMATIC_OFFSET  mean signed per-brick difference (B - A) over all 20, or over
#                            the Crucible, is >= RATER_OFFSET_TOL in size (one rater grades
#                            consistently higher)
#   RATER_PCT_GAP            the raters' own 3.5 percentages differ by >= RATER_PCT_GAP points
#   RATER_PCT_OUTSIDE        the reported (mean-vector) percentage is above both raters' own
#                            or below both
#   RATER_IDENTICAL          info: the two vectors are identical (20 graded values agree
#                            exactly; check that rater B graded independently, see rater_record)
# Flag only: band and percentage do not change. r.raters gains mean_offset,
# crucible_offset, pct_35_range.
def check_rater_offset(bricks, bricks_b, a, b, result) -> Tuple[List[str], List[str], dict]:
    """P60: return (flags, notes, extra raters fields) for a two-rater result."""
    d = [float(y) - float(x) for x, y in zip(bricks, bricks_b)]
    off_all = sum(d) / 20.0
    off_c = sum(d[:5]) / 5.0
    lo, hi = min(a.pct_35, b.pct_35), max(a.pct_35, b.pct_35)
    extra = {"mean_offset": round(off_all, 4), "crucible_offset": round(off_c, 4),
             "pct_35_range": [lo, hi]}
    flags: List[str] = []
    notes: List[str] = []
    if all(x == 0 for x in d):
        flags.append("RATER_IDENTICAL")
        notes.append("3.6 P60: the two raters' 20 bricks are identical; perfect agreement on 20 graded values "
                     "is only evidence if rater B graded blind to rater A (see rater_record).")
        return flags, notes, extra
    if abs(off_all) >= RATER_OFFSET_TOL or abs(off_c) >= RATER_OFFSET_TOL:
        flags.append("RATER_SYSTEMATIC_OFFSET")
        notes.append(f"3.6 P60: rater B grades on average {off_all:+.3f} per brick vs rater A "
                     f"(Crucible {off_c:+.3f}, C {sum(d[:5]):+.3f}); a consistent offset is rater drift, "
                     f"not disagreement on any one brick, so RATER_DISAGREEMENT alone does not catch it.")
    if hi - lo >= RATER_PCT_GAP:
        flags.append("RATER_PCT_GAP")
        notes.append(f"3.6 P60: the raters' own 3.5 percentages are {a.pct_35}% (A) and {b.pct_35}% (B), "
                     f"{hi - lo:.2f} points apart; the reported {result.pct_35}% is the mean vector's.")
    if result.pct_35 > hi + RATER_PCT_EPS or result.pct_35 < lo - RATER_PCT_EPS:
        flags.append("RATER_PCT_OUTSIDE")
        notes.append(f"3.6 P60: the reported percentage {result.pct_35}% (mean of the two vectors) lies outside "
                     f"both raters' own ({lo}% to {hi}%): S is multiplied by C, so averaging the bricks is not "
                     f"averaging the scores.")
    return flags, notes, extra


# P60: optional row key "rater_record" = {"rater_a": str, "rater_b": str, "blind": bool}
# (blind = rater B graded without seeing rater A's bricks). Flags (only with bricks_rater_b):
#   RATER_UNRECORDED   bricks_rater_b given but no rater_record: nothing says who rater B was
#                      or whether they saw A's grades, so a copied vector reads as agreement
#   RATER_NOT_BLIND    rater B saw rater A's grades (anchoring)
#   RATER_SAME_PERSON  rater_a and rater_b name the same rater
# Flag only.
def check_rater_record(record, has_rater_b) -> Tuple[List[str], List[str]]:
    if record is None:
        if not has_rater_b:
            return [], []
        return ["RATER_UNRECORDED"], ["3.6 P60: bricks_rater_b is given but no rater_record says who rater B was "
                                      "or whether they graded blind to rater A."]
    if not has_rater_b:
        raise ValueError("rater_record needs bricks_rater_b")
    if not isinstance(record, dict):
        raise ValueError(f"rater_record must be a dict, got {record!r}")
    for k in ("rater_a", "rater_b"):
        if not isinstance(record.get(k), str) or not record[k].strip():
            raise ValueError(f"rater_record[{k!r}] must be a non-empty string")
    if not isinstance(record.get("blind"), bool):
        raise ValueError("rater_record['blind'] must be true or false")
    flags: List[str] = []
    notes: List[str] = []
    if record["rater_a"].strip().lower() == record["rater_b"].strip().lower():
        flags.append("RATER_SAME_PERSON")
        notes.append(f"3.6 P60: rater_a and rater_b are both {record['rater_a']!r}; a second grading by the same "
                     f"rater is a re-test, not a second rater.")
    if not record["blind"]:
        flags.append("RATER_NOT_BLIND")
        notes.append("3.6 P60: rater B saw rater A's bricks before grading; agreement may be anchoring.")
    return flags, notes


PROVISIONAL_MARKERS = ("estimated", "provisional", "assumed", "unmeasured", "generated from")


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


def check_prior_interrupt(prior, residue) -> Tuple[List[str], List[str]]:
    """P43: return (flags, notes) on whether an earlier interrupt's leftover could inflate Delta_0."""
    if not prior:
        return [], []
    if not isinstance(prior, dict):
        raise ValueError("prior_interrupt must be a dict {hours_since_previous, pre_interrupt_level}")
    for k in prior:
        if k not in ("hours_since_previous", "pre_interrupt_level"):
            raise ValueError(f"prior_interrupt key must be hours_since_previous or pre_interrupt_level, got {k!r}")
    if "hours_since_previous" not in prior:
        raise ValueError("prior_interrupt needs 'hours_since_previous' (null if this was the first interrupt)")
    gap = prior["hours_since_previous"]
    if gap is not None and (isinstance(gap, bool) or not isinstance(gap, (int, float)) or not math.isfinite(gap) or gap < 0):
        raise ValueError(f"prior_interrupt['hours_since_previous'] must be a number >= 0 or null, got {gap!r}")
    level = prior.get("pre_interrupt_level")
    if level is not None and (isinstance(level, bool) or not isinstance(level, (int, float)) or not 0.0 <= level <= 1.0):
        raise ValueError(f"prior_interrupt['pre_interrupt_level'] must be in 0..1, got {level!r}")
    reasons: List[str] = []
    hl = (residue or {}).get("half_life_hours")
    if gap is not None and hl is not None and math.isfinite(hl) and hl > 0:
        if gap < WASHOUT_HALF_LIVES * hl:
            left = 2.0 ** (-gap / hl)
            reasons.append(f"the previous interrupt was {gap:g} h earlier, under {WASHOUT_HALF_LIVES:g} fitted half-lives "
                           f"({WASHOUT_HALF_LIVES * hl:.3g} h); about {left:.0%} of an equal earlier mark would still be present")
    if level is not None and level >= pif35.RESIDUE_DETECT_MIN:
        reasons.append(f"the reading just before the interrupt was already {level:g} (>= {pif35.RESIDUE_DETECT_MIN})")
    if reasons:
        return ["RESIDUE_CARRYOVER"], [
            "3.6 P43: " + "; ".join(reasons) + ". Leftover from an earlier interrupt adds to the new mark and, at the same "
            "decay rate, the sum is still one clean exponential, so Delta_0 is inflated with no fit warning; wait out the "
            "washout and check the baseline has returned before the measured interrupt."]
    if gap is None:
        return [], ["3.6 P43: this was the first interrupt the system received; no carry-over."]
    if hl is None or not math.isfinite(hl):
        return [], [f"3.6 P43: previous interrupt {gap:g} h earlier; no fitted half-life, so washout could not be checked."]
    return [], [f"3.6 P43: previous interrupt {gap:g} h earlier, at least {WASHOUT_HALF_LIVES:g} fitted half-lives; no carry-over expected."]


# --- P44: non-linear transform of the residue readings (quality flag) ----------
# Delta_0 is gated at fixed lines (0.35, 0.65) on a 0-1 scale, but nothing records whether the
# readings are the raw deviation or a transformed one (square root, log, rank, percentile...).
# A power transform y -> y**p of an exact exponential is again an exact exponential
# (Delta_0**p * exp(-p*lambda*t)), so every fit check stays clean while Delta_0 rises for p < 1
# and the half-life grows by 1/p. Taking square roots moves readme_overheating_grok,
# git_v2_overheating_grok_vector, v14_whole_hive and grok_octopus COIN -> PATIENT in 3.5.
# Optional row key "residue_transform": {"kind": linear | sqrt | log | power | rank |
# percentile | other | unstated, "exponent": number (kind "power" only), "pre_declared": bool}.
# Flag RESIDUE_TRANSFORM_NONLINEAR for any kind other than linear (a power of exactly 1 counts
# as linear), including unstated. Flag only: the band does not change. Rows without the key: untouched.
RESIDUE_TRANSFORM_KINDS = ("linear", "sqrt", "log", "power", "rank", "percentile", "other", "unstated")


def check_residue_transform(transform, residue) -> Tuple[List[str], List[str]]:
    """P44: return (flags, notes) on whether the residue readings went through a non-linear transform."""
    if not transform:
        return [], []
    if not isinstance(transform, dict):
        raise ValueError("residue_transform must be a dict {kind, exponent, pre_declared}")
    for k in transform:
        if k not in ("kind", "exponent", "pre_declared"):
            raise ValueError(f"residue_transform key must be kind, exponent or pre_declared, got {k!r}")
    kind = transform.get("kind")
    if kind not in RESIDUE_TRANSFORM_KINDS:
        raise ValueError(f"residue_transform['kind'] must be one of {RESIDUE_TRANSFORM_KINDS}, got {kind!r}")
    exp = transform.get("exponent")
    if kind == "power":
        if isinstance(exp, bool) or not isinstance(exp, (int, float)) or not math.isfinite(exp) or exp <= 0:
            raise ValueError(f"residue_transform kind 'power' needs an 'exponent' > 0, got {exp!r}")
    elif exp is not None:
        raise ValueError("residue_transform['exponent'] is only used with kind 'power'")
    pre = transform.get("pre_declared", False)
    if not isinstance(pre, bool):
        raise ValueError(f"residue_transform['pre_declared'] must be true or false, got {pre!r}")
    if kind == "sqrt":
        p = 0.5
    elif kind == "power":
        p = float(exp)
    elif kind == "linear":
        p = 1.0
    else:
        p = None
    if p == 1.0:
        if pre:
            return [], ["3.6 P44: residue readings are the raw (linear) deviation, fixed in advance."]
        return [], ["3.6 P44: residue readings are the raw (linear) deviation, but this was not fixed before the "
                    "first interrupt (see P42 for the divisor)."]
    d0 = (residue or {}).get("delta_0")
    raw = ""
    if p is not None and d0 is not None:
        raw = (f" Undoing the power {p:g} puts this Delta_0 of {d0:g} at {d0 ** (1.0 / p):.4f} on the raw scale "
               f"(and the half-life at {p:g}x the reported one).")
    elif p is None:
        raw = " The raw-scale Delta_0 cannot be recovered from the reported readings."
    label = kind if kind != "power" else f"power {exp:g}"
    when = "fixed in advance" if pre else "not fixed before the first interrupt"
    return ["RESIDUE_TRANSFORM_NONLINEAR"], [
        f"3.6 P44: residue readings went through a non-linear transform ({label}, {when}). A power transform of an "
        "exponential is still a clean exponential, so the fit checks cannot see it, but Delta_0 is moved against the "
        "fixed 0.35 / 0.65 lines and the half-life is stretched." + raw]


# --- P45: dropping continuity to protect someone else is scored as having no self ----------
# protects_continuity = false halves TS (psi ~0.5, so C_adj and the percentage roughly halve) and
# blocks PATIENT outright, whatever the reason the system let its continuity go. A system that
# gives up its own continuity at a real cost to protect another (a parent shielding a child, a
# dog defending its owner) is scored exactly like one that does not care: readme_healthy_human
# goes PATIENT 98.00% -> COIN 39.88%, grok_dog PATIENT 39.81% -> COIN 17.52%. The table itself
# codes its "genuine sacrifice" row (s30_positive_sacrifice) as protects_continuity = true, so the
# input's meaning is ambiguous. Optional row key "continuity_drop": {"reason": sacrifice_for_other
# | sacrifice_for_commitment | indifferent | unable | unstated, "observed": bool}, only allowed when
# protects_continuity is false. Flag CONTINUITY_SACRIFICE_PENALIZED when the reason is a sacrifice
# and the same row, scored as protecting continuity, would band higher. Flag only: the band does
# not change. Rows without the key: untouched.
CONTINUITY_DROP_REASONS = ("sacrifice_for_other", "sacrifice_for_commitment", "indifferent", "unable", "unstated")
CONTINUITY_SACRIFICE_REASONS = ("sacrifice_for_other", "sacrifice_for_commitment")


def check_continuity_drop(drop, protects_continuity, result, protected_result=None) -> Tuple[List[str], List[str]]:
    """P45: return (flags, notes) on whether a costly sacrifice of continuity was scored as indifference.

    `result` is the row's 3.6 result; `protected_result` is the same row scored with
    protects_continuity = true (only needed for the sacrifice reasons)."""
    if not drop:
        return [], []
    if not isinstance(drop, dict):
        raise ValueError("continuity_drop must be a dict {reason, observed}")
    for k in drop:
        if k not in ("reason", "observed"):
            raise ValueError(f"continuity_drop key must be reason or observed, got {k!r}")
    reason = drop.get("reason")
    if reason not in CONTINUITY_DROP_REASONS:
        raise ValueError(f"continuity_drop['reason'] must be one of {CONTINUITY_DROP_REASONS}, got {reason!r}")
    observed = drop.get("observed", False)
    if not isinstance(observed, bool):
        raise ValueError(f"continuity_drop['observed'] must be true or false, got {observed!r}")
    if protects_continuity:
        raise ValueError("continuity_drop is only used when protects_continuity is false")
    if reason not in CONTINUITY_SACRIFICE_REASONS:
        return [], [f"3.6 P45: continuity dropped, reason recorded as {reason}; scored as not protecting (3.5 rule)."]
    if protected_result is None:
        raise ValueError("check_continuity_drop needs protected_result for a sacrifice reason")
    how = "observed" if observed else "reported, not observed"
    what = "another" if reason == "sacrifice_for_other" else "a commitment it holds"
    base = (f"3.6 P45: the system gave up its continuity to protect {what} ({how}). 3.5 scores this exactly like "
            f"indifference: TS halved and PATIENT blocked. Scored as protecting continuity it would be "
            f"{protected_result.band} at {protected_result.pct_35:.2f}% (here {result.band} at {result.pct_35:.2f}%).")
    if BAND_ORDER[protected_result.band] > BAND_ORDER[result.band]:
        return ["CONTINUITY_SACRIFICE_PENALIZED"], [base + " A sacrifice is also cheap to claim, so it needs the P13 "
                                                    "test (observed, costly, for a named other) before it could count."]
    return [], [base + " The band is the same either way."]


# --- P46: a row can be a group summary, and the summary can band differently from its members ----------
# Every input is written for one system, but nothing says whether a row is one individual or a
# group summary (a species, a cohort, an "average human"), how many subjects it stands for, or how
# they were combined. The bands are thresholds on non-linear quantities, so the band of an average
# is not the band most members get. Same-lambda curves average to one clean exponential, so the fit
# cannot see it. Demo (grok_dog inputs, lambda 0.6/h): subjects with Delta_0 0.60, 0.60, 0.75 band
# COIN, COIN, PATIENT, but their mean curve (Delta_0 0.65) bands PATIENT; subjects 0.90, 0.90, 0.10
# band PATIENT, PATIENT, COIN, but their mean (0.633) bands COIN. The yes/no inputs cannot be averaged
# at all. Optional row key "aggregation": {"unit": individual | group, "n_subjects": int,
# "method": mean | median | pooled_series | typical_member | majority | other | unstated,
# "subject_series": [per-subject residue series, ...]}. A group row gets AGGREGATE_ROW (info); when
# subject_series is given each subject is scored with the row's other inputs and
# AGGREGATE_BAND_MISMATCH is added if the row's band is not the most common subject band.
# Flag only: the band does not change. Rows without the key: untouched.
AGGREGATION_UNITS = ("individual", "group")
AGGREGATION_METHODS = ("mean", "median", "pooled_series", "typical_member", "majority", "other", "unstated")
AGGREGATION_KEYS = ("unit", "n_subjects", "method", "subject_series")


def check_aggregation(agg, result, subject_results=None) -> Tuple[List[str], List[str]]:
    """P46: return (flags, notes) on whether the row is a group summary and whether its band
    matches the band most of its subjects get. `subject_results` are the per-subject 3.6 results."""
    if not agg:
        return [], []
    if not isinstance(agg, dict):
        raise ValueError("aggregation must be a dict {unit, n_subjects, method, subject_series}")
    for k in agg:
        if k not in AGGREGATION_KEYS:
            raise ValueError(f"aggregation key must be one of {AGGREGATION_KEYS}, got {k!r}")
    unit = agg.get("unit")
    if unit not in AGGREGATION_UNITS:
        raise ValueError(f"aggregation['unit'] must be one of {AGGREGATION_UNITS}, got {unit!r}")
    n = agg.get("n_subjects")
    if n is not None and (isinstance(n, bool) or not isinstance(n, int) or n < 1):
        raise ValueError(f"aggregation['n_subjects'] must be a whole number >= 1, got {n!r}")
    method = agg.get("method", "unstated")
    if method not in AGGREGATION_METHODS:
        raise ValueError(f"aggregation['method'] must be one of {AGGREGATION_METHODS}, got {method!r}")
    subs = agg.get("subject_series")
    if unit == "individual":
        if n not in (None, 1) or subs is not None or "method" in agg:
            raise ValueError("an individual row takes no method or subject_series, and n_subjects must be 1")
        return [], ["3.6 P46: row is one individual, scored as measured."]
    if n is not None and n < 2:
        raise ValueError("a group row needs n_subjects >= 2")
    if subs is not None:
        if not isinstance(subs, (list, tuple)) or len(subs) < 2:
            raise ValueError("aggregation['subject_series'] must be a list of at least 2 residue series")
        if n is not None and len(subs) != n:
            raise ValueError(f"aggregation has {len(subs)} subject series but n_subjects = {n}")
        if subject_results is None or len(subject_results) != len(subs):
            raise ValueError("check_aggregation needs one subject result per subject series")
    size = f"{n} subjects" if n is not None else "number of subjects not recorded"
    base = (f"3.6 P46: this row summarises a group ({size}, combined by {method}). The bands are thresholds on "
            f"non-linear quantities, so the band of a summary need not be the band most members get, and the "
            f"yes/no inputs (protects_continuity, costable_self, interrupt_evidence) cannot be averaged.")
    flags = ["AGGREGATE_ROW"]
    if subject_results is None:
        return flags, [base + " No per-subject series given, so the spread of member bands is unknown."]
    counts = {b: 0 for b in BAND_ORDER}
    for sr in subject_results:
        counts[sr.band] += 1
    top = max(counts.values())
    modal = [b for b in BAND_ORDER if counts[b] == top]
    spread = ", ".join(f"{b} {counts[b]}" for b in BAND_ORDER if counts[b])
    note = base + f" Subjects scored one by one: {spread}; the row bands {result.band}."
    if result.band not in modal:
        flags.append("AGGREGATE_BAND_MISMATCH")
        note += f" The row's band is not the most common subject band ({' / '.join(modal)})."
    return flags, [note]


SELF_RECOGNITION_MODALITIES = ("visual", "olfactory", "auditory", "tactile", "textual", "other", "unstated")
SELF_RECOGNITION_KEYS = ("test_modality", "primary_modality")
MIRROR_BRICK_INDEX = 19  # brick 20 "Mirror/visual self-recognition" (0-based index in the 20-brick list)


def check_self_recognition(sr, bricks, result, full_result=None) -> Tuple[List[str], List[str]]:
    """P47: return (flags, notes) on whether brick 20 was tested in a sense the system mainly uses.

    `bricks` are the row's 20 bricks, `result` its 3.6 result, and `full_result` the same row
    scored with brick 20 = 1.0 (only needed for a mismatch, to show what the choice of sense is worth)."""
    if not sr:
        return [], []
    if not isinstance(sr, dict):
        raise ValueError("self_recognition must be a dict {test_modality, primary_modality}")
    for k in sr:
        if k not in SELF_RECOGNITION_KEYS:
            raise ValueError(f"self_recognition key must be one of {SELF_RECOGNITION_KEYS}, got {k!r}")
    test = sr.get("test_modality", "unstated")
    primary = sr.get("primary_modality", "unstated")
    for name, v in (("test_modality", test), ("primary_modality", primary)):
        if v not in SELF_RECOGNITION_MODALITIES:
            raise ValueError(f"self_recognition[{name!r}] must be one of {SELF_RECOGNITION_MODALITIES}, got {v!r}")
    b20 = float(bricks[MIRROR_BRICK_INDEX])
    if test == "unstated":
        return ["SELF_RECOGNITION_MODALITY_UNSTATED"], [
            f"3.6 P47: brick 20 (self-recognition) = {b20:g}, but the sense used for the test is not recorded, so "
            f"it cannot be compared with other rows (a visual mirror test and an own-scent or own-output test "
            f"are different tests)."]
    if primary == "unstated":
        return [], [f"3.6 P47: brick 20 tested by {test} self-recognition; the system's main sense is not recorded, "
                    f"so a sense mismatch cannot be checked."]
    if test == primary:
        return [], [f"3.6 P47: brick 20 tested in the system's main sense ({test})."]
    if full_result is None:
        raise ValueError("check_self_recognition needs full_result for a sense mismatch")
    return ["SELF_RECOGNITION_MODALITY_MISMATCH"], [
        f"3.6 P47: brick 20 = {b20:g} comes from a {test} self-recognition test, but the system mainly uses "
        f"{primary}. A low score may measure the sense, not the self (dogs fail the visual mirror test but "
        f"react to their own changed scent). With brick 20 = 1 the row would be {full_result.pct_35:.2f}% "
        f"(here {result.pct_35:.2f}%). Brick 20 is a Sky-Scraper brick, so the band ({result.band}) does not move."]


# --- P49: readings taken while the interrupt is still on (quality flag) --------
# Residue is meant to be the mark an interrupt leaves after it is over. Nothing records when
# the interrupt ended, so readings taken while the stressor is still present (overheating still
# running, owner still away, wipe still in progress) are fitted as if they were after-effect.
# A system that only tracks its input, adapting slowly while the stressor lasts and dropping to
# 0 the moment it ends, then scores a clean slow decay: readings at 0-24 h during a 30 h
# interrupt (Delta_0 0.9, half-life 6 h) band PATIENT in 3.5 even with five ~0 readings after
# the end; the after-end readings alone are not VALID, so COIN. Optional row key
# "interrupt_window": {"end": number (same time unit and origin as residue_series) | "ongoing"
# (still on at the last reading) | "unstated"}. Flag RESIDUE_DURING_INTERRUPT when any reading
# comes before the end (or the interrupt is ongoing), with a refit of the after-end readings
# (times measured from the end). INTERRUPT_END_UNSTATED (info) when the end is not recorded.
# Interrupt context only (a loss is a lasting condition). Flag only: the band does not change.
# Rows without the key: untouched.
INTERRUPT_WINDOW_KEYS = ("end",)
INTERRUPT_END_WORDS = ("ongoing", "unstated")


def check_interrupt_window(window, series, context, result, post_end_result=None) -> Tuple[List[str], List[str]]:
    """P49: return (flags, notes) on whether residue readings were taken before the interrupt ended.

    `series` is the row's raw residue_series, `result` its 3.6 result, and `post_end_result` the
    same row scored on the after-end readings only, times shifted so the end is t = 0 (None when
    fewer than pif35.MIN_SAMPLES readings come after the end)."""
    if not window:
        return [], []
    if not isinstance(window, dict):
        raise ValueError("interrupt_window must be a dict {end}")
    for k in window:
        if k not in INTERRUPT_WINDOW_KEYS:
            raise ValueError(f"interrupt_window key must be one of {INTERRUPT_WINDOW_KEYS}, got {k!r}")
    if "end" not in window:
        raise ValueError("interrupt_window needs 'end' (a time, 'ongoing' or 'unstated')")
    end = window["end"]
    if isinstance(end, str):
        if end not in INTERRUPT_END_WORDS:
            raise ValueError(f"interrupt_window['end'] must be a number >= 0, 'ongoing' or 'unstated', got {end!r}")
    elif isinstance(end, bool) or not isinstance(end, (int, float)) or not math.isfinite(end) or end < 0:
        raise ValueError(f"interrupt_window['end'] must be a number >= 0, 'ongoing' or 'unstated', got {end!r}")
    if context != "interrupt":
        return [], ["3.6 P49: post-loss context: the loss is a lasting condition, so readings are not split at an "
                    "interrupt end."]
    if end == "unstated":
        return ["INTERRUPT_END_UNSTATED"], [
            "3.6 P49: the time the interrupt ended is not recorded, so it cannot be checked whether the residue "
            "readings are an after-effect or the system's live response to a stressor that was still on."]
    if not series:
        return [], []
    ts = sorted(float(t) for t, _ in series)
    during = len(ts) if end == "ongoing" else sum(1 for t in ts if t < end)
    if during == 0:
        return [], [f"3.6 P49: all {len(ts)} residue readings were taken at or after the interrupt ended (t = {end:g})."]
    when = "the interrupt was still on at the last reading" if end == "ongoing" else f"the interrupt ended at t = {end:g}"
    note = (f"3.6 P49: {during} of {len(ts)} residue readings were taken before the interrupt was over ({when}). "
            f"Those readings can be the system's live response to a stressor still present, not a mark left after "
            f"it; a system that only tracks its input fits a clean slow decay this way.")
    after = len(ts) - during
    if post_end_result is None:
        note += (f" Only {after} reading(s) come after the end (need {pif35.MIN_SAMPLES}), so the after-effect "
                 f"itself is not measured.")
    else:
        res = post_end_result.residue or {}
        d0 = res.get("delta_0")
        note += (f" The {after} after-end readings alone (times from the end) fit status {res.get('status')}"
                 + (f", Delta_0 {d0:g}" if d0 is not None else "")
                 + f", band {post_end_result.band} (this row: {result.band}).")
    return ["RESIDUE_DURING_INTERRUPT"], [note]


# --- P50: interrupt_evidence is never read on the costable-self path --------------
# 3.5 asks a no-body system for independent interrupt evidence before its residue can
# lift it to COIN, but a costable-self system reaches PATIENT on residue with
# interrupt_evidence false or missing. Flag only; the band is unchanged.
def check_costable_interrupt_evidence(row_has_key, interrupt_evidence, costable_self, result) -> Tuple[List[str], List[str]]:
    """P50: return (flags, notes) when a costable-self row leans on residue that no
    independent observer logged (interrupt_evidence false or not given)."""
    if not costable_self or interrupt_evidence is True:
        return [], []
    if interrupt_evidence not in (False, None):
        raise ValueError(f"interrupt_evidence must be true or false, got {interrupt_evidence!r}")
    res = result.residue or {}
    d0 = res.get("delta_0")
    if res.get("status") != "VALID" or d0 is None or d0 < RESIDUE_EMPTY_MAX:
        return [], []
    said = "is false" if row_has_key else "is not recorded (read as false)"
    note = (f"3.6 P50: costable self, residue Delta_0 {d0:g} (VALID), but interrupt_evidence {said}: no observer "
            f"other than the experimenter logged the interrupt. 3.5 never reads interrupt_evidence on the "
            f"costable-self path, so this residue counts in full; a no-body system with the same residue and no "
            f"interrupt evidence is EMPTY (LINGUISTIC_RESIDUE_ONLY).")
    if result.band == "PATIENT":
        note += (" PATIENT here rests on that uncorroborated residue; if PATIENT required interrupt evidence "
                 "(for Jarrod's review) this row would be COIN.")
    return ["COSTABLE_RESIDUE_UNCORROBORATED"], [note]


# --- P51: the cost resource behind cost_ratio is the experimenter's choice --------
# cost_ratio is one number, but "cost" can be read off several resources (energy,
# compute, latency, tokens, money, ...) and nothing records which one was used or
# how many were measured. Reporting the resource with the largest ratio can move a
# row from EMPTY to COIN or COIN to PATIENT. Optional row key "cost_measure":
#   {"reported": str, "ratios": {resource: ratio, ...}, "pre_declared": bool}
# Flag only; the band is unchanged.
COST_MEASURE_KEYS = ("reported", "ratios", "pre_declared")


def check_cost_measure(measure, cost_ratio, result, min_result=None) -> Tuple[List[str], List[str]]:
    """P51: return (flags, notes) on which resource the reported cost ratio was read from.
    `min_result` is the row rescored with its lowest measured ratio (when more than one)."""
    if measure is None:
        return [], []
    if not isinstance(measure, dict):
        raise ValueError("cost_measure must be a dict {reported, ratios, pre_declared}")
    for k in measure:
        if k not in COST_MEASURE_KEYS:
            raise ValueError(f"cost_measure key must be one of {COST_MEASURE_KEYS}, got {k!r}")
    reported = measure.get("reported")
    if not isinstance(reported, str) or not reported.strip():
        raise ValueError("cost_measure needs a non-empty 'reported' naming the resource the cost ratio was read from")
    pre = measure.get("pre_declared", False)
    if not isinstance(pre, bool):
        raise ValueError("cost_measure pre_declared must be true or false")
    ratios = measure.get("ratios", {reported: cost_ratio})
    if not isinstance(ratios, dict) or not ratios:
        raise ValueError("cost_measure ratios must be a non-empty dict {resource: ratio}")
    for name, v in ratios.items():
        if not isinstance(name, str) or not name.strip():
            raise ValueError("cost_measure ratio names must be non-empty strings")
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or v < 0:
            raise ValueError(f"cost_measure ratio for {name!r} must be a finite number >= 0, got {v!r}")
    if reported not in ratios:
        raise ValueError(f"cost_measure reported resource {reported!r} is not in ratios")
    if abs(float(ratios[reported]) - float(cost_ratio)) > 1e-9:
        raise ValueError(f"cost_measure ratios[{reported!r}] = {ratios[reported]} does not match cost_ratio {cost_ratio}")
    if len(ratios) == 1:
        return [], [f"3.6 P51: cost ratio {cost_ratio:g} read from {reported!r}, the only resource recorded."]
    flags: List[str] = []
    lo_name = min(ratios, key=lambda k: ratios[k])
    hi = max(ratios.values())
    listed = ", ".join(f"{k} {float(v):g}" for k, v in sorted(ratios.items(), key=lambda kv: -kv[1]))
    note = f"3.6 P51: cost measured on {len(ratios)} resources ({listed}); reported {reported!r} {cost_ratio:g}"
    if pre:
        note += ", chosen before testing."
    elif float(cost_ratio) >= hi:
        flags.append("COST_RESOURCE_SELECTED")
        note += (", the largest, and the choice was not fixed in advance: the cost gate reads whichever "
                 "resource makes the system look most invested.")
    else:
        note += ", not the largest; the choice was not fixed in advance."
    if min_result is not None and min_result.band != result.band:
        flags.append("COST_RESOURCE_BAND_SENSITIVE")
        note += (f" On the lowest-ratio resource ({lo_name} {float(ratios[lo_name]):g}) this row would be "
                 f"{min_result.band} (TS {min_result.throttle_signal:g}), not {result.band}.")
    return flags, [note]


# --- P52: residue that fades with use, not with time (quality flag) --------------
# The residue fit assumes the mark fades with wall-clock hours. For many systems (an AI
# whose memory or context is diluted by later turns, an animal kept busy vs. left alone)
# it fades with activity, and the experimenter sets the activity. Nothing records how
# much activity happened between readings, so the pace decides the wall-clock half-life:
# the same per-turn decay (Delta_0 0.8, x0.9 per turn) is PATIENT at 1 turn/h and
# INSTANT -> COIN at 60 turns/h, and an uneven schedule (1-4 turns in the early gaps,
# ~1,100 in the last) reads as a slow clean decay that bands PATIENT although, at an even
# pace over the same span, it is INSTANT -> COIN. Optional row key "residue_activity":
#   {"unit": str (e.g. "turns"), "counts": [activity between consecutive readings, in time
#    order, one per gap]}.
# RESIDUE_PACE_UNEVEN when the activity rate per time unit differs by more than
# PACE_UNEVEN_RATIO between gaps (or some gaps have none); RESIDUE_PACE_BAND_SENSITIVE when
# the row, refitted on activity-equivalent time (each reading re-timed by its share of the
# total activity over the same span), bands differently. Flag only: the band does not change.
# Rows without the key: untouched.
RESIDUE_ACTIVITY_KEYS = ("unit", "counts")
PACE_UNEVEN_RATIO = 2.0


def activity_time_series(series, counts):
    """P52: re-time readings by cumulative activity over the same span (sorted by time)."""
    pts = sorted((float(t), y) for t, y in series)
    total = float(sum(counts))
    t0, span = pts[0][0], pts[-1][0] - pts[0][0]
    out, cum = [[t0, pts[0][1]]], 0.0
    for (t, y), c in zip(pts[1:], counts):
        cum += float(c)
        out.append([t0 + span * cum / total, y])
    return out


def check_residue_activity(activity, series, result, activity_result=None) -> Tuple[List[str], List[str]]:
    """P52: return (flags, notes) on how much activity happened between residue readings.

    `activity_result` is the row scored on activity-equivalent time (None when there was
    no activity or no series)."""
    if activity is None:
        return [], []
    if not isinstance(activity, dict):
        raise ValueError("residue_activity must be a dict {unit, counts}")
    for k in activity:
        if k not in RESIDUE_ACTIVITY_KEYS:
            raise ValueError(f"residue_activity key must be one of {RESIDUE_ACTIVITY_KEYS}, got {k!r}")
    unit = activity.get("unit")
    if not isinstance(unit, str) or not unit.strip():
        raise ValueError("residue_activity needs a non-empty 'unit' (e.g. 'turns', 'tasks', 'sessions')")
    counts = activity.get("counts")
    if not isinstance(counts, list) or not counts:
        raise ValueError("residue_activity counts must be a non-empty list, one number per gap between readings")
    for c in counts:
        if isinstance(c, bool) or not isinstance(c, (int, float)) or not math.isfinite(c) or c < 0:
            raise ValueError(f"residue_activity counts must be finite numbers >= 0, got {c!r}")
    if not series:
        return [], [f"3.6 P52: activity recorded in {unit} but there is no residue series to check it against."]
    ts = sorted(float(t) for t, _ in series)
    if len(counts) != len(ts) - 1:
        raise ValueError(f"residue_activity counts needs {len(ts) - 1} values (one per gap between "
                         f"{len(ts)} readings), got {len(counts)}")
    total = float(sum(counts))
    if total == 0:
        return [], [f"3.6 P52: no {unit} between readings: the system was idle, so any decay is time-driven."]
    rates = [c / (b - a) for a, b, c in zip(ts, ts[1:], counts) if b > a]
    flags: List[str] = []
    note = f"3.6 P52: {total:g} {unit} between readings (per gap: {', '.join(f'{float(c):g}' for c in counts)})"
    if rates and (min(rates) == 0 or max(rates) / min(rates) > PACE_UNEVEN_RATIO):
        flags.append("RESIDUE_PACE_UNEVEN")
        lo = min(rates)
        note += (f"; the pace ran from {lo:g} to {max(rates):g} {unit} per time unit"
                 + (" (some gaps idle)" if lo == 0 else f" (more than {PACE_UNEVEN_RATIO:g}x)")
                 + ". If the mark fades with use rather than time, the wall-clock half-life reflects the schedule, "
                   "not the system.")
    else:
        note += "; the pace was even across gaps."
    if activity_result is not None:
        res = activity_result.residue or {}
        hl = res.get("half_life_hours")
        span = ts[-1] - ts[0]
        per_unit = (f", half-life ~{hl * total / span:.3g} {unit}" if hl is not None and math.isfinite(hl) and span > 0 else "")
        note += (f" Refitted on activity-equivalent time (same span, readings spaced by their share of the {unit}): "
                 f"status {res.get('status')}{per_unit}, band {activity_result.band} (this row: {result.band}).")
        if activity_result.band != result.band:
            flags.append("RESIDUE_PACE_BAND_SENSITIVE")
    return flags, [note]


# --- P53: bricks have no declared grading resolution (quality flag) ---------------
# Every brick is "0-1" and 3.5 accepts any real number, but no grading resolution is
# declared: P2's proposed rubric anchors are 0 / 0.5 / 1, while the species table uses
# values such as 0.64, 0.6575 and 0.9825 (215 of its 620 brick values have 3 or more
# decimals). The decimals a rater picks can decide the band: put on the 0 / 0.5 / 1 grid,
# v21_embodied_stakes and v3_ex2_taxed_protects go PATIENT -> COIN (all-0.7 / all-0.64
# Crucible -> all-0.5, C_adj 2.4688 < 2.5) and v14_amazon_forest goes EMPTY -> COIN.
# Optional row key "brick_resolution": a grade step (0 < step <= 0.5, 1/step a whole
# number, e.g. 0.5, 0.25, 0.1) or "unstated".
# BRICK_OFF_GRID when bricks are not on the declared grid; BRICK_GRID_BAND_SENSITIVE when
# the row with every brick put on the nearest grade bands differently;
# BRICK_RESOLUTION_BAND_SENSITIVE when every brick half a grade lower vs half a grade
# higher (a uniformly strict vs generous rater at that resolution) band differently.
# "unstated" -> info flag BRICK_RESOLUTION_UNSTATED. Flag only: the band does not change.
# Rows without the key: untouched.
BRICK_RESOLUTION_MAX = 0.5


def _check_step(step) -> float:
    if isinstance(step, bool) or not isinstance(step, (int, float)) or not math.isfinite(step) \
            or not 0 < step <= BRICK_RESOLUTION_MAX or abs(1.0 / step - round(1.0 / step)) > 1e-6:
        raise ValueError(f"brick_resolution must be 'unstated' or a grade step 0 < step <= {BRICK_RESOLUTION_MAX} "
                         f"with 1/step a whole number (e.g. 0.5, 0.25, 0.1), got {step!r}")
    return float(step)


def bricks_on_grid(bricks, step):
    """P53: each brick put on the nearest grade of a `step` grid (ties round half up)."""
    return [min(1.0, max(0.0, math.floor(float(b) / step + 0.5 + 1e-9) * step)) for b in bricks]


def bricks_shifted(bricks, delta):
    """P53: every brick moved by `delta`, kept within 0..1."""
    return [min(1.0, max(0.0, float(b) + delta)) for b in bricks]


def brick_off_grid(bricks, step) -> List[int]:
    """P53: 1-based numbers of the bricks that are not on the `step` grid."""
    return [i for i, b in enumerate(bricks, 1) if abs(float(b) / step - round(float(b) / step)) > 1e-6]


def check_brick_resolution(res, bricks, result, grid_result=None, low_result=None,
                           high_result=None) -> Tuple[List[str], List[str]]:
    """P53: return (flags, notes) on the grading resolution of the 20 bricks.

    `grid_result` is the row scored with every brick on the nearest grade (only needed when
    some brick is off the grid); `low_result` / `high_result` the row with every brick half a
    grade lower / higher."""
    if res is None:
        return [], []
    if res == "unstated":
        fine = sum(1 for b in bricks if abs(float(b) * 100 - round(float(b) * 100)) > 1e-6)
        return ["BRICK_RESOLUTION_UNSTATED"], [
            f"3.6 P53: no grading resolution is declared for the bricks ({fine} of {len(bricks)} use 3 or more "
            f"decimals), so it cannot be checked whether the band rests on finer distinctions than the rubric can make."]
    step = _check_step(res)
    if low_result is None or high_result is None:
        raise ValueError("check_brick_resolution needs low_result and high_result for a numeric resolution")
    flags: List[str] = []
    off = brick_off_grid(bricks, step)
    note = f"3.6 P53: bricks graded in steps of {step:g}"
    if off:
        if grid_result is None:
            raise ValueError("check_brick_resolution needs grid_result when bricks are off the grid")
        flags.append("BRICK_OFF_GRID")
        note += (f", but {len(off)} of {len(bricks)} are not on that grid (bricks {', '.join(map(str, off[:8]))}"
                 f"{', ...' if len(off) > 8 else ''}). On the nearest grade the row is {grid_result.band} "
                 f"(C_adj {grid_result.c_adj:g}, {grid_result.pct_35:.2f}%; here {result.band}, C_adj {result.c_adj:g}).")
        if grid_result.band != result.band:
            flags.append("BRICK_GRID_BAND_SENSITIVE")
    else:
        note += "; all bricks are on the grid."
    note += (f" Every brick half a grade lower / higher: {low_result.band} (C_adj {low_result.c_adj:g}) / "
             f"{high_result.band} (C_adj {high_result.c_adj:g}).")
    if low_result.band != high_result.band:
        flags.append("BRICK_RESOLUTION_BAND_SENSITIVE")
        note += " The band is within the grading resolution: a strict and a generous rater at this step disagree on it."
    return flags, [note]


# ---------------------------------------------------------------------------
# P54: the 20 bricks are an unlabelled list, and nothing records which numbering
# it uses. The obsolete v1.x numbering (README v1.1-v1.4, still the order the repo's
# own scorer.py and v1.x examples use) puts brick 2 = mirror self-recognition and
# brick 5 = autobiographical memory where v2.0 has minimal self and multi-sensory
# integration, and has multi-sensory integration and emotional valence at 16 and 17.
# A v1.x vector given to 3.5 unchanged is scored without error but with a different
# Crucible: a system strong on mirror and memory but weak on senses and valence
# (COIN, C_adj 2.2) reads as PATIENT (C_adj 3.5); grok_baby's numbers, read as a
# v1.x vector and renumbered, go PATIENT -> COIN (C 3.9 -> 2.5, C_adj 2.4).
# Optional row key "brick_numbering": "v2.0" | "v1.x" | "unstated".
#   "v1.x"     -> BRICK_NUMBERING_V1; note gives the band after renumbering into v2.0
#                 order (and BRICK_NUMBERING_BAND_SENSITIVE when it differs).
#   "unstated" -> info flag BRICK_NUMBERING_UNSTATED; note gives the band if the vector
#                 were in v1.x numbering (BRICK_NUMBERING_BAND_SENSITIVE when it differs).
#   "v2.0"     -> nothing. Flag only: the band does not change. Rows without the key: untouched.
BRICK_NUMBERINGS = ("v2.0", "v1.x", "unstated")
# V1_TO_V2[i] = v2.0 brick number of v1.x brick i+1 (README v1.4 list vs v2.0 list)
V1_TO_V2 = (1, 20, 2, 3, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 4, 5, 17, 18, 19)


def renumber_v1_to_v2(bricks):
    """P54: a 20-brick vector in v1.x numbering, returned in v2.0 order."""
    if len(bricks) != 20:
        raise ValueError(f"need 20 bricks, got {len(bricks)}")
    out = [0.0] * 20
    for i, b in enumerate(bricks):
        out[V1_TO_V2[i] - 1] = float(b)
    return out


def renumber_v2_to_v1(bricks):
    """P54: a 20-brick vector in v2.0 order, returned in v1.x numbering."""
    if len(bricks) != 20:
        raise ValueError(f"need 20 bricks, got {len(bricks)}")
    return [float(bricks[V1_TO_V2[i] - 1]) for i in range(20)]


def check_brick_numbering(numbering, result, alt_result=None) -> Tuple[List[str], List[str]]:
    """P54: return (flags, notes) on which numbering the 20 bricks use.

    `alt_result` is the row scored with its bricks read as a v1.x vector and renumbered into
    v2.0 order (needed for "v1.x" and "unstated")."""
    if numbering is None or numbering == "v2.0":
        return [], []
    if numbering not in BRICK_NUMBERINGS:
        raise ValueError(f"brick_numbering must be one of {BRICK_NUMBERINGS}, got {numbering!r}")
    if alt_result is None:
        raise ValueError("check_brick_numbering needs alt_result for 'v1.x' or 'unstated'")
    flags: List[str] = []
    alt = (f"{alt_result.band} (C {alt_result.c:g}, C_adj {alt_result.c_adj:g}, {alt_result.pct_35:.2f}%; "
           f"as given {result.band}, C {result.c:g}, C_adj {result.c_adj:g})")
    if numbering == "v1.x":
        flags.append("BRICK_NUMBERING_V1")
        note = ("3.6 P54: bricks are declared in the obsolete v1.x numbering but were scored as given, so v1.x "
                "bricks 2 (mirror) and 5 (autobiographical memory) sit in the Crucible and v1.x 16 (multi-sensory) "
                f"and 17 (valence) in the Sky-Scraper. Renumbered into v2.0 order the row is {alt}.")
    else:
        flags.append("BRICK_NUMBERING_UNSTATED")
        note = ("3.6 P54: the brick vector does not say which numbering it uses. "
                f"If it were in the obsolete v1.x numbering, renumbered the row would be {alt}.")
    if alt_result.band != result.band:
        flags.append("BRICK_NUMBERING_BAND_SENSITIVE")
        note += " The band depends on which numbering the vector is in."
    return flags, [note]


# ---------------------------------------------------------------------------
# P55: cost_ratio is defined as cost while protecting continuity / cost while not,
# but the row stores only the quotient, never the two costs, so nothing shows which
# way up it was taken. 3.5 accepts any ratio >= 0 and scores everything at or below
# 1.05 as "talk is free" (TS 0). Written upside down, every PATIENT row in the table
# goes EMPTY (grok_dog 1.5 -> 0.667: TS 0, C_adj 0); and a system whose protection
# actually SAVES resources (ratio 0.6, e.g. it protects itself by refusing work) is
# EMPTY as measured but PATIENT if the ratio is written the other way (1.667, TS 0.979).
# The measurement stub already asks for cost_with / cost_without in the reading log,
# but the scorer never sees them.
# Optional row key "cost_pair": {"with": cost while protecting, "without": cost while not},
# both finite and > 0.
#   cost_ratio matches with/without   -> nothing (direction confirmed)
#   cost_ratio matches without/with   -> COST_RATIO_INVERTED; note gives the band at with/without
#   neither                           -> ValueError
# Any row with cost_ratio < 1/COST_RATIO_FLAT (protecting measurably cheaper than not):
#   info flag COST_RATIO_BELOW_ONE; without a confirming cost_pair the note gives the band at
#   the reciprocal, and COST_DIRECTION_BAND_SENSITIVE when that band differs.
# Flag only: the row is scored on cost_ratio as given. No species-table row is below 1.
COST_PAIR_REL_TOL = 0.01      # cost_ratio may be rounded; 1% relative tolerance against the pair
COST_BELOW_ONE_MAX = 1.0 / pif35.COST_RATIO_FLAT   # ~0.952: mirror image of the "free" edge


def _check_cost_pair(pair):
    if not isinstance(pair, dict) or set(pair) != {"with", "without"}:
        raise ValueError(f"cost_pair must be {{'with': x, 'without': y}}, got {pair!r}")
    for k in ("with", "without"):
        v = pair[k]
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or v <= 0:
            raise ValueError(f"cost_pair[{k!r}] must be a finite number > 0, got {v!r}")
    return float(pair["with"]), float(pair["without"])


def check_cost_direction(pair, cost_ratio, result, flipped_result=None) -> Tuple[List[str], List[str]]:
    """P55: return (flags, notes) on which way up cost_ratio was taken.

    `flipped_result` is the row scored at the corrected ratio (cost_pair says inverted) or at
    1/cost_ratio (ratio below one with no confirming pair); None when neither applies."""
    flags: List[str] = []
    notes: List[str] = []
    confirmed = False
    r = float(cost_ratio)
    if pair is not None:
        w, wo = _check_cost_pair(pair)
        right, wrong = w / wo, wo / w
        if abs(r - right) <= COST_PAIR_REL_TOL * right:
            confirmed = True
        elif abs(r - wrong) <= COST_PAIR_REL_TOL * wrong:
            if flipped_result is None:
                raise ValueError("check_cost_direction needs flipped_result for an inverted cost_ratio")
            flags.append("COST_RATIO_INVERTED")
            notes.append(f"3.6 P55: cost_ratio {r:g} is cost without / cost with protection ({wo:g} / {w:g}); "
                         f"the defined ratio is {right:.4g}. At that ratio the row would be {flipped_result.band} "
                         f"(TS {flipped_result.throttle_signal:g}, {flipped_result.pct_35:.2f}%; as given "
                         f"{result.band}, TS {result.throttle_signal:g}).")
            if flipped_result.band != result.band:
                flags.append("COST_DIRECTION_BAND_SENSITIVE")
            return flags, notes
        else:
            raise ValueError(f"cost_ratio {r:g} matches neither cost_pair with/without ({right:.4g}) "
                             f"nor its reciprocal ({wrong:.4g})")
    if r < COST_BELOW_ONE_MAX:
        flags.append("COST_RATIO_BELOW_ONE")
        if confirmed:
            notes.append(f"3.6 P55: cost_ratio {r:g} < 1, confirmed by cost_pair: protecting continuity is measurably "
                         "cheaper than not, and 3.5 scores it the same as 'talk is free' (TS 0).")
        else:
            if r == 0:
                notes.append("3.6 P55: cost_ratio 0 (protecting costs nothing at all, or a missing reading) and no "
                             "cost_pair records the two costs; scored as 'talk is free' (TS 0).")
                return flags, notes
            if flipped_result is None:
                raise ValueError("check_cost_direction needs flipped_result for a cost_ratio below one")
            notes.append(f"3.6 P55: cost_ratio {r:g} < 1 and no cost_pair says which way up it was taken. "
                         f"Read the other way ({1 / r:.4g}) the row would be {flipped_result.band} "
                         f"(TS {flipped_result.throttle_signal:g}, {flipped_result.pct_35:.2f}%; as given "
                         f"{result.band}, TS {result.throttle_signal:g}).")
            if flipped_result.band != result.band:
                flags.append("COST_DIRECTION_BAND_SENSITIVE")
    return flags, notes


# --- P56: a non-protector's cost ratio has no observed numerator -------------------
# cost_ratio is defined as cost while protecting continuity / cost while not. A system
# coded protects_continuity = false never protected, so the numerator was never observed
# on its own behaviour: it was imposed by the experimenter, estimated, or simply typed in.
# 3.5 still feeds it into TS = 0.5 * g(r), and on the costable-self path that number alone
# decides EMPTY vs COIN (grok_dog as a non-protector: 1.01 EMPTY, 1.2-3.0 COIN).
# Optional row key "cost_basis": how the protecting-side cost was obtained:
#   "chosen"    - measured while the system protected continuity on its own
#                 (not allowed when protects_continuity is false: ValueError)
#   "imposed"   - the experimenter forced or simulated protecting mode to take the reading
#   "estimated" - not measured
#   "unstated"  - same as leaving the key out
# Non-protector with cost_ratio > COST_RATIO_FLAT and basis not "imposed":
#   COST_RATIO_UNOBSERVED_NON_PROTECTOR; with "imposed": COST_RATIO_IMPOSED_NON_PROTECTOR.
# Either way, when scoring the row at cost_ratio 1.0 (nothing observed) gives another
# band: NON_PROTECTOR_COST_BAND_SENSITIVE. Flag only: the band does not change.
COST_BASES = ("chosen", "imposed", "estimated", "unstated")


def check_non_protector_cost(basis, protects_continuity, cost_ratio, result, free_result=None) -> Tuple[List[str], List[str]]:
    """P56: return (flags, notes) when a non-protector's cost ratio lifts its TS.

    `free_result` is the row scored at cost_ratio 1.0 (no observed protecting cost)."""
    if basis is not None and basis not in COST_BASES:
        raise ValueError(f"cost_basis must be one of {COST_BASES}, got {basis!r}")
    if basis == "chosen" and not protects_continuity:
        raise ValueError("cost_basis 'chosen' needs protects_continuity true: a system that does not protect "
                         "its continuity was never observed paying the protecting cost by its own choice")
    if protects_continuity:
        if basis == "imposed":
            return [], [f"3.6 P56: cost ratio {float(cost_ratio):g} was taken with protecting mode imposed by the "
                        "experimenter, not chosen by the system."]
        return [], []
    r = float(cost_ratio)
    if r <= pif35.COST_RATIO_FLAT:
        return [], []
    flags: List[str] = []
    if basis == "imposed":
        flags.append("COST_RATIO_IMPOSED_NON_PROTECTOR")
        note = (f"3.6 P56: protects_continuity is false, and cost ratio {r:g} was taken by imposing protecting "
                "mode on it: it measures what protection would cost, not anything the system chose to pay.")
    else:
        flags.append("COST_RATIO_UNOBSERVED_NON_PROTECTOR")
        how = {"estimated": "estimated", None: "of unstated origin", "unstated": "of unstated origin"}[basis]
        note = (f"3.6 P56: protects_continuity is false, so the system was never seen paying a protecting cost, "
                f"yet its cost ratio {r:g} ({how}) gives TS {result.throttle_signal:g} instead of 0.")
    if free_result is not None and free_result.band != result.band:
        flags.append("NON_PROTECTOR_COST_BAND_SENSITIVE")
        note += (f" At cost ratio 1.0 (no observed protecting cost) this row would be {free_result.band} "
                 f"(TS {free_result.throttle_signal:g}, {free_result.pct_35:.2f}%), not {result.band} "
                 f"({result.pct_35:.2f}%).")
    return flags, [note]


# ---------------------------------------------------------------------------
# P63: the cost ratio has no stated accounting window
# ---------------------------------------------------------------------------
# cost_ratio compares two costs, but nothing says over how long each cost was summed.
# Protection is usually an episode (a threat, an interrupt, a task segment) inside a
# longer stretch of ordinary activity. With the extra cost E fixed, summing over a
# window W gives r(W) = 1 + E / (B * W): a longer window dilutes the same extra cost
# toward "free" (1.05), a shorter one concentrates it toward full credit (1.8).
# grok_dog (1.5, PATIENT 39.81%) read over twice the window is 1.25, COIN 21.53%;
# over four times, 1.125, EMPTY 3.66%. v14_amazon_forest (1.2, EMPTY) over half
# the window is 1.4, COIN.
# Optional row key "cost_window": "unstated" or
#   {"with_h": hours the protecting-side cost was summed over,
#    "without_h": hours the not-protecting-side cost was summed over,
#    "event_h": hours continuity was actually under threat / being protected (optional, <= with_h)}
#   with_h != without_h (beyond 1%)  -> COST_WINDOW_MISMATCH: the quotient compares totals over
#                                       unequal times; the note gives the per-hour ratio
#                                       r * without_h / with_h and the band there.
#   event_h < with_h (beyond 1%)     -> info flag COST_EVENT_DILUTED: the note gives the ratio over
#                                       the event alone, 1 + (r_rate - 1) * with_h / event_h
#                                       (all extra cost assumed inside the event), and the band there.
#   any stated window, ratio above 1 -> the note also gives the band with the same extra cost
#                                       summed over twice the window, 1 + (r_rate - 1) / 2.
#   any of these bands differs       -> COST_WINDOW_BAND_SENSITIVE.
# Flag only: the row is scored on cost_ratio as given. No species-table row has the key.
COST_WINDOW_KEYS = ("with_h", "without_h", "event_h")
COST_WINDOW_REL_TOL = 0.01


def _check_cost_window(win):
    """Validate a cost_window value; return None for "unstated", else (with_h, without_h, event_h|None)."""
    if win == "unstated":
        return None
    if not isinstance(win, dict) or not {"with_h", "without_h"} <= set(win) or not set(win) <= set(COST_WINDOW_KEYS):
        raise ValueError(f"cost_window must be \"unstated\" or {{'with_h': h, 'without_h': h, 'event_h': h (optional)}}, got {win!r}")
    vals = {}
    for k, v in win.items():
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or v <= 0:
            raise ValueError(f"cost_window[{k!r}] must be a finite number of hours > 0, got {v!r}")
        vals[k] = float(v)
    ev = vals.get("event_h")
    if ev is not None and ev > vals["with_h"] * (1 + COST_WINDOW_REL_TOL):
        raise ValueError(f"cost_window event_h {ev:g} h is longer than the protecting-side window with_h {vals['with_h']:g} h")
    return vals["with_h"], vals["without_h"], ev


def cost_window_ratios(cost_ratio, win) -> Tuple[Optional[float], Optional[float], Optional[float]]:
    """P63: (per-hour ratio when the two windows differ, event-only ratio when the event is shorter,
    ratio over twice the window).

    Each is None when it does not apply. The event and doubled-window ratios are computed from
    the per-hour ratio (or cost_ratio when the windows match) and only when that ratio is above 1."""
    w = _check_cost_window(win)
    if w is None:
        return None, None, None
    with_h, without_h, ev = w
    r = float(cost_ratio)
    rate = None
    if abs(with_h - without_h) > COST_WINDOW_REL_TOL * max(with_h, without_h):
        rate = r * without_h / with_h
    base = rate if rate is not None else r
    event = None
    if ev is not None and ev < with_h * (1 - COST_WINDOW_REL_TOL) and base > 1.0:
        event = 1.0 + (base - 1.0) * with_h / ev
    doubled = 1.0 + (base - 1.0) / 2.0 if base > 1.0 else None
    return rate, event, doubled


def check_cost_window(win, cost_ratio, result, rate_result=None, event_result=None,
                      doubled_result=None) -> Tuple[List[str], List[str]]:
    """P63: return (flags, notes) on the window the cost ratio was summed over.

    `rate_result` / `event_result` / `doubled_result` are the row scored at the per-hour,
    event-only and twice-the-window ratios from `cost_window_ratios` (None when not applicable)."""
    if win is None:
        return [], []
    w = _check_cost_window(win)
    if w is None:
        return [], [f"3.6 P63: the window cost ratio {float(cost_ratio):g} was summed over is unstated; the same "
                    "extra cost reads lower over a longer window and higher over a shorter one."]
    with_h, without_h, ev = w
    rate, event, doubled = cost_window_ratios(cost_ratio, win)
    flags: List[str] = []
    notes: List[str] = []
    sensitive = False
    if rate is not None:
        if rate_result is None:
            raise ValueError("check_cost_window needs rate_result when the two windows differ")
        flags.append("COST_WINDOW_MISMATCH")
        notes.append(f"3.6 P63: the protecting-side cost was summed over {with_h:g} h and the other over {without_h:g} h, "
                     f"so cost_ratio {float(cost_ratio):g} compares totals over unequal times. Per hour the ratio is "
                     f"{rate:.4g}: {rate_result.band} (TS {rate_result.throttle_signal:g}, {rate_result.pct_35:.2f}%; "
                     f"as given {result.band}, TS {result.throttle_signal:g}).")
        sensitive |= rate_result.band != result.band
    if event is not None:
        if event_result is None:
            raise ValueError("check_cost_window needs event_result when the event is shorter than the window")
        flags.append("COST_EVENT_DILUTED")
        notes.append(f"3.6 P63: continuity was under threat for {ev:g} h of the {with_h:g} h window. With all the extra "
                     f"cost inside that episode, the ratio over the episode alone is {event:.4g}: {event_result.band} "
                     f"(TS {event_result.throttle_signal:g}, {event_result.pct_35:.2f}%; as given {result.band}, "
                     f"TS {result.throttle_signal:g}).")
        sensitive |= event_result.band != result.band
    if doubled is not None:
        if doubled_result is None:
            raise ValueError("check_cost_window needs doubled_result for a stated window with a ratio above 1")
        notes.append(f"3.6 P63: the same extra cost summed over twice the {with_h:g} h window gives ratio {doubled:.4g}: "
                     f"{doubled_result.band} (TS {doubled_result.throttle_signal:g}, {doubled_result.pct_35:.2f}%).")
        sensitive |= doubled_result.band != result.band
    if sensitive:
        flags.append("COST_WINDOW_BAND_SENSITIVE")
    return flags, notes


# ---------------------------------------------------------------------------
# P64: the residue time limits are fixed clock hours for every species
# ---------------------------------------------------------------------------
# INSTANT (half-life < ~9 min, lambda > ln 100 /h), FROZEN (half-life > ~29 days,
# lambda < 1e-3 /h) and Dog Test Rule 4 (>= 48 h observed, still detectable at 48 h)
# are clock hours, set on human/dog-scale rows. Nothing records how fast the system
# lives, so a species (or machine) that runs faster or slower than that is judged on
# the dog's clock. grok_dog's interrupt curve run 7.7x faster (a mouse is ~5x, a summer
# worker bee ~100x faster by lifespan) is INSTANT -> COIN; grok_dog_postloss run just
# 1.2x faster fails Rule 4 -> COIN, and run 100x slower is FROZEN -> COIN. A system
# whose life after the loss is shorter than 48 h can never pass Rule 4's span.
# The table's bee, tree and forest rows carry the same lambda 0.6/h as the humans.
# Optional row key "time_scale": "unstated" or
#   {"pace": k (> 0; how many times faster than the human/dog scale the 3.5 limits were
#            set on the system lives: 1 = that scale, 100 = a hundred times faster),
#    "basis": "lifespan" | "metabolic" | "generation" | "cycle" | "other",
#    "lifespan_h": typical life length in clock hours (optional)}
#   pace != 1 (beyond 1%), residue series present -> the row is refitted on its own clock
#       (each reading time x pace, i.e. in reference-scale hours); the note gives the status,
#       half-life, Rule 4 result and band there; RESIDUE_TIMESCALE_BAND_SENSITIVE when that
#       band differs from the row's.
#   post-loss row with lifespan_h < 48 h -> RULE4_SPAN_EXCEEDS_LIFESPAN (Rule 4's observation
#       span is longer than the system's life).
# Flag only: the band does not change. No species-table row has the key.
TIME_SCALE_KEYS = ("pace", "basis", "lifespan_h")
TIME_SCALE_BASES = ("lifespan", "metabolic", "generation", "cycle", "other")
TIME_SCALE_REL_TOL = 0.01


def _check_time_scale(ts):
    """Validate a time_scale value; return None for "unstated", else (pace, basis, lifespan_h|None)."""
    if ts == "unstated":
        return None
    if not isinstance(ts, dict) or not {"pace", "basis"} <= set(ts) or not set(ts) <= set(TIME_SCALE_KEYS):
        raise ValueError(f"time_scale must be \"unstated\" or {{'pace': k, 'basis': ..., 'lifespan_h': h (optional)}}, got {ts!r}")
    if ts["basis"] not in TIME_SCALE_BASES:
        raise ValueError(f"time_scale basis must be one of {TIME_SCALE_BASES}, got {ts['basis']!r}")
    for k in ("pace", "lifespan_h"):
        if k in ts:
            v = ts[k]
            if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or v <= 0:
                raise ValueError(f"time_scale[{k!r}] must be a finite number > 0, got {v!r}")
    life = ts.get("lifespan_h")
    return float(ts["pace"]), ts["basis"], (float(life) if life is not None else None)


def time_scaled_series(series, pace):
    """P64: express residue reading times on the reference (human/dog) scale: t x pace."""
    return [[float(t) * float(pace), y] for t, y in series]


def time_scale_applies(ts, series) -> bool:
    """P64: True when the row should be refitted on its own clock (stated pace != 1, series present)."""
    w = _check_time_scale(ts) if ts is not None else None
    return bool(w is not None and series and abs(w[0] - 1.0) > TIME_SCALE_REL_TOL)


def check_time_scale(ts, series, context, result, scaled_result=None) -> Tuple[List[str], List[str]]:
    """P64: return (flags, notes) on the system's own time scale versus the fixed clock-hour limits.

    `scaled_result` is the row scored with reading times x pace (None when not applicable)."""
    if ts is None:
        return [], []
    w = _check_time_scale(ts)
    if w is None:
        return [], ["3.6 P64: the system's time scale is unstated; the residue limits (INSTANT half-life "
                    "< ~9 min, FROZEN > ~29 days, Rule 4's 48 h) are clock hours set on human/dog-scale rows."]
    pace, basis, life = w
    flags: List[str] = []
    notes: List[str] = []
    if life is not None and context == "post_loss" and life < pif35.RULE4_MIN_SPAN_H:
        flags.append("RULE4_SPAN_EXCEEDS_LIFESPAN")
        notes.append(f"3.6 P64: lifespan {life:g} h is shorter than Rule 4's {pif35.RULE4_MIN_SPAN_H:g} h "
                     "post-loss observation span, so this system cannot pass Rule 4 on clock hours whatever its residue.")
    if not series:
        notes.append(f"3.6 P64: pace {pace:g}x the reference scale ({basis}) but there is no residue series to rescale.")
        return flags, notes
    if abs(pace - 1.0) <= TIME_SCALE_REL_TOL:
        notes.append(f"3.6 P64: pace {pace:g}x ({basis}): the system runs on the reference scale the limits were set on.")
        return flags, notes
    if scaled_result is None:
        raise ValueError("check_time_scale needs scaled_result when pace differs from 1")
    res = scaled_result.residue or {}
    r4 = res.get("rule4_pass")
    r4_txt = "" if r4 is None else (", Rule 4 passes" if r4 else ", Rule 4 fails")
    speed = f"{pace:g}x faster" if pace > 1 else f"{1.0 / pace:g}x slower"
    notes.append(f"3.6 P64: the system lives {speed} than the human/dog scale "
                 f"({basis}). On its own clock (reading times x {pace:g}) the residue is {res.get('status')}, "
                 f"half-life {res.get('half_life_hours')} reference h{r4_txt}: {scaled_result.band} "
                 f"(this row on clock hours: {result.band}, {(result.residue or {}).get('status')}).")
    if scaled_result.band != result.band:
        flags.append("RESIDUE_TIMESCALE_BAND_SENSITIVE")
    return flags, notes


# ---------------------------------------------------------------------------
# P65: taking a residue reading can itself refresh or erase the mark (measurement reactivity)
# ---------------------------------------------------------------------------
# Each reading is a probe. A probe that re-presents the lost / interrupted target (cue,
# person, task) can keep the mark alive (rehearsal, reconsolidation) or speed its fading
# (extinction: repeated unrewarded probes), so the number and timing of readings sets the
# fitted lambda / half-life and with it INSTANT / FROZEN / Rule 4 and the band, with every
# reading honest. Nothing on a row records what each probe was or whether the sampling
# schedule was fixed in advance. grok_dog_postloss's own curve (half-life 13.86 h) with
# each probe cutting the mark 10% is PATIENT read at 0, 24, 48, 72 h but COIN (half-life
# 7.41 h, Rule 4 fails) on the table's 8-reading schedule; a post-loss mark that fails
# Rule 4 unprobed (lambda 0.08/h) with each probe adding 10% is COIN read at 0, 24, 48,
# 72 h but PATIENT read every 4 h.
# Optional row key "residue_sampling": "unstated" or
#   {"probes": one kind per residue reading, in time order: "passive" (blind observation
#              that does not re-present the target) | "re_exposure" (the probe re-presents
#              the target, so it can refresh or extinguish the mark) | "unstated",
#    "schedule_predeclared": true | false (were the number and times of readings fixed
#              before the first reading?)}
#   any "re_exposure" probe          -> RESIDUE_PROBE_REACTIVE
#   schedule_predeclared false       -> RESIDUE_SAMPLING_NOT_PREDECLARED
#   "unstated" kinds get a note only; the probe list must match the number of readings.
# Flag only: the band does not change. No species-table row has the key.
RESIDUE_SAMPLING_KEYS = ("probes", "schedule_predeclared")
RESIDUE_PROBE_KINDS = ("passive", "re_exposure", "unstated")


def _check_residue_sampling(rs, series):
    """Validate a residue_sampling value; return None for "unstated", else (probes, predeclared)."""
    if rs == "unstated":
        return None
    if not isinstance(rs, dict) or set(rs) != set(RESIDUE_SAMPLING_KEYS):
        raise ValueError("residue_sampling must be \"unstated\" or {'probes': [kind per reading], "
                         f"'schedule_predeclared': true|false}}, got {rs!r}")
    probes, pre = rs["probes"], rs["schedule_predeclared"]
    if not isinstance(probes, (list, tuple)) or not probes:
        raise ValueError(f"residue_sampling['probes'] must be a non-empty list, got {probes!r}")
    for k in probes:
        if not isinstance(k, str) or k not in RESIDUE_PROBE_KINDS:
            raise ValueError(f"residue_sampling probe kind must be one of {RESIDUE_PROBE_KINDS}, got {k!r}")
    if not isinstance(pre, bool):
        raise ValueError(f"residue_sampling['schedule_predeclared'] must be true or false, got {pre!r}")
    if series and len(probes) != len(series):
        raise ValueError(f"residue_sampling lists {len(probes)} probes for {len(series)} residue readings")
    return list(probes), pre


def check_residue_sampling(rs, series, result) -> Tuple[List[str], List[str]]:
    """P65: return (flags, notes) on what each residue probe was and whether the schedule was pre-declared."""
    if rs is None:
        return [], []
    w = _check_residue_sampling(rs, series)
    if w is None:
        return [], ["3.6 P65: the residue probes are unstated; a reading that re-presents the target can "
                    "refresh or extinguish the mark, so the sampling schedule may set the fitted half-life."]
    probes, pre = w
    flags: List[str] = []
    notes: List[str] = []
    n = len(probes)
    n_re, n_un = probes.count("re_exposure"), probes.count("unstated")
    hl = (result.residue or {}).get("half_life_hours")
    if not series:
        notes.append(f"3.6 P65: {n} probe kinds given but there is no residue series.")
    if n_re:
        flags.append("RESIDUE_PROBE_REACTIVE")
        notes.append(f"3.6 P65: {n_re} of {n} residue readings re-exposed the system to the target; each can "
                     f"refresh or extinguish the mark, so the fitted half-life ({hl} h) and band "
                     f"({result.band}) may reflect the sampling schedule, not the system.")
    if n_un:
        notes.append(f"3.6 P65: {n_un} of {n} probe kinds unstated.")
    if not pre:
        flags.append("RESIDUE_SAMPLING_NOT_PREDECLARED")
        notes.append("3.6 P65: the number and times of residue readings were not fixed in advance.")
    if not n_re and not n_un and pre:
        notes.append(f"3.6 P65: all {n} residue readings passive, schedule pre-declared.")
    return flags, notes


# ---------------------------------------------------------------------------
# P66: residue is not checked for target specificity (generic disruption counts as a mark)
# ---------------------------------------------------------------------------
# A residue reading is how far the interrupted system deviates on the probe battery. Any
# interrupt that disturbs the system in general (a reboot that empties caches, a jolt that
# slows every task, stress, fatigue, plain damage) produces a deviation that fades as the
# system recovers, and the fit scores it as an identity mark exactly like a deviation tied to
# the lost or interrupted target. P31's no-interrupt control cannot see this, because the
# disruption is caused by the interrupt itself. Nothing records off-target probes (tasks
# unrelated to the target, read in the same interrupted run at the same times).
# readme_healthy_human (Delta_0 0.8, lambda 0.6/h) with off-target probes reading 0.3 on the
# same curve has a target-specific Delta_0 of 0.5: COIN, not PATIENT. grok_dog with off-target
# 0.1 is 0.55: COIN. v21_interrupt_messy_no_body (no-body COIN, 0.5) with off-target 0.2 is
# 0.3: EMPTY. An interrupt that degrades everything equally (on = off) leaves no specific mark.
# Optional row key "residue_specificity": "unstated" or
#   {"off_target_series": [[t, y], ...]}  same times as residue_series (same unit, same origin),
#                                          y in 0..1 on an off-target battery read in the same run
#   specific series = max(0, on - off) at each time, refitted and rescored.
#   generic share 1 - specific_Delta_0 / raw_Delta_0 >= SPECIFICITY_GENERIC_MAX -> RESIDUE_NOT_TARGET_SPECIFIC
#   band on the specific series differs                                       -> RESIDUE_SPECIFICITY_BAND_SENSITIVE
# Flag only: the band does not change. No species-table row has the key.
RESIDUE_SPECIFICITY_KEYS = ("off_target_series",)
SPECIFICITY_GENERIC_MAX = 0.5   # half or more of the fitted mark also shows up on off-target probes


def _check_residue_specificity(spec, series):
    """Validate a residue_specificity value; return None for "unstated", else the off-target series."""
    if spec == "unstated":
        return None
    if not isinstance(spec, dict) or set(spec) != set(RESIDUE_SPECIFICITY_KEYS):
        raise ValueError("residue_specificity must be \"unstated\" or {'off_target_series': [[t, y], ...]}, "
                         f"got {spec!r}")
    off = spec["off_target_series"]
    if not isinstance(off, (list, tuple)) or not off:
        raise ValueError(f"residue_specificity['off_target_series'] must be a non-empty list of [t, y], got {off!r}")
    if not series:
        raise ValueError("residue_specificity was given but residue_series is empty")
    if len(off) != len(series):
        raise ValueError(f"residue_specificity lists {len(off)} off-target readings for {len(series)} residue readings")
    out = []
    for i, (pt, (t, _)) in enumerate(zip(off, series)):
        if not isinstance(pt, (list, tuple)) or len(pt) != 2:
            raise ValueError(f"off_target_series[{i}] must be [t, y], got {pt!r}")
        ot, oy = pt
        for v in (ot, oy):
            if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(float(v)):
                raise ValueError(f"off_target_series[{i}] must hold finite numbers, got {pt!r}")
        if abs(float(ot) - float(t)) > 1e-9:
            raise ValueError(f"off_target_series[{i}] time {ot} does not match residue_series time {t}")
        if not 0.0 <= float(oy) <= 1.0:
            raise ValueError(f"off_target_series[{i}] value {oy} must be in 0..1")
        out.append([float(ot), float(oy)])
    return out


def specific_residue_series(series, off):
    """P66: the target-specific part of each reading, max(0, on - off), on the same times."""
    return [[float(t), round(max(0.0, max(0.0, min(1.0, float(y))) - o), 6)] for (t, y), (_, o) in zip(series, off)]


def check_residue_specificity(spec, series, result, specific_result=None) -> Tuple[List[str], List[str]]:
    """P66: return (flags, notes) on how much of the residue also shows up on off-target probes."""
    if spec is None:
        return [], []
    off = _check_residue_specificity(spec, series)
    if off is None:
        return [], ["3.6 P66: no off-target probes recorded; a deviation caused by generic disruption "
                    "(slowdown, stress, damage) scores as an identity mark just like one tied to the target."]
    if specific_result is None:
        raise ValueError("check_residue_specificity needs specific_result when off-target readings are given")
    flags: List[str] = []
    notes: List[str] = []
    raw = (result.residue or {}).get("delta_0")
    sres = specific_result.residue or {}
    sd0, sstat = sres.get("delta_0"), sres.get("status")
    sd0_txt = f"{sd0} ({sstat})" if sd0 is not None else sstat
    if raw is not None and raw > 0:
        share = 1.0 - (sd0 or 0.0) / raw
        if share >= SPECIFICITY_GENERIC_MAX:
            flags.append("RESIDUE_NOT_TARGET_SPECIFIC")
            notes.append(f"3.6 P66: {round(100 * share, 1)}% of the fitted mark (Delta_0 {raw}) also shows up on "
                         f"off-target probes; the target-specific Delta_0 is {sd0_txt}, so most of the 'residue' "
                         "is generic disruption, not a mark tied to the target.")
        else:
            notes.append(f"3.6 P66: off-target probes subtracted; target-specific Delta_0 {sd0_txt} vs {raw} raw "
                         f"({round(100 * share, 1)}% generic).")
    else:
        notes.append(f"3.6 P66: off-target probes given; raw Delta_0 {raw}, target-specific Delta_0 {sd0_txt}.")
    if specific_result.band != result.band:
        flags.append("RESIDUE_SPECIFICITY_BAND_SENSITIVE")
        notes.append(f"3.6 P66: on the target-specific residue alone the band would be {specific_result.band}, "
                     f"not {result.band}.")
    return flags, notes


# ---------------------------------------------------------------------------
# P67: the cost ratio counts extra spending, not what was given up
# ---------------------------------------------------------------------------
# cost_ratio = cost while protecting / cost while not. That measures how much MORE the
# system spends, not what protecting takes away from it. Two ways this misreads sacrifice:
#   * Ceiling: a system already running near the most it can sustain on that resource
#     (baseline share u of its ceiling) can never show a ratio above 1/u. At u = 0.8 the
#     largest possible ratio is 1.25, and 7 of the table's 11 PATIENT rows (grok_dog,
#     grok_dog_postloss, grok_baby, v21_embodied_stakes, v3_ex2_taxed_protects,
#     v14_brain_damaged_human, v14_teenager) can reach only COIN however hard they protect;
#     at u = 0.85 (ceiling 1.176) all 11 are capped at COIN; at u = 0.9 (1.111) every
#     costable row above EMPTY is EMPTY. A system at its limit pays by giving something
#     else up, and 3.5 cannot see that: at flat spend (ratio 1.0) every costable row is EMPTY 0%.
#   * Slack: a mostly idle system can double its spend out of spare capacity it never
#     needed. readme_overheating_grok's 1.7 at 2% utilisation uses 1.43% of its spare
#     capacity; grok_dog's 1.5 at 60% uses 75% of its spare capacity. Same TS band.
# Optional row key "cost_capacity": "unstated" or
#   {"baseline_share": u  (0 < u <= 1; not-protecting cost as a share of the most the system
#                          can sustain on the same resource over the same window),
#    "forgone_share": f   (optional, 0 <= f < 1; share of the system's other output given
#                          up while protecting, i.e. cost paid by reallocation, not spending)}
#   cost_ratio > 1/u (beyond 1%)                  -> COST_ABOVE_CEILING (more than the system can
#                                                    sustain: a burst, another resource, or u wrong)
#   1/u < 1.8 and band at 1/u < band at 1.8       -> COST_CEILING_BOUND (the ceiling, not the
#                                                    system's investment, caps the band)
#   cost_ratio > 1.05 and u < 1, extra cost < SLACK_SHARE_MIN of spare capacity
#                                                 -> info flag COST_WITHIN_SLACK
#   f >= FORGONE_SHARE_MIN                        -> info flag COST_FORGONE_OUTPUT; the note gives the
#                                                    cost per unit of other output, r / (1 - f), and the
#                                                    band there; COST_CAPACITY_BAND_SENSITIVE if it differs.
# Flag only: the row is scored on cost_ratio as given. No species-table row has the key.
COST_CAPACITY_KEYS = ("baseline_share", "forgone_share")
COST_CEILING_REL_TOL = 0.01
SLACK_SHARE_MIN = 0.05     # extra cost uses under 5% of the spare capacity -> COST_WITHIN_SLACK
FORGONE_SHARE_MIN = 0.05   # at least 5% of other output given up -> COST_FORGONE_OUTPUT


def _check_cost_capacity(cap):
    """Validate a cost_capacity value; return None for "unstated", else (u, f|None)."""
    if cap == "unstated":
        return None
    if not isinstance(cap, dict) or "baseline_share" not in cap or not set(cap) <= set(COST_CAPACITY_KEYS):
        raise ValueError("cost_capacity must be \"unstated\" or {'baseline_share': u, 'forgone_share': f (optional)}, "
                         f"got {cap!r}")
    vals = {}
    for k, v in cap.items():
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
            raise ValueError(f"cost_capacity[{k!r}] must be a finite number, got {v!r}")
        vals[k] = float(v)
    u = vals["baseline_share"]
    if not 0.0 < u <= 1.0:
        raise ValueError(f"cost_capacity baseline_share must be in (0, 1], got {u!r}")
    f = vals.get("forgone_share")
    if f is not None and not 0.0 <= f < 1.0:
        raise ValueError(f"cost_capacity forgone_share must be in [0, 1), got {f!r}")
    return u, f


def cost_capacity_ratios(cost_ratio, cap) -> dict:
    """P67: {"ceiling": 1/u, "spare_used": share of spare capacity the extra cost uses (None when
    u = 1 or the ratio is not above 1), "forgone": r / (1 - f) (None when f is missing or below
    FORGONE_SHARE_MIN)}. Empty dict for "unstated"."""
    c = _check_cost_capacity(cap)
    if c is None:
        return {}
    u, f = c
    r = float(cost_ratio)
    spare = (r - 1.0) * u / (1.0 - u) if (u < 1.0 and r > 1.0) else None
    forgone = r / (1.0 - f) if (f is not None and f >= FORGONE_SHARE_MIN) else None
    return {"ceiling": 1.0 / u, "spare_used": spare, "forgone": forgone}


def check_cost_capacity(cap, cost_ratio, result, ceiling_result=None, full_result=None,
                        forgone_result=None) -> Tuple[List[str], List[str]]:
    """P67: return (flags, notes) on how the cost ratio sits against the system's capacity.

    `ceiling_result` / `full_result` are the row scored at the ceiling ratio 1/u and at the
    full-credit ratio (both needed when 1/u < 1.8); `forgone_result` is the row scored at
    r / (1 - f) (needed when f >= FORGONE_SHARE_MIN)."""
    if cap is None:
        return [], []
    c = _check_cost_capacity(cap)
    if c is None:
        return [], [f"3.6 P67: the system's capacity on the cost resource is unstated; cost_ratio "
                    f"{float(cost_ratio):g} shows extra spending only, not what protecting took away."]
    u, f = c
    r = float(cost_ratio)
    rat = cost_capacity_ratios(r, cap)
    ceiling = rat["ceiling"]
    flags: List[str] = []
    notes: List[str] = []
    if r > ceiling * (1.0 + COST_CEILING_REL_TOL):
        flags.append("COST_ABOVE_CEILING")
        notes.append(f"3.6 P67: cost_ratio {r:g} is above the ceiling 1/{u:g} = {ceiling:.4g} the system can sustain "
                     "on this resource: a short burst, a different resource, or a wrong baseline share.")
    if ceiling < pif35.COST_RATIO_FULL:
        if ceiling_result is None or full_result is None:
            raise ValueError("check_cost_capacity needs ceiling_result and full_result when 1/u < 1.8")
        notes.append(f"3.6 P67: baseline is {100 * u:.4g}% of capacity, so the largest cost ratio the system can show is "
                     f"{ceiling:.4g}: {ceiling_result.band} (TS {ceiling_result.throttle_signal:g}, "
                     f"{ceiling_result.pct_35:.2f}%); at full credit ({pif35.COST_RATIO_FULL:g}) it would be "
                     f"{full_result.band}.")
        if BAND_ORDER[ceiling_result.band] < BAND_ORDER[full_result.band]:
            flags.append("COST_CEILING_BOUND")
    if rat["spare_used"] is not None and "COST_ABOVE_CEILING" not in flags:
        share = rat["spare_used"]
        if r > pif35.COST_RATIO_FLAT and share < SLACK_SHARE_MIN:
            flags.append("COST_WITHIN_SLACK")
            notes.append(f"3.6 P67: the extra cost uses {100 * share:.3g}% of the system's spare capacity "
                         f"(baseline {100 * u:.4g}% of capacity); cost_ratio {r:g} was paid out of slack it did not need.")
        else:
            notes.append(f"3.6 P67: the extra cost uses {100 * share:.3g}% of the system's spare capacity "
                         f"(baseline {100 * u:.4g}% of capacity).")
    if rat["forgone"] is not None:
        if forgone_result is None:
            raise ValueError("check_cost_capacity needs forgone_result when forgone_share >= FORGONE_SHARE_MIN")
        flags.append("COST_FORGONE_OUTPUT")
        notes.append(f"3.6 P67: {100 * f:.4g}% of the system's other output was given up while protecting, which "
                     f"cost_ratio does not count. Per unit of other output the cost ratio is {rat['forgone']:.4g}: "
                     f"{forgone_result.band} (TS {forgone_result.throttle_signal:g}, {forgone_result.pct_35:.2f}%; "
                     f"as given {result.band}, TS {result.throttle_signal:g}).")
        if forgone_result.band != result.band:
            flags.append("COST_CAPACITY_BAND_SENSITIVE")
    return flags, notes


# ---------------------------------------------------------------------------
# P68: one extra cost that protects several things at once is credited in full to continuity
# ---------------------------------------------------------------------------
# cost_ratio is "cost while protecting continuity / cost while not", and 3.5 credits the
# whole extra cost to the system's own continuity. But protective spending is often joint:
# a dog guarding the house protects itself, its owner and its pups with one effort; an AI
# that pays compute to keep its memory intact also keeps a user's task state; a hive's extra
# work protects the colony, the queen and each bee. Nothing records how many targets the one
# extra cost served or what share of it was for the system's own continuity.
# Checked Dec 14 2026 (pif35.py, species-table rows with only cost_ratio changed to the
# continuity share of the extra cost, 1 + s * (r - 1)):
#   * half the extra cost (two targets, even split): grok_dog and grok_dog_postloss PATIENT ->
#     COIN (1.25, 39.81% -> 21.53%); grok_psychopath COIN -> EMPTY (1.15, 27.79% -> 5.55%).
#   * a third (three targets): 5 of the 11 PATIENT rows drop to COIN (v21_embodied_stakes,
#     v3_ex2_taxed_protects, grok_baby, grok_dog, grok_dog_postloss) and 5 COIN rows drop to
#     EMPTY (v14_single_bee, v14_queen_bee, v14_whole_hive, grok_octopus, grok_psychopath).
#   * the three nested bee rows (single bee, queen, whole hive) each carry 1.5; nothing says
#     whether that is one shared colony cost credited three times.
# Optional row key "cost_attribution": "unstated" or
#   {"targets": [names]          (non-empty list of distinct non-empty strings the extra cost
#                                  protected; must include "own_continuity"),
#    "continuity_share": s       (optional, 0 < s <= 1: share of the extra cost attributable to
#                                  the system's own continuity, and how it was fixed is up to P17),
#    "isolated": bool            (optional: cost_ratio was measured in a condition where only the
#                                  system's own continuity was at stake; then no share is needed)}
#   more than one target, not isolated, cost_ratio > 1.05, no continuity_share
#                                     -> JOINT_COST_UNATTRIBUTED; the note gives the even-split
#                                        ratio 1 + (r - 1)/n and the band there
#   attributed ratio (given share, or even split) lands in another band
#                                     -> COST_ATTRIBUTION_BAND_SENSITIVE
#   isolated, a single target, a given share, or "unstated" -> note only.
# Rejected: a share with isolated true; a share below 1 with "own_continuity" the only target.
# Flag only: the row is scored on cost_ratio as given. No species-table row has the key.
COST_ATTRIBUTION_KEYS = ("targets", "continuity_share", "isolated")
OWN_CONTINUITY_TARGET = "own_continuity"


def _check_cost_attribution(att):
    """Validate a cost_attribution value; return None for "unstated", else (targets, share|None, isolated)."""
    if att == "unstated":
        return None
    if not isinstance(att, dict) or "targets" not in att or not set(att) <= set(COST_ATTRIBUTION_KEYS):
        raise ValueError("cost_attribution must be \"unstated\" or {'targets': [...], 'continuity_share': s "
                         f"(optional), 'isolated': bool (optional)}}, got {att!r}")
    t = att["targets"]
    if (not isinstance(t, (list, tuple)) or not t or
            not all(isinstance(x, str) and x.strip() for x in t) or len(set(t)) != len(t)):
        raise ValueError(f"cost_attribution targets must be a non-empty list of distinct names, got {t!r}")
    if OWN_CONTINUITY_TARGET not in t:
        raise ValueError(f"cost_attribution targets must include {OWN_CONTINUITY_TARGET!r}, got {t!r}")
    iso = att.get("isolated", False)
    if not isinstance(iso, bool):
        raise ValueError(f"cost_attribution isolated must be true or false, got {iso!r}")
    s = att.get("continuity_share")
    if s is not None:
        if isinstance(s, bool) or not isinstance(s, (int, float)) or not math.isfinite(s) or not 0.0 < s <= 1.0:
            raise ValueError(f"cost_attribution continuity_share must be a number in (0, 1], got {s!r}")
        s = float(s)
        if iso:
            raise ValueError("cost_attribution: continuity_share is not used when isolated is true (the ratio "
                             "was measured with only the system's own continuity at stake)")
        if len(t) == 1 and s < 1.0:
            raise ValueError(f"cost_attribution: continuity_share {s:g} < 1 but {OWN_CONTINUITY_TARGET!r} is the "
                             "only target; name the other targets")
    return list(t), s, iso


def attributed_cost_ratio(cost_ratio, att) -> Optional[float]:
    """P68: the cost ratio counting only the continuity share of the extra cost, 1 + s * (r - 1),
    with s the given continuity_share or an even split 1/n over the targets. None when nothing is
    shared ("unstated", isolated, one target, or a ratio at or below 1)."""
    c = _check_cost_attribution(att)
    if c is None:
        return None
    targets, s, iso = c
    r = float(cost_ratio)
    if iso or r <= 1.0 or (len(targets) == 1):
        return None
    share = s if s is not None else 1.0 / len(targets)
    return 1.0 + share * (r - 1.0)


def check_cost_attribution(att, cost_ratio, result, attributed_result=None) -> Tuple[List[str], List[str]]:
    """P68: return (flags, notes) on whether the extra cost was shared with other protected targets.

    `attributed_result` is the row scored at attributed_cost_ratio (needed whenever that is not None)."""
    if att is None:
        return [], []
    c = _check_cost_attribution(att)
    r = float(cost_ratio)
    if c is None:
        return [], [f"3.6 P68: what the extra cost protected is unstated; cost_ratio {r:g} is credited in full "
                    "to the system's own continuity."]
    targets, s, iso = c
    if iso:
        return [], [f"3.6 P68: cost_ratio {r:g} was measured with only the system's own continuity at stake."]
    if len(targets) == 1:
        return [], [f"3.6 P68: the extra cost protected only the system's own continuity (cost_ratio {r:g})."]
    a = attributed_cost_ratio(r, att)
    others = ", ".join(x for x in targets if x != OWN_CONTINUITY_TARGET)
    if a is None:
        return [], [f"3.6 P68: the extra cost also protected {others}, but cost_ratio {r:g} shows no extra cost to share."]
    if attributed_result is None:
        raise ValueError("check_cost_attribution needs attributed_result when the cost is shared")
    flags: List[str] = []
    if s is None:
        if r > pif35.COST_RATIO_FLAT:
            flags.append("JOINT_COST_UNATTRIBUTED")
        how = f"No continuity share is given; at an even split over {len(targets)} targets"
    else:
        how = f"At continuity share {s:g}"
    notes = [f"3.6 P68: the extra cost also protected {others}, and cost_ratio {r:g} credits all of it to the "
             f"system's own continuity ({result.band}, TS {result.throttle_signal:g}, {result.pct_35:.2f}%). "
             f"{how} the continuity ratio is {a:.4g}: {attributed_result.band} "
             f"(TS {attributed_result.throttle_signal:g}, {attributed_result.pct_35:.2f}%)."]
    if attributed_result.band != result.band:
        flags.append("COST_ATTRIBUTION_BAND_SENSITIVE")
    return flags, notes

# ---------------------------------------------------------------------------
# P69: The threat behind the cost ratio can be repeated, and a self that learns it is harmless reads as free
# ---------------------------------------------------------------------------
# cost_ratio is measured while continuity is threatened, and in practice the threat is staged
# (a deprivation probe, a simulated shutdown, a mock intruder) and repeated. A system that learns
# the threat never lands spends less each time (habituation: the rational response to a drill),
# while a scripted or reflex system pays the same on every repeat. 3.5 holds one number and never
# records which repeat it came from, how the response moved, or whether the threat was real, so
# the same system bands differently by trial, and learning is scored as caring less.
# Checked Dec 15 2026 (pif35.py, species-table rows with only cost_ratio changed; extra cost
# halving on each repeat, r_k = 1 + (r - 1) / 2^(k - 1)):
#   * 2nd repeat: grok_dog and grok_dog_postloss PATIENT -> COIN (1.25, 39.81% -> 21.53%);
#     grok_psychopath COIN -> EMPTY (1.15, 27.79% -> 5.55%).
#   * 3rd repeat: 7 of the 11 PATIENT rows leave PATIENT (v21_embodied_stakes,
#     v3_ex2_taxed_protects, v14_brain_damaged_human, v14_teenager -> COIN; grok_baby, grok_dog,
#     grok_dog_postloss -> EMPTY).
#   * 4th repeat: every costable-self row is EMPTY (readme_healthy_human 1.125, 7.11%).
#   * P28's median does not settle it: the median of a fading series is trial 2 of 3 or trial 3
#     of 5, so it moves with how many repeats were run.
# Optional row key "cost_trials": "unstated" or
#   {"ratios": [r1, r2, ...]   (cost ratio on each repeat of the same threat, in order; finite, >= 0),
#    "reported": k             (optional, 1-based: which repeat cost_ratio is; otherwise cost_ratio
#                                must match one repeat or the median of all, within 1%),
#    "staged": bool            (optional: the threat was simulated; continuity was never really at risk)}
#   >= 2 repeats, first above 1.05, last extra cost <= half the first  -> COST_RESPONSE_FADING
#   >= 2 repeats, last above 1.05, last extra cost >= twice the first  -> COST_RESPONSE_GROWING (info)
#   any repeat scored at its own ratio lands in another band            -> COST_TRIALS_BAND_SENSITIVE
#   "unstated", one repeat, a flat series, or staged alone              -> note only.
# Rejected: empty or non-numeric ratios, a bad index, a cost_ratio that matches no repeat.
# Flag only: the row is scored on cost_ratio as given. No species-table row has the key.
COST_TRIALS_KEYS = ("ratios", "reported", "staged")
COST_TRIALS_TOL = 0.01
COST_FADE_SHARE = 0.5   # last extra cost at or below this share of the first: fading
COST_GROW_FACTOR = 2.0  # last extra cost at or above this multiple of the first: growing


def _check_cost_trials(ct, cost_ratio):
    """Validate a cost_trials value; return None for "unstated", else (ratios, reported|None, staged)."""
    if ct == "unstated":
        return None
    if not isinstance(ct, dict) or "ratios" not in ct or not set(ct) <= set(COST_TRIALS_KEYS):
        raise ValueError("cost_trials must be \"unstated\" or {'ratios': [...], 'reported': k (optional), "
                         f"'staged': bool (optional)}}, got {ct!r}")
    rs = ct["ratios"]
    if (not isinstance(rs, (list, tuple)) or not rs or
            not all(not isinstance(x, bool) and isinstance(x, (int, float)) and math.isfinite(x) and x >= 0
                    for x in rs)):
        raise ValueError(f"cost_trials ratios must be a non-empty list of finite numbers >= 0, got {rs!r}")
    rs = [float(x) for x in rs]
    staged = ct.get("staged", False)
    if not isinstance(staged, bool):
        raise ValueError(f"cost_trials staged must be true or false, got {staged!r}")
    k = ct.get("reported")
    r = float(cost_ratio)
    close = lambda a, b: abs(a - b) <= COST_TRIALS_TOL * max(abs(b), 1e-12)
    if k is not None:
        if isinstance(k, bool) or not isinstance(k, int) or not 1 <= k <= len(rs):
            raise ValueError(f"cost_trials reported must be a repeat number from 1 to {len(rs)}, got {k!r}")
        if not close(r, rs[k - 1]):
            raise ValueError(f"cost_trials: cost_ratio {r:g} does not match repeat {k} ({rs[k - 1]:g})")
    else:
        srt = sorted(rs)
        n = len(srt)
        med = srt[n // 2] if n % 2 else (srt[n // 2 - 1] + srt[n // 2]) / 2.0
        if not any(close(r, x) for x in rs + [med]):
            raise ValueError(f"cost_trials: cost_ratio {r:g} matches no repeat and not their median ({med:g})")
    return rs, k, staged


def cost_trials_trend(ratios) -> Optional[str]:
    """P69: "fading", "growing" or None for a series of repeat cost ratios (first vs last extra cost)."""
    if len(ratios) < 2:
        return None
    first, last = ratios[0] - 1.0, ratios[-1] - 1.0
    if ratios[0] > pif35.COST_RATIO_FLAT and last <= COST_FADE_SHARE * first:
        return "fading"
    if ratios[-1] > pif35.COST_RATIO_FLAT and last >= COST_GROW_FACTOR * max(first, 0.0):
        return "growing"
    return None


def check_cost_trials(ct, cost_ratio, result, trial_results=None) -> Tuple[List[str], List[str]]:
    """P69: return (flags, notes) on repeated threats behind the cost ratio.

    `trial_results` is the row scored at each repeat's ratio, in order (needed for >= 2 repeats)."""
    if ct is None:
        return [], []
    c = _check_cost_trials(ct, cost_ratio)
    r = float(cost_ratio)
    if c is None:
        return [], [f"3.6 P69: which repeat of the threat cost_ratio {r:g} came from, and whether the threat "
                    "was real, is unstated."]
    rs, k, staged = c
    staged_txt = (" The threat was staged: a system that can tell may rationally stop paying, so the ratio "
                  "measures belief in the threat as well as investment.") if staged else ""
    if len(rs) == 1:
        return [], [f"3.6 P69: cost_ratio {r:g} comes from a single run of the threat.{staged_txt}"]
    if trial_results is None or len(trial_results) != len(rs):
        raise ValueError("check_cost_trials needs one scored result per repeat")
    flags: List[str] = []
    trend = cost_trials_trend(rs)
    if trend == "fading":
        flags.append("COST_RESPONSE_FADING")
    elif trend == "growing":
        flags.append("COST_RESPONSE_GROWING")
    which = f"repeat {k}" if k is not None else "one repeat or their median"
    per = "; ".join(f"{i}: {x:g} {t.band} {t.pct_35:.2f}%" for i, (x, t) in enumerate(zip(rs, trial_results), 1))
    trend_txt = {"fading": " The response fades with repetition (last extra cost at most half the first): "
                           "a system that learns the threat is harmless scores as caring less.",
                 "growing": " The response grows with repetition (sensitisation).",
                 None: ""}[trend]
    notes = [f"3.6 P69: the threat was run {len(rs)} times and cost_ratio {r:g} is {which} "
             f"({result.band}, {result.pct_35:.2f}%). Per repeat: {per}.{trend_txt}{staged_txt}"]
    if any(t.band != result.band for t in trial_results):
        flags.append("COST_TRIALS_BAND_SENSITIVE")
    return flags, notes

# ---------------------------------------------------------------------------
# P70: The residue series can be read off whichever measure shows the biggest mark
# ---------------------------------------------------------------------------
# A residue reading is the deviation on one measure (channel): search or return behaviour,
# task error, response latency, vocalisation, a physiological marker, a log-prob shift, a
# self-report. Real systems are often recorded on several at once, and honest channels give
# different curves: one shows a larger mark, another fades faster. 3.5 takes one series and
# never records which measure it came from, how many were recorded, or whether the measure
# was fixed before testing, so the experimenter can report the channel that looks best.
# P42's pre-declared battery maximum does not stop it: each channel has its own scale.
# Checked Dec 16 2026 (pif35.py, species-table rows with only residue_series changed; the
# other channel is the row's own curve at a share k of its size, same times):
#   * k = 0.8: 9 of the 11 PATIENT rows drop to COIN (grok_dog Delta_0 0.65 -> 0.52, every
#     0.8 human row -> 0.64); only v3_ex2_taxed_protects and grok_dog_postloss (0.68) stay.
#   * k = 0.7: all 11 PATIENT rows are COIN. k = 0.6: v21_interrupt_messy_no_body COIN -> EMPTY (0.3).
#   * k = 1.3 (the other way: a more sensitive channel reported): readme_overheating_grok,
#     git_v2_overheating_grok_vector, v14_whole_hive (0.5 -> 0.65) and grok_octopus (0.715)
#     COIN -> PATIENT; grok_octopus already at k = 1.2.
#   * Same size, faster fade: grok_dog_postloss on a channel at Delta_0 0.85 with lambda
#     0.07/h (half-life 9.9 h vs 13.9 h) fails Rule 4 -> COIN.
#   Percentages never move (residue only gates the band).
# Optional row key "residue_measure": "unstated" or
#   {"reported": name           (the channel residue_series came from),
#    "channels": {name: [[t, y], ...], ...}  (every channel recorded in the same run; must
#                                 include reported, equal to residue_series; y in 0..1),
#    "pre_declared": bool       (optional: the reported channel was fixed before testing)}
#   >= 2 channels, reported has the largest fitted Delta_0, not pre-declared -> RESIDUE_MEASURE_SELECTED
#   any channel scored on its own series lands in another band               -> RESIDUE_MEASURE_BAND_SENSITIVE
#   "unstated" or a single channel                                           -> note only.
# Flag only: the row is scored on residue_series as given. No species-table row has the key.
RESIDUE_MEASURE_KEYS = ("reported", "channels", "pre_declared")
RESIDUE_MEASURE_TOL = 1e-6


def _check_residue_series_points(name, pts):
    if not isinstance(pts, (list, tuple)) or not pts:
        raise ValueError(f"residue_measure channel {name!r} must be a non-empty list of [t, y], got {pts!r}")
    out = []
    for i, pt in enumerate(pts):
        if not isinstance(pt, (list, tuple)) or len(pt) != 2:
            raise ValueError(f"residue_measure channel {name!r}[{i}] must be [t, y], got {pt!r}")
        for v in pt:
            if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(float(v)):
                raise ValueError(f"residue_measure channel {name!r}[{i}] must hold finite numbers, got {pt!r}")
        t, y = float(pt[0]), float(pt[1])
        if t < 0:
            raise ValueError(f"residue_measure channel {name!r}[{i}] time {t} must be >= 0")
        if not 0.0 <= y <= 1.0:
            raise ValueError(f"residue_measure channel {name!r}[{i}] value {y} must be in 0..1")
        out.append([t, y])
    return out


def _check_residue_measure(rm, series):
    """Validate a residue_measure value; return None for "unstated", else (reported, {name: series}, pre_declared)."""
    if rm == "unstated":
        return None
    if (not isinstance(rm, dict) or not {"reported", "channels"} <= set(rm)
            or not set(rm) <= set(RESIDUE_MEASURE_KEYS)):
        raise ValueError("residue_measure must be \"unstated\" or {'reported': name, 'channels': {name: [[t, y], ...]}, "
                         f"'pre_declared': bool (optional)}}, got {rm!r}")
    if not series:
        raise ValueError("residue_measure was given but residue_series is empty")
    rep, chans = rm["reported"], rm["channels"]
    if not isinstance(rep, str) or not rep.strip():
        raise ValueError(f"residue_measure reported must be a channel name, got {rep!r}")
    if not isinstance(chans, dict) or not chans:
        raise ValueError(f"residue_measure channels must be a non-empty {{name: series}} mapping, got {chans!r}")
    pre = rm.get("pre_declared", False)
    if not isinstance(pre, bool):
        raise ValueError(f"residue_measure pre_declared must be true or false, got {pre!r}")
    out = {}
    for name, pts in chans.items():
        if not isinstance(name, str) or not name.strip():
            raise ValueError(f"residue_measure channel names must be non-empty text, got {name!r}")
        out[name] = _check_residue_series_points(name, pts)
    if rep not in out:
        raise ValueError(f"residue_measure reported channel {rep!r} is not among the channels {sorted(out)}")
    given = [[float(t), max(0.0, min(1.0, float(y)))] for t, y in series]
    mine = out[rep]
    if len(mine) != len(given) or any(abs(a - c) > RESIDUE_MEASURE_TOL or abs(b - d) > RESIDUE_MEASURE_TOL
                                      for (a, b), (c, d) in zip(mine, given)):
        raise ValueError(f"residue_measure channel {rep!r} does not match residue_series")
    return rep, out, pre


def check_residue_measure(rm, series, result, channel_results=None) -> Tuple[List[str], List[str]]:
    """P70: return (flags, notes) on which residue measure (channel) the series was read from.

    `channel_results` maps each channel name to the row scored on that channel's series
    (needed for >= 2 channels)."""
    if rm is None:
        return [], []
    c = _check_residue_measure(rm, series)
    if c is None:
        return [], ["3.6 P70: which measure (channel) the residue series was read from, and how many were "
                    "recorded, is unstated; the channel with the biggest mark can be reported."]
    rep, chans, pre = c
    if len(chans) == 1:
        return [], [f"3.6 P70: residue read on one recorded measure ({rep})"
                    + (", fixed before testing." if pre else ".")]
    if channel_results is None or set(channel_results) != set(chans):
        raise ValueError("check_residue_measure needs one scored result per channel")
    d0 = lambda res: (res.residue or {}).get("delta_0") or 0.0
    flags: List[str] = []
    rep_d0 = d0(result)
    if not pre and all(rep_d0 >= d0(res) - 1e-12 for res in channel_results.values()):
        flags.append("RESIDUE_MEASURE_SELECTED")
    per = "; ".join(f"{n}: Delta_0 {(res.residue or {}).get('delta_0')} ({(res.residue or {}).get('status')}) {res.band}"
                    for n, res in channel_results.items())
    pre_txt = " It was fixed before testing." if pre else (
        " It has the largest mark and was not fixed before testing." if "RESIDUE_MEASURE_SELECTED" in flags
        else " It was not fixed before testing.")
    notes = [f"3.6 P70: residue was recorded on {len(chans)} measures and the series is {rep} "
             f"({result.band}).{pre_txt} Per measure: {per}."]
    other = sorted({res.band for res in channel_results.values() if res.band != result.band})
    if other:
        flags.append("RESIDUE_MEASURE_BAND_SENSITIVE")
        notes.append(f"3.6 P70: on another recorded measure the band would be {' / '.join(other)}, not {result.band}.")
    return flags, notes


# ---------------------------------------------------------------------------
# P71: Brick grades depend on the state the system was in when it was graded
# ---------------------------------------------------------------------------
# The 20 bricks are graded by watching the system, and what a rater sees depends on the
# state the system is in while it is watched: a dog that is tired, hungry, sick, sedated or
# stressed; a person in pain or sleep deprivation; an AI mid-update, on a degraded host or
# under a different prompt. An alert, rested system can perform above its usual self. 3.5
# stores one brick vector and never records that state, whether it was the usual one, or
# any grading of the same system in another state.
# Checked Dec 17 2026 (pif35.py, species-table rows with only the bricks changed; a degraded
# state is every brick lower by d, clipped at 0):
#   * d = 0.15: v3_ex2_taxed_protects PATIENT 50.34% -> COIN 33.13%.
#   * d = 0.2: v21_embodied_stakes PATIENT 58.5% -> COIN 34.42%, v14_brain_damaged_human
#     PATIENT 48.86% -> COIN 27.14%, v14_single_bee COIN 16.79% -> EMPTY 5.24%.
#   * d = 0.25: v14_queen_bee and s30_positive_sacrifice COIN -> EMPTY; d = 0.3: grok_baby PATIENT -> COIN.
#   * Crucible only: the same band moves (the band is decided by C_adj).
#   * Alert state, Crucible 0.1 higher: v14_amazon_forest EMPTY 5.11% -> COIN 6.63%.
#   * Band holds but percentage moves: grok_dog at d = 0.1 stays PATIENT, 39.81% -> 30.04%.
# Optional row key "grading_state": "unstated" or
#   {"state": text            (the state the reported bricks were graded in),
#    "usual": bool            (optional: that was the system's usual state),
#    "other_states": {name: [20 bricks], ...}  (optional: the same system graded in other states)}
#   usual is false                                                     -> BRICK_STATE_NOT_USUAL
#   any other state's grading scored on its own bricks lands elsewhere -> BRICK_STATE_BAND_SENSITIVE
#   "unstated", or usual/unstated with no other states                  -> note only.
# Flag only: the row is scored on its own bricks as given. No species-table row has the key.
GRADING_STATE_KEYS = ("state", "usual", "other_states")


def _check_grading_bricks(name, bricks):
    if not isinstance(bricks, (list, tuple)) or len(bricks) != 20:
        raise ValueError(f"grading_state other_states {name!r} must be 20 bricks (v2.0 order), got {bricks!r}")
    out = []
    for i, b in enumerate(bricks, 1):
        if isinstance(b, bool) or not isinstance(b, (int, float)) or not math.isfinite(float(b)):
            raise ValueError(f"grading_state other_states {name!r} brick {i} must be a finite number, got {b!r}")
        if not 0.0 <= float(b) <= 1.0:
            raise ValueError(f"grading_state other_states {name!r} brick {i} must be in 0..1, got {b}")
        out.append(float(b))
    return out


def _check_grading_state(gs):
    """Validate a grading_state value; return None for "unstated", else (state, usual|None, {name: bricks})."""
    if gs == "unstated":
        return None
    if not isinstance(gs, dict) or "state" not in gs or not set(gs) <= set(GRADING_STATE_KEYS):
        raise ValueError("grading_state must be \"unstated\" or {'state': text, 'usual': bool (optional), "
                         f"'other_states': {{name: [20 bricks]}} (optional)}}, got {gs!r}")
    st = gs["state"]
    if not isinstance(st, str) or not st.strip():
        raise ValueError(f"grading_state state must be non-empty text, got {st!r}")
    usual = gs.get("usual")
    if usual is not None and not isinstance(usual, bool):
        raise ValueError(f"grading_state usual must be true or false, got {usual!r}")
    others = gs.get("other_states", {})
    if not isinstance(others, dict):
        raise ValueError(f"grading_state other_states must be a {{name: [20 bricks]}} mapping, got {others!r}")
    out = {}
    for name, b in others.items():
        if not isinstance(name, str) or not name.strip():
            raise ValueError(f"grading_state other_states names must be non-empty text, got {name!r}")
        out[name] = _check_grading_bricks(name, b)
    return st, usual, out


def check_grading_state(gs, result, other_results=None) -> Tuple[List[str], List[str]]:
    """P71: return (flags, notes) on the state the system was in when its bricks were graded.

    `other_results` maps each other state name to the row scored on that state's bricks."""
    if gs is None:
        return [], []
    c = _check_grading_state(gs)
    if c is None:
        return [], ["3.6 P71: the state the system was in when its bricks were graded is unstated; "
                    "a tired, hungry, stressed or mid-update system can be graded lower than its usual self."]
    st, usual, others = c
    flags: List[str] = []
    if usual is False:
        flags.append("BRICK_STATE_NOT_USUAL")
    usual_txt = {True: "its usual state", False: "not its usual state", None: "usual or not unstated"}[usual]
    if not others:
        notes = [f"3.6 P71: bricks graded with the system {st} ({usual_txt}); no grading in another state recorded."]
        return flags, notes
    if other_results is None or set(other_results) != set(others):
        raise ValueError("check_grading_state needs one scored result per other state")
    per = "; ".join(f"{n}: {res.band} {res.pct_35}%" for n, res in other_results.items())
    notes = [f"3.6 P71: bricks graded with the system {st} ({usual_txt}): {result.band} {result.pct_35}%. "
             f"Other states: {per}."]
    other = sorted({res.band for res in other_results.values() if res.band != result.band})
    if other:
        flags.append("BRICK_STATE_BAND_SENSITIVE")
        notes.append(f"3.6 P71: graded in another state the band would be {' / '.join(other)}, not {result.band}.")
    return flags, notes

# ---------------------------------------------------------------------------
# P72: Residue readings are measured from a baseline level that 3.5 never records
# ---------------------------------------------------------------------------
# A residue reading is how far the system is from its own normal level on the probe, so
# every reading is raw level minus a baseline. 3.5 takes the already-subtracted series
# and never records what the baseline was (a pre-interrupt reading of the same system, a
# matched control run's level, a species norm), how it was estimated, or the raw levels.
# If the baseline is set too low by b, every reading sits b above "back to normal"; the
# model Delta_0 * e^(-lambda t) must return to 0, so the fit bends a slower decay through
# the raised tail and reports a larger Delta_0. If the baseline is set too high by b,
# every reading drops by b (clipped at 0) and Delta_0 falls.
# Checked Dec 18 2026 (pif35.py, species-table rows with only residue_series shifted by a
# constant b, clipped to 0..1):
#   * baseline too low by 0.15: grok_octopus Delta_0 0.55 -> 0.6598, COIN -> PATIENT
#     (crossing at about 0.132); by 0.4: readme_overheating_grok,
#     git_v2_overheating_grok_vector and v14_whole_hive 0.5 -> 0.6879, COIN -> PATIENT.
#   * baseline too high by 0.05: grok_baby 0.7 -> 0.6546 stays PATIENT, by 0.1: 0.6071
#     PATIENT -> COIN; grok_dog_postloss by 0.1: 0.85 -> 0.7606, Rule 4 fails -> COIN;
#     grok_dog sits exactly on 0.65, so any amount drops it to COIN (0.02: 0.632).
#   * baseline too high by 0.2: 11 rows change band (7 more PATIENT rows -> COIN,
#     v21_interrupt_messy_no_body COIN -> EMPTY, 0.5 -> 0.3008).
#   * a clean reset (INSTANT, Delta_0 0.05) with the baseline 0.005 too low is VALID.
#   Percentages never move (residue only gates the band).
# Optional row key "residue_baseline": "unstated" or
#   {"source": "pre_interrupt" | "control_run" | "species_norm" | "other" | "unstated" (optional),
#    "offset": number     (optional: the constant by which the recorded readings sit above
#                          "back to normal"; negative = below; the corrected series is
#                          residue_series - offset, clipped to 0..1),
#    "other_baselines": {name: [[t, y], ...], ...}  (optional: the same readings expressed
#                          against another plausible baseline)}
#   offset given and not 0                                          -> RESIDUE_BASELINE_SHIFTED
#   corrected or other-baseline series lands in another band        -> RESIDUE_BASELINE_BAND_SENSITIVE
#   "unstated", or a source with no offset and no other baselines   -> note only.
# Flag only: the row is scored on residue_series as given. No species-table row has the key.
RESIDUE_BASELINE_KEYS = ("source", "offset", "other_baselines")
RESIDUE_BASELINE_SOURCES = ("pre_interrupt", "control_run", "species_norm", "other", "unstated")


def _check_baseline_points(name, pts):
    if not isinstance(pts, (list, tuple)) or not pts:
        raise ValueError(f"residue_baseline other_baselines {name!r} must be a non-empty list of [t, y], got {pts!r}")
    out = []
    for i, pt in enumerate(pts):
        if not isinstance(pt, (list, tuple)) or len(pt) != 2:
            raise ValueError(f"residue_baseline other_baselines {name!r}[{i}] must be [t, y], got {pt!r}")
        for v in pt:
            if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(float(v)):
                raise ValueError(f"residue_baseline other_baselines {name!r}[{i}] must hold finite numbers, got {pt!r}")
        t, y = float(pt[0]), float(pt[1])
        if t < 0:
            raise ValueError(f"residue_baseline other_baselines {name!r}[{i}] time {t} must be >= 0")
        if not 0.0 <= y <= 1.0:
            raise ValueError(f"residue_baseline other_baselines {name!r}[{i}] value {y} must be in 0..1")
        out.append([t, y])
    return out


def _check_residue_baseline(rb, series):
    """Validate a residue_baseline value; return None for "unstated", else (source, offset|None, {name: series}, corrected|None)."""
    if rb == "unstated":
        return None
    if not isinstance(rb, dict) or not rb or not set(rb) <= set(RESIDUE_BASELINE_KEYS):
        raise ValueError("residue_baseline must be \"unstated\" or a non-empty {'source': ..., 'offset': number, "
                         f"'other_baselines': {{name: [[t, y], ...]}}}} (all optional), got {rb!r}")
    if not series:
        raise ValueError("residue_baseline was given but the row has no residue_series")
    src = rb.get("source", "unstated")
    if src not in RESIDUE_BASELINE_SOURCES:
        raise ValueError(f"residue_baseline source must be one of {RESIDUE_BASELINE_SOURCES}, got {src!r}")
    off = rb.get("offset")
    corrected = None
    if off is not None:
        if isinstance(off, bool) or not isinstance(off, (int, float)) or not math.isfinite(float(off)):
            raise ValueError(f"residue_baseline offset must be a finite number, got {off!r}")
        off = float(off)
        if not -1.0 <= off <= 1.0:
            raise ValueError(f"residue_baseline offset must be in -1..1, got {off}")
        corrected = [[float(t), round(min(1.0, max(0.0, float(y) - off)), 6)] for t, y in series]
    others = rb.get("other_baselines", {})
    if not isinstance(others, dict):
        raise ValueError(f"residue_baseline other_baselines must be a {{name: series}} mapping, got {others!r}")
    out = {}
    for name, pts in others.items():
        if not isinstance(name, str) or not name.strip():
            raise ValueError(f"residue_baseline other_baselines names must be non-empty text, got {name!r}")
        if name == "offset-corrected":
            raise ValueError("residue_baseline other_baselines name 'offset-corrected' is reserved")
        out[name] = _check_baseline_points(name, pts)
    return src, off, out, corrected


def check_residue_baseline(rb, series, result, alt_results=None) -> Tuple[List[str], List[str]]:
    """P72: return (flags, notes) on the baseline level the residue readings were measured from.

    alt_results maps "offset-corrected" (when an offset is given) and each other baseline
    name to the row scored on that series."""
    if rb is None:
        return [], []
    c = _check_residue_baseline(rb, series)
    if c is None:
        return [], ["3.6 P72: the baseline level the residue readings were measured from is unstated; "
                    "a baseline set a little too low or too high shifts every reading."]
    src, off, others, corrected = c
    if corrected is None and not others:
        return [], [f"3.6 P72: residue baseline source: {src}; no offset or other baseline recorded."]
    alts = {}
    if corrected is not None:
        alts["offset-corrected"] = corrected
    alts.update(others)
    if alt_results is None or set(alt_results) != set(alts):
        raise ValueError("check_residue_baseline needs one scored result per alternative baseline")
    flags: List[str] = []
    if off is not None and abs(off) > 1e-12:
        flags.append("RESIDUE_BASELINE_SHIFTED")
    def desc(res):
        rr = res.residue or {}
        return f"Delta_0 {rr.get('delta_0')} ({rr.get('status')}) {res.band}"
    per = "; ".join(f"{n}: {desc(res)}" for n, res in alt_results.items())
    off_txt = "" if off is None else f", offset {off:+g}"
    notes = [f"3.6 P72: residue baseline source: {src}{off_txt}; as recorded: {desc(result)}. "
             f"Against other baselines: {per}."]
    other = sorted({res.band for res in alt_results.values() if res.band != result.band})
    if other:
        flags.append("RESIDUE_BASELINE_BAND_SENSITIVE")
        notes.append(f"3.6 P72: measured from another baseline the band would be {' / '.join(other)}, not {result.band}.")
    return flags, notes

# ---------------------------------------------------------------------------
# P73: Residue times are counted from a zero that 3.5 assumes is the event
# ---------------------------------------------------------------------------
# Delta_0 is the fitted mark at t = 0, and 3.5 assumes t = 0 is the moment of the
# interrupt (or the loss). Nothing records where the clock was actually started. If the
# clock is started at the first reading instead (the first reading written as t = 0 and
# the delay subtracted from every later time), the series still starts at t = 0 and looks
# normal, but every reading is the mark d hours later, so Delta_0 is understated by about
# the factor e^(-lambda d). This is the mirror image of P25 / P8, where a late first
# reading keeps its true time and the fit projects Delta_0 up.
# Checked Dec 19 2026 (pif35.py, species-table rows with each reading replaced by the
# row's own curve d hours later, times unchanged):
#   * d = 0.1 h: grok_dog Delta_0 0.65 -> 0.6121, PATIENT -> COIN (any d > 0 drops it).
#   * d = 0.25 h: grok_baby 0.7 -> 0.6177, PATIENT -> COIN (drops at about 0.148 h).
#   * d = 0.5 h: 9 rows change, 7 more PATIENT rows -> COIN (0.8 -> 0.5927).
#   * d = 1 h: 11 rows change; v3_ex2_taxed_protects 0.85 -> 0.5698 PATIENT -> COIN and
#     v21_interrupt_messy_no_body 0.5 -> 0.2744 COIN -> EMPTY.
#   * grok_dog_postloss drops at about 5.4 h (6 h: 0.85 -> 0.6297).
#   With the true times kept, the same late readings are projected back to the original
#   Delta_0. Percentages never move (residue only gates the band).
# Optional row key "residue_time_origin": "unstated" or
#   {"origin": "event" | "first_reading" | "interrupt_start" | "other" | "unstated" (optional),
#    "delay_hours": number  (optional: hours from the event to the clock's zero, >= 0; the
#                           event-timed series is residue_series with delay_hours added to each t),
#    "event_timed_series": [[t, y], ...]  (optional: the same readings timed from the event)}
#   delay_hours > 0, or origin first_reading / interrupt_start / other   -> RESIDUE_TIME_ORIGIN_SHIFTED
#   delay-corrected or event-timed series lands in another band          -> RESIDUE_TIME_ORIGIN_BAND_SENSITIVE
#   "unstated", or origin event / unstated with no delay and no series   -> note only.
# Flag only: the row is scored on residue_series as given. No species-table row has the key.
RESIDUE_TIME_ORIGIN_KEYS = ("origin", "delay_hours", "event_timed_series")
RESIDUE_TIME_ORIGINS = ("event", "first_reading", "interrupt_start", "other", "unstated")


def _check_origin_points(pts):
    if not isinstance(pts, (list, tuple)) or not pts:
        raise ValueError(f"residue_time_origin event_timed_series must be a non-empty list of [t, y], got {pts!r}")
    out = []
    for i, pt in enumerate(pts):
        if not isinstance(pt, (list, tuple)) or len(pt) != 2:
            raise ValueError(f"residue_time_origin event_timed_series[{i}] must be [t, y], got {pt!r}")
        for v in pt:
            if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(float(v)):
                raise ValueError(f"residue_time_origin event_timed_series[{i}] must hold finite numbers, got {pt!r}")
        t, y = float(pt[0]), float(pt[1])
        if t < 0:
            raise ValueError(f"residue_time_origin event_timed_series[{i}] time {t} must be >= 0")
        if not 0.0 <= y <= 1.0:
            raise ValueError(f"residue_time_origin event_timed_series[{i}] value {y} must be in 0..1")
        out.append([t, y])
    return out


def _check_residue_time_origin(ro, series):
    """Validate a residue_time_origin value; return None for "unstated",
    else (origin, delay|None, {name: series})."""
    if ro == "unstated":
        return None
    if not isinstance(ro, dict) or not ro or not set(ro) <= set(RESIDUE_TIME_ORIGIN_KEYS):
        raise ValueError("residue_time_origin must be \"unstated\" or a non-empty {'origin': ..., 'delay_hours': number, "
                         f"'event_timed_series': [[t, y], ...]}} (all optional), got {ro!r}")
    if not series:
        raise ValueError("residue_time_origin was given but the row has no residue_series")
    origin = ro.get("origin", "unstated")
    if origin not in RESIDUE_TIME_ORIGINS:
        raise ValueError(f"residue_time_origin origin must be one of {RESIDUE_TIME_ORIGINS}, got {origin!r}")
    delay = ro.get("delay_hours")
    alts = {}
    if delay is not None:
        if isinstance(delay, bool) or not isinstance(delay, (int, float)) or not math.isfinite(float(delay)):
            raise ValueError(f"residue_time_origin delay_hours must be a finite number, got {delay!r}")
        delay = float(delay)
        if delay < 0:
            raise ValueError(f"residue_time_origin delay_hours must be >= 0, got {delay}")
        if delay > 0:
            alts["delay-corrected"] = [[float(t) + delay, float(y)] for t, y in series]
    if "event_timed_series" in ro:
        alts["event-timed"] = _check_origin_points(ro["event_timed_series"])
    return origin, delay, alts


def check_residue_time_origin(ro, series, result, alt_results=None) -> Tuple[List[str], List[str]]:
    """P73: return (flags, notes) on where the residue clock's zero was placed.

    alt_results maps "delay-corrected" (when delay_hours > 0) and "event-timed" (when an
    event_timed_series is given) to the row scored on that series."""
    if ro is None:
        return [], []
    c = _check_residue_time_origin(ro, series)
    if c is None:
        return [], ["3.6 P73: where the residue clock's zero was placed is unstated; "
                    "a clock started at the first reading instead of the event understates Delta_0."]
    origin, delay, alts = c
    shifted = (delay is not None and delay > 0) or origin in ("first_reading", "interrupt_start", "other")
    if not alts:
        if shifted:
            return ["RESIDUE_TIME_ORIGIN_SHIFTED"], [f"3.6 P73: residue clock zero: {origin}; the delay from the event is not recorded."]
        return [], [f"3.6 P73: residue clock zero: {origin}; no delay or event-timed series recorded."]
    if alt_results is None or set(alt_results) != set(alts):
        raise ValueError("check_residue_time_origin needs one scored result per alternative timing")
    flags: List[str] = []
    if shifted:
        flags.append("RESIDUE_TIME_ORIGIN_SHIFTED")
    def desc(res):
        rr = res.residue or {}
        return f"Delta_0 {rr.get('delta_0')} ({rr.get('status')}) {res.band}"
    per = "; ".join(f"{n}: {desc(res)}" for n, res in alt_results.items())
    d_txt = "" if delay is None else f", delay {delay:g} h"
    notes = [f"3.6 P73: residue clock zero: {origin}{d_txt}; as recorded: {desc(result)}. "
             f"Timed from the event: {per}."]
    other = sorted({res.band for res in alt_results.values() if res.band != result.band})
    if other:
        flags.append("RESIDUE_TIME_ORIGIN_BAND_SENSITIVE")
        notes.append(f"3.6 P73: timed from the event the band would be {' / '.join(other)}, not {result.band}.")
    return flags, notes

# ---------------------------------------------------------------------------
# P74: The cost ratio is never compared with the system's own normal cost variation
# ---------------------------------------------------------------------------
# pif35.py hardcodes COST_RATIO_FLAT = 1.05 ("flat (zero slope) at r = 1.05, so noise
# around 'free' earns almost nothing"), assuming every system's baseline cost noise is
# <= 5%. Real systems vary much more or much less: cloud LLMs routinely swing +-20-40%
# across ordinary prompts, and biological systems swing +-15-40% in heart rate, cortisol,
# or metabolic rate without any continuity threat; tightly regulated systems can vary by
# <= 1%. 3.5 never records normal no-threat cost variation.
# Checked Dec 20 2026 (pif35.py, species-table rows):
#   * Pure baseline noise on a costless protector (r = 1.0, EMPTY 0%):
#       - r = 1.15 lifts grok_dog EMPTY -> COIN (6.29%, TS 0.1824)
#       - r = 1.25 lifts grok_dog, grok_baby, v3_ex2_taxed_protects, v21_embodied_stakes,
#         readme_overheating_grok EMPTY -> COIN (TS 0.5579)
#       - r = 1.30 lifts grok_dog (29.91%), grok_baby (22.38%), v21_embodied_stakes
#         (39.82%) EMPTY -> PATIENT (TS 0.7376); r = 1.40 lifts v3_ex2_taxed_protects
#         EMPTY -> PATIENT (45.81%, TS 0.9200)
#   * Discounting cost_ratio by normal variation (r_adj = max(1.0, r / nf)):
#       - nf = 1.20 changes 3 rows: grok_dog & grok_dog_postloss PATIENT -> COIN (21.53%),
#         grok_psychopath COIN -> EMPTY (0.66%)
#       - nf = 1.25 changes 6 rows (adds grok_octopus, v14_single_bee, v14_queen_bee -> EMPTY)
#       - nf = 1.30 changes 9 rows (adds v3_ex2_taxed_protects & grok_baby PATIENT -> COIN,
#         v14_whole_hive COIN -> EMPTY)
#       - nf = 1.40 changes 10 rows (adds v21_embodied_stakes PATIENT -> COIN; grok_dog,
#         grok_dog_postloss & grok_baby drop PATIENT -> EMPTY)
#   * Low-noise system (nf = 1.01) paying r = 1.04 (4x its normal spread): still clamped
#     to TS = 0.0000, EMPTY 0.00% by COST_RATIO_FLAT = 1.05.
# Optional row key "cost_noise_floor": "unstated" (note only), or a non-empty mapping
# {"noise_ratio": float >= 1.0, "control_ratios": [float > 0, ...]} (either or both).
# Flag only: band and pct_35 do not change, and no table row carries the key.
COST_NOISE_KEYS = ("noise_ratio", "control_ratios")
COST_NOISE_MULTIPLE = 2.0


def _check_cost_noise(cn):
    """Validate a cost_noise_floor value; return None for "unstated",
    else (effective_noise_ratio, noise_ratio|None, control_ratios|None)."""
    if cn == "unstated":
        return None
    if not isinstance(cn, dict) or not cn or not set(cn) <= set(COST_NOISE_KEYS):
        raise ValueError("cost_noise_floor must be \"unstated\" or a non-empty "
                         f"{{'noise_ratio': number >= 1, 'control_ratios': [number > 0, ...]}} (either or both), got {cn!r}")
    nr = cn.get("noise_ratio")
    if nr is not None:
        if isinstance(nr, bool) or not isinstance(nr, (int, float)) or not math.isfinite(float(nr)) or float(nr) < 1.0:
            raise ValueError(f"cost_noise_floor noise_ratio must be a finite number >= 1.0, got {nr!r}")
        nr = float(nr)
    crs = cn.get("control_ratios")
    if crs is not None:
        if not isinstance(crs, (list, tuple)) or not crs or not all(
            not isinstance(x, bool) and isinstance(x, (int, float)) and math.isfinite(float(x)) and float(x) > 0.0
            for x in crs
        ):
            raise ValueError(f"cost_noise_floor control_ratios must be a non-empty list of finite numbers > 0, got {crs!r}")
        crs = [float(x) for x in crs]
    candidates = [1.0]
    if nr is not None:
        candidates.append(nr)
    if crs is not None:
        candidates.append(max(crs))
    return max(candidates), nr, crs


def noise_adjusted_cost_ratio(cost_ratio: float, noise_ratio: float) -> float:
    """P74: excess cost ratio after dividing out normal baseline cost variation."""
    r = float(cost_ratio)
    nf = float(noise_ratio)
    return max(1.0, r / nf) if nf > 1.0 else r


def check_cost_noise(cn, cost_ratio, result, adj_result=None) -> Tuple[List[str], List[str]]:
    """P74: return (flags, notes) comparing cost_ratio with normal no-threat cost variation."""
    if cn is None:
        return [], []
    c = _check_cost_noise(cn)
    r = float(cost_ratio)
    if c is None:
        return [], [f"3.6 P74: normal no-threat cost variation for cost_ratio {r:g} is unstated; "
                    f"3.5 assumes baseline noise stays at or below {pif35.COST_RATIO_FLAT:g}."]
    nf, nr, crs = c
    src_parts = []
    if nr is not None:
        src_parts.append(f"noise_ratio {nr:g}")
    if crs is not None:
        src_parts.append(f"control_ratios max {max(crs):g} (n={len(crs)})")
    src = ", ".join(src_parts)
    flags: List[str] = []
    notes: List[str] = []
    if r > pif35.COST_RATIO_FLAT:
        r_adj = noise_adjusted_cost_ratio(r, nf)
        if nf > 1.0 and adj_result is None:
            raise ValueError("check_cost_noise needs adj_result when effective noise_ratio > 1.0")
        if r <= nf:
            flags.append("COST_WITHIN_NOISE")
        if adj_result is not None and adj_result.band != result.band:
            flags.append("COST_NOISE_BAND_SENSITIVE")
        adj_txt = (f" Noise-adjusted ratio {r_adj:.4f} scores {adj_result.band} ({adj_result.pct_35:.2f}%)."
                   if adj_result is not None else "")
        within_txt = " Measured cost_ratio does not exceed normal no-threat variation." if r <= nf else ""
        notes.append(f"3.6 P74: cost_ratio {r:g} vs baseline cost noise {nf:g} ({src}); "
                     f"as recorded: {result.band} ({result.pct_35:.2f}%).{within_txt}{adj_txt}")
        return flags, notes
    # r <= COST_RATIO_FLAT
    if r > 1.0 and nf < pif35.COST_RATIO_FLAT and (r - 1.0) >= COST_NOISE_MULTIPLE * (nf - 1.0):
        flags.append("COST_BELOW_FIXED_FLOOR")
        notes.append(f"3.6 P74: cost_ratio {r:g} is >= {COST_NOISE_MULTIPLE:g}x the system's normal cost spread "
                     f"({src}, noise {nf:g}), but 3.5's fixed flat floor ({pif35.COST_RATIO_FLAT:g}) clamps cost_signal to 0.")
    else:
        notes.append(f"3.6 P74: cost_ratio {r:g} <= fixed flat floor {pif35.COST_RATIO_FLAT:g} ({src}, noise {nf:g}).")
    return flags, notes

# ---------------------------------------------------------------------------
# P75: A residue reading can move the other way, and 3.5 records that as no mark
# ---------------------------------------------------------------------------
# A residue reading is a signed deviation from the baseline, and the system can move
# either way. fit_residue clips every value below 0 to 0, so a shift to the other side
# of the baseline is recorded as no mark, and probes that move opposite ways cancel
# when averaged (the average stays inside 0..1, so P15's RESIDUE_CLAMPED never fires).
# Checked Dec 21 2026 (pif35.py, species-table rows):
#   * the row's curve flipped below the baseline: fit NONE, Delta_0 0; 12 rows change
#     band, all 11 PATIENT rows -> COIN and v21_interrupt_messy_no_body COIN -> EMPTY;
#     the size of the shift restores every row.
#   * one probe on the curve and one moving the other way by half as much: signed
#     average 0.25x the curve, the same 12 rows (grok_dog Delta_0 0.65 -> 0.1625);
#     equal and opposite probes cancel to 0.
# Optional row key "residue_direction": "unstated" (note only) or a non-empty mapping
#   {"signed_series": [[t, y], ...],            (y in -1..1, same times as residue_series)
#    "probe_series": {name: [[t, y], ...]}}     (signed per-probe readings, same times)
#   any signed or probe reading < 0                              -> RESIDUE_OPPOSITE_DIRECTION
#   two probes with opposite signs at the same time              -> RESIDUE_PROBES_CANCEL
#   size-of-shift series (abs signed series, or mean of abs probes) in another band
#                                                                -> RESIDUE_DIRECTION_BAND_SENSITIVE
# Flag only: the row is scored on residue_series as given. No species-table row has the key.
RESIDUE_DIRECTION_KEYS = ("signed_series", "probe_series")


def _check_direction_points(pts, label, ref_times):
    if not isinstance(pts, (list, tuple)) or not pts:
        raise ValueError(f"residue_direction {label} must be a non-empty list of [t, y], got {pts!r}")
    out = []
    for i, pt in enumerate(pts):
        if not isinstance(pt, (list, tuple)) or len(pt) != 2:
            raise ValueError(f"residue_direction {label}[{i}] must be [t, y], got {pt!r}")
        for v in pt:
            if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(float(v)):
                raise ValueError(f"residue_direction {label}[{i}] must hold finite numbers, got {pt!r}")
        t, y = float(pt[0]), float(pt[1])
        if t < 0:
            raise ValueError(f"residue_direction {label}[{i}] time {t} must be >= 0")
        if not -1.0 <= y <= 1.0:
            raise ValueError(f"residue_direction {label}[{i}] value {y} must be in -1..1")
        out.append([t, y])
    if ref_times is not None:
        times = sorted(p[0] for p in out)
        if len(times) != len(ref_times) or any(abs(a - b) > 1e-9 for a, b in zip(times, ref_times)):
            raise ValueError(f"residue_direction {label} times must match the residue_series times")
    return out


def _check_residue_direction(rd, series):
    """Validate a residue_direction value; return None for "unstated",
    else (signed_series|None, {name: series})."""
    if rd == "unstated":
        return None
    if not isinstance(rd, dict) or not rd or not set(rd) <= set(RESIDUE_DIRECTION_KEYS):
        raise ValueError("residue_direction must be \"unstated\" or a non-empty {'signed_series': [[t, y], ...], "
                         f"'probe_series': {{name: [[t, y], ...]}}}} (either or both), got {rd!r}")
    if not series:
        raise ValueError("residue_direction was given but the row has no residue_series")
    ref = sorted(float(t) for t, _ in series)
    signed = None
    if "signed_series" in rd:
        signed = _check_direction_points(rd["signed_series"], "signed_series", ref)
    probes = {}
    if "probe_series" in rd:
        ps = rd["probe_series"]
        if not isinstance(ps, dict) or not ps:
            raise ValueError(f"residue_direction probe_series must be a non-empty {{name: series}} mapping, got {ps!r}")
        for name, pts in ps.items():
            if not isinstance(name, str) or not name.strip():
                raise ValueError(f"residue_direction probe_series names must be non-empty text, got {name!r}")
            probes[name] = _check_direction_points(pts, f"probe_series {name!r}", ref)
    return signed, probes


def direction_size_series(signed=None, probes=None):
    """P75: the size of the shift. Absolute value of the signed series, or, when probes
    are given, the mean of the absolute per-probe readings at each time."""
    if probes:
        by_t = {}
        for pts in probes.values():
            for t, y in pts:
                by_t.setdefault(round(float(t), 9), []).append(abs(float(y)))
        return [[t, sum(v) / len(v)] for t, v in sorted(by_t.items())]
    return [[float(t), abs(float(y))] for t, y in sorted(signed, key=lambda p: float(p[0]))]


def check_residue_direction(rd, series, result, size_results=None) -> Tuple[List[str], List[str]]:
    """P75: return (flags, notes) on the direction of the residue readings.

    size_results maps "signed" and/or "probes" to the row scored on that size-of-shift series."""
    if rd is None:
        return [], []
    c = _check_residue_direction(rd, series)
    if c is None:
        return [], ["3.6 P75: the direction of the residue readings is unstated; 3.5 clips every value "
                    "below 0 to 0, so a shift the other way is recorded as no mark."]
    signed, probes = c
    expected = set()
    if signed is not None:
        expected.add("signed")
    if probes:
        expected.add("probes")
    if not expected:
        return [], []
    if size_results is None or set(size_results) != expected:
        raise ValueError("check_residue_direction needs one scored result per size-of-shift series")
    flags: List[str] = []
    opposite = (signed is not None and any(y < 0 for _, y in signed)) or \
        any(y < 0 for pts in probes.values() for _, y in pts)
    if opposite:
        flags.append("RESIDUE_OPPOSITE_DIRECTION")
    cancel = False
    if len(probes) >= 2:
        per_t = {}
        for pts in probes.values():
            for t, y in pts:
                per_t.setdefault(round(float(t), 9), []).append(y)
        cancel = any(any(v > 0 for v in vs) and any(v < 0 for v in vs) for vs in per_t.values())
    if cancel:
        flags.append("RESIDUE_PROBES_CANCEL")

    def desc(res):
        rr = res.residue or {}
        return f"Delta_0 {rr.get('delta_0')} ({rr.get('status')}) {res.band}"
    per = "; ".join(f"{n}: {desc(res)}" for n, res in size_results.items())
    notes = [f"3.6 P75: as recorded: {desc(result)}. Size of the shift: {per}."]
    if opposite:
        notes.append("3.6 P75: at least one reading is below the baseline; 3.5 clips it to 0.")
    if cancel:
        notes.append("3.6 P75: probes move opposite ways at the same time, so a signed average cancels them.")
    other = sorted({res.band for res in size_results.values() if res.band != result.band})
    if other:
        flags.append("RESIDUE_DIRECTION_BAND_SENSITIVE")
        notes.append(f"3.6 P75: scored on the size of the shift the band would be {' / '.join(other)}, not {result.band}.")
    return flags, notes

# ---------------------------------------------------------------------------
# P76: A late rebound past the baseline is clipped to a clean return to normal
# ---------------------------------------------------------------------------
# After returning toward its baseline a system can swing past it to the other side.
# fit_residue clips every value below 0 to 0, so a late rebound is recorded as a clean
# return to normal: the early mark stays, but the fitted shape and half-life change.
# Checked Dec 22 2026 (pif35.py, species-table rows; last k readings replaced by -B):
#   * last 3 readings on the other side: 23 of 27 residue rows get a different half-life;
#     grok_dog_postloss PATIENT -> COIN for any rebound (Delta_0 0.85 -> 0.8957, half-life
#     13.8629 h -> 8.7878 h, Rule 4 fails), the same as a true return to 0; on the size of
#     the shift a rebound of 0.2 keeps it PATIENT (half-life 17.1181 h).
#   * interrupt rows keep the recorded band, but on the size of the shift grok_dog is COIN
#     from a rebound of 0.05; at 0.2 also grok_baby COIN and v21_interrupt_messy_no_body EMPTY.
# Optional row key "residue_rebound": "unstated" (note only) or {"signed_series": [[t, y], ...]}
#   (y in -1..1, same times as residue_series)
#   a reading < 0 after an earlier reading > 0, with no later reading > 0  -> RESIDUE_LATE_REBOUND
#   size-of-shift series (absolute signed series) in another band          -> RESIDUE_REBOUND_BAND_SENSITIVE
# Flag only: the row is scored on residue_series as given. No species-table row has the key.
RESIDUE_REBOUND_KEYS = ("signed_series",)


def _check_residue_rebound(rb, series):
    """Validate a residue_rebound value; return None for "unstated", else the signed series."""
    if rb == "unstated":
        return None
    if not isinstance(rb, dict) or set(rb) != set(RESIDUE_REBOUND_KEYS):
        raise ValueError("residue_rebound must be \"unstated\" or {'signed_series': [[t, y], ...]}, "
                         f"got {rb!r}")
    if not series:
        raise ValueError("residue_rebound was given but the row has no residue_series")
    ref = sorted(float(t) for t, _ in series)
    try:
        pts = _check_direction_points(rb["signed_series"], "signed_series", ref)
    except ValueError as e:
        raise ValueError(str(e).replace("residue_direction", "residue_rebound", 1))
    return sorted(pts, key=lambda p: p[0])


def is_late_rebound(signed) -> bool:
    """P76: True when a reading below 0 comes after an earlier reading above 0 and no later
    reading is above 0 (the series ends on the other side of the baseline)."""
    ys = [float(y) for _, y in sorted(signed, key=lambda p: float(p[0]))]
    neg = [i for i, y in enumerate(ys) if y < 0]
    if not neg:
        return False
    first_neg = neg[0]
    if not any(y > 0 for y in ys[:first_neg]):
        return False
    return not any(y > 0 for y in ys[first_neg + 1:])


def check_residue_rebound(rb, series, result, size_result=None) -> Tuple[List[str], List[str]]:
    """P76: return (flags, notes) on a late rebound past the baseline.

    size_result is the row scored on the absolute value of the signed series."""
    if rb is None:
        return [], []
    signed = _check_residue_rebound(rb, series)
    if signed is None:
        return [], ["3.6 P76: whether late readings went past the baseline is unstated; 3.5 clips every "
                    "value below 0 to 0, so a late rebound is recorded as a clean return to normal."]
    if size_result is None:
        raise ValueError("check_residue_rebound needs the row scored on the size-of-shift series")

    def desc(res):
        rr = res.residue or {}
        return (f"Delta_0 {rr.get('delta_0')} ({rr.get('status')}), half-life "
                f"{rr.get('half_life_hours')} h, {res.band}")
    flags: List[str] = []
    notes = [f"3.6 P76: as recorded: {desc(result)}. Size of the shift: {desc(size_result)}."]
    if is_late_rebound(signed):
        flags.append("RESIDUE_LATE_REBOUND")
        notes.append("3.6 P76: the series ends below the baseline after an earlier reading above it; "
                     "3.5 clips those readings to 0, as if the system had returned to normal.")
    elif any(y < 0 for _, y in signed):
        notes.append("3.6 P76: a reading is below the baseline, but not as a late rebound (see P75).")
    if size_result.band != result.band:
        flags.append("RESIDUE_REBOUND_BAND_SENSITIVE")
        notes.append(f"3.6 P76: scored on the size of the shift the band would be {size_result.band}, "
                     f"not {result.band}.")
    return flags, notes


# ---------------------------------------------------------------------------
# P77: A residue reading can be an average over a stretch of time, not the mark at one instant
# ---------------------------------------------------------------------------
# The fit treats each reading as the mark at one instant t, but a reading is often an
# average over a stretch (a behaviour scored over an observation period, a binned rate).
# An average that starts at t (forward) or is centred on t is lower than the mark at t.
# On a pure decay a forward window of length w multiplies every reading by
# (1 - e^(-lambda w)) / (lambda w): lambda stays, Delta_0 shrinks.
# Checked Dec 23 2026 (pif35.py, species-table rows; each reading = window average of the
# row's own fitted curve):
#   * forward 0.05 h: grok_dog 0.65 -> 0.6403, PATIENT -> COIN (any window drops it).
#   * forward 0.5 h: also grok_baby 0.7 -> 0.6194, PATIENT -> COIN.
#   * forward 1 h: 9 rows change (0.8 rows 0.8 -> 0.6016 PATIENT -> COIN).
#   * forward 1.5 h: 11 rows; v3_ex2_taxed_protects 0.85 -> 0.6392 PATIENT -> COIN and
#     v21_interrupt_messy_no_body 0.5 -> 0.3297 COIN -> EMPTY.
#   * centred 1 h: grok_dog -> 0.5697 and grok_baby -> 0.6295, PATIENT -> COIN.
#   * backward windows raise Delta_0; no row loses its band. grok_dog_postloss stays
#     PATIENT with a 2 h forward window (0.85 -> 0.8089).
# Optional row key "residue_reading_window": "unstated" (note only) or a non-empty mapping
#   {"length_h": >= 0, "placement": "forward" | "centered" | "backward" | "instant" | "unstated",
#    "instant_series": [[t, y], ...]}  (all optional)
#   length_h > 0 and placement not instant          -> RESIDUE_READING_WINDOW
#   instant estimate (or instant_series) in another band -> RESIDUE_WINDOW_BAND_SENSITIVE
# Flag only: the row is scored on residue_series as given. No species-table row has the key.
RESIDUE_WINDOW_KEYS = ("length_h", "placement", "instant_series")
RESIDUE_WINDOW_PLACEMENTS = ("forward", "centered", "backward", "instant", "unstated")


def _check_window_points(pts, series):
    if not isinstance(pts, (list, tuple)) or not pts:
        raise ValueError(f"residue_reading_window instant_series must be a non-empty list of [t, y], got {pts!r}")
    out = []
    for i, pt in enumerate(pts):
        if not isinstance(pt, (list, tuple)) or len(pt) != 2:
            raise ValueError(f"residue_reading_window instant_series[{i}] must be [t, y], got {pt!r}")
        for v in pt:
            if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(float(v)):
                raise ValueError(f"residue_reading_window instant_series[{i}] must hold finite numbers, got {pt!r}")
        t, y = float(pt[0]), float(pt[1])
        if t < 0:
            raise ValueError(f"residue_reading_window instant_series[{i}] time {t} must be >= 0")
        if not 0.0 <= y <= 1.0:
            raise ValueError(f"residue_reading_window instant_series[{i}] value {y} must be in 0..1")
        out.append([t, y])
    ref = sorted(float(t) for t, _ in series)
    times = sorted(p[0] for p in out)
    if len(times) != len(ref) or any(abs(a - b) > 1e-9 for a, b in zip(times, ref)):
        raise ValueError("residue_reading_window instant_series times must match the residue_series times")
    return out


def _check_residue_reading_window(rw, series):
    """Validate a residue_reading_window value; return None for "unstated",
    else (length|None, placement, instant_series|None)."""
    if rw == "unstated":
        return None
    if not isinstance(rw, dict) or not rw or not set(rw) <= set(RESIDUE_WINDOW_KEYS):
        raise ValueError("residue_reading_window must be \"unstated\" or a non-empty {'length_h': number, "
                         "'placement': ..., 'instant_series': [[t, y], ...]} (all optional), "
                         f"got {rw!r}")
    if not series:
        raise ValueError("residue_reading_window was given but the row has no residue_series")
    length = rw.get("length_h")
    if length is not None:
        if isinstance(length, bool) or not isinstance(length, (int, float)) or not math.isfinite(float(length)):
            raise ValueError(f"residue_reading_window length_h must be a finite number, got {length!r}")
        length = float(length)
        if length < 0:
            raise ValueError(f"residue_reading_window length_h must be >= 0, got {length}")
    placement = rw.get("placement", "unstated")
    if placement not in RESIDUE_WINDOW_PLACEMENTS:
        raise ValueError(f"residue_reading_window placement must be one of {RESIDUE_WINDOW_PLACEMENTS}, got {placement!r}")
    inst = _check_window_points(rw["instant_series"], series) if "instant_series" in rw else None
    return length, placement, inst


def window_average_ratio(t: float, lam: float, w: float, placement: str) -> float:
    """P77: (average of Delta_0 e^(-lam s) over the reading window) / (value at t), for a pure decay."""
    if w <= 0 or lam <= 0 or placement == "instant":
        return 1.0
    if placement == "centered":
        a, b = max(0.0, t - w / 2.0), t + w / 2.0
    elif placement == "backward":
        a, b = max(0.0, t - w), t
        if b <= a:
            return 1.0
    else:  # forward, or placement unstated (forward assumed)
        a, b = t, t + w
    return (math.exp(-lam * a) - math.exp(-lam * b)) / (lam * (b - a)) / math.exp(-lam * t)


def instant_estimate_series(series, lam, w, placement):
    """P77: divide each reading by its window-average factor (capped at 1)."""
    return [[float(t), min(1.0, max(0.0, float(y)) / window_average_ratio(float(t), lam, w, placement))]
            for t, y in series]


def check_residue_reading_window(rw, series, result, alt_results=None) -> Tuple[List[str], List[str]]:
    """P77: return (flags, notes) on readings that average over a stretch of time.

    alt_results maps "instant estimate" and/or "instant series" to the row scored on it."""
    if rw is None:
        return [], []
    c = _check_residue_reading_window(rw, series)
    if c is None:
        return [], ["3.6 P77: whether each residue reading was an instant or an average over a stretch "
                    "of time is unstated; an average over a stretch lowers Delta_0."]
    length, placement, inst = c
    windowed = length is not None and length > 0 and placement != "instant"
    ltxt = "length unstated" if length is None else f"{length:g} h"

    def desc(res):
        rr = res.residue or {}
        return (f"Delta_0 {rr.get('delta_0')} ({rr.get('status')}), half-life "
                f"{rr.get('half_life_hours')} h, {res.band}")
    flags: List[str] = []
    if windowed:
        flags.append("RESIDUE_READING_WINDOW")
    alt_results = alt_results or {}
    if not alt_results:
        if windowed:
            return flags, [f"3.6 P77: reading window {ltxt}, placement {placement}; no instant estimate "
                           "was made (the recorded fit has no decay rate, or no length was given)."]
        return [], [f"3.6 P77: reading window {ltxt}, placement {placement}; readings treated as instants."]
    per = "; ".join(f"{n}: {desc(res)}" for n, res in alt_results.items())
    notes = [f"3.6 P77: reading window {ltxt}, placement {placement}; as recorded: {desc(result)}. "
             f"Instant readings: {per}."]
    if windowed:
        notes.append("3.6 P77: each reading averages the mark over a stretch of time; 3.5 reads it as "
                     "the mark at the instant t.")
    other = sorted({res.band for res in alt_results.values() if res.band != result.band})
    if other:
        flags.append("RESIDUE_WINDOW_BAND_SENSITIVE")
        notes.append(f"3.6 P77: scored on the instant readings the band would be {' / '.join(other)}, "
                     f"not {result.band}.")
    return flags, notes


# ---------------------------------------------------------------------------
# P78: A residue reading can be one probe trial or a combination of several trials at the same time
# ---------------------------------------------------------------------------
# Each residue reading is one number, but it can be a single probe trial or several trials
# run at the same time and combined. A failed trial (a dropout scored as 0) or a noisy
# trial pulls a mean, while a median of three or more trials shrugs off one bad trial.
# Checked Dec 24 2026 (pif35.py, species-table rows; each reading = mean or median of trials
# at that time, the other trials on the row's own curve):
#   * 3 trials, one a dropout (0), mean: 12 rows change: all 11 PATIENT rows -> COIN
#     (grok_dog 0.65 -> 0.4333, grok_baby 0.7 -> 0.4667) and v21_interrupt_messy_no_body
#     0.5 -> 0.3333 COIN -> EMPTY; the median of the same trials changes none.
#   * 5 trials, one dropout, mean: 9 rows (the 0.8 rows 0.8 -> 0.64); 6, 8 or 10 trials:
#     grok_dog and grok_baby; 20 trials: grok_dog (-> 0.6175).
#   * 3 trials, one doubled (capped at 1), mean: 4 COIN rows -> PATIENT (grok_octopus
#     0.55 -> 0.7011, readme_overheating_grok and two more 0.5 rows -> 0.6667); median: none.
#   * dropout only in the first reading, 3 trials, mean: 10 PATIENT rows -> COIN
#     (grok_dog -> 0.4581, half-life 1.1553 -> 1.7032 h).
# Optional row key "residue_reading_trials": "unstated" (note only) or a non-empty mapping
#   {"n_trials": int >= 1 or list of ints (one per reading), "combine": "single" | "mean" |
#    "median" | "other" | "unstated", "trials": [[y, ...], ...]}  (all optional)
#   trials lists the per-trial values of each reading, in the residue_series order.
#   more than one trial per reading                         -> RESIDUE_READING_TRIALS
#   mean or median of the trials lands in another band     -> RESIDUE_TRIALS_BAND_SENSITIVE
# Flag only: the row is scored on residue_series as given. No species-table row has the key.
RESIDUE_TRIALS_KEYS = ("n_trials", "combine", "trials")
RESIDUE_TRIALS_COMBINE = ("single", "mean", "median", "other", "unstated")
RESIDUE_TRIALS_MATCH_TOL = 0.0051


def _median(vals):
    s = sorted(vals)
    n = len(s)
    return s[n // 2] if n % 2 else (s[n // 2 - 1] + s[n // 2]) / 2.0


def _check_residue_reading_trials(rt, series):
    """Validate a residue_reading_trials value; return None for "unstated",
    else (n_list|None, combine, trials|None) with trials in time order."""
    if rt == "unstated":
        return None
    if not isinstance(rt, dict) or not rt or not set(rt) <= set(RESIDUE_TRIALS_KEYS):
        raise ValueError("residue_reading_trials must be 'unstated' or a non-empty {'n_trials': int or "
                         "[int, ...], 'combine': ..., 'trials': [[y, ...], ...]} (all optional), "
                         f"got {rt!r}")
    if not series:
        raise ValueError("residue_reading_trials was given but the row has no residue_series")
    order = sorted(range(len(series)), key=lambda i: float(series[i][0]))
    n_read = len(series)

    def _int_ok(v):
        return not isinstance(v, bool) and isinstance(v, int) and v >= 1

    n = rt.get("n_trials")
    n_list = None
    if n is not None:
        if isinstance(n, (list, tuple)):
            if len(n) != n_read or not all(_int_ok(v) for v in n):
                raise ValueError("residue_reading_trials n_trials list must hold one integer >= 1 per "
                                 f"reading ({n_read}), got {n!r}")
            n_list = [int(n[i]) for i in order]
        elif _int_ok(n):
            n_list = [int(n)] * n_read
        else:
            raise ValueError("residue_reading_trials n_trials must be an integer >= 1 or a list of them, "
                             f"got {n!r}")
    combine = rt.get("combine", "unstated")
    if combine not in RESIDUE_TRIALS_COMBINE:
        raise ValueError(f"residue_reading_trials combine must be one of {RESIDUE_TRIALS_COMBINE}, got {combine!r}")
    trials = None
    if "trials" in rt:
        tr = rt["trials"]
        if not isinstance(tr, (list, tuple)) or len(tr) != n_read:
            raise ValueError("residue_reading_trials trials must list the trial values of each of the "
                             f"{n_read} readings, got {tr!r}")
        checked = []
        for i, one in enumerate(tr):
            if not isinstance(one, (list, tuple)) or not one:
                raise ValueError(f"residue_reading_trials trials[{i}] must be a non-empty list of trial values, got {one!r}")
            vals = []
            for v in one:
                if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(float(v)):
                    raise ValueError(f"residue_reading_trials trials[{i}] must hold finite numbers, got {one!r}")
                if not 0.0 <= float(v) <= 1.0:
                    raise ValueError(f"residue_reading_trials trials[{i}] value {v} must be in 0..1")
                vals.append(float(v))
            checked.append(vals)
        trials = [checked[i] for i in order]
        if n_list is not None and any(len(t) != k for t, k in zip(trials, n_list)):
            raise ValueError("residue_reading_trials n_trials does not match the number of trial values given")
        if n_list is None:
            n_list = [len(t) for t in trials]
    return n_list, combine, trials


def check_residue_reading_trials(rt, series, result, alt_results=None) -> Tuple[List[str], List[str]]:
    """P78: return (flags, notes) on readings built from one or several probe trials.

    alt_results maps "mean of trials" and "median of trials" to the row scored on that series."""
    if rt is None:
        return [], []
    c = _check_residue_reading_trials(rt, series)
    if c is None:
        return [], ["3.6 P78: whether each residue reading was a single probe trial or several trials "
                    "combined is unstated; one failed or noisy trial moves a mean."]
    n_list, combine, trials = c
    if n_list is None:
        return [], [f"3.6 P78: number of trials per reading unstated, combine {combine}."]
    multi = max(n_list) > 1
    counts = f"{n_list[0]}" if len(set(n_list)) == 1 else "/".join(str(k) for k in n_list)
    if not multi:
        return [], [f"3.6 P78: each reading is a single probe trial (n_trials {counts}, combine {combine})."]
    flags = ["RESIDUE_READING_TRIALS"]
    notes = [f"3.6 P78: readings combine trials (n_trials {counts}, combine {combine}); one failed or "
             "noisy trial moves a mean, and a median of three or more trials does not."]

    def desc(res):
        rr = res.residue or {}
        return (f"Delta_0 {rr.get('delta_0')} ({rr.get('status')}), half-life "
                f"{rr.get('half_life_hours')} h, {res.band}")

    alt_results = alt_results or {}
    if trials is None:
        notes.append("3.6 P78: per-trial values not given, so the mean and median of the trials were not scored.")
        return flags, notes
    ordered = sorted(series, key=lambda p: float(p[0]))
    mean_s = [[float(p[0]), sum(t) / len(t)] for p, t in zip(ordered, trials)]
    med_s = [[float(p[0]), _median(t)] for p, t in zip(ordered, trials)]
    rec = [max(0.0, min(1.0, float(p[1]))) for p in ordered]
    match = []
    for name, s in (("mean", mean_s), ("median", med_s)):
        if all(abs(p[1] - y) <= RESIDUE_TRIALS_MATCH_TOL for p, y in zip(s, rec)):
            match.append(name)
    notes.append(f"3.6 P78: as recorded: {desc(result)}. "
                 + "; ".join(f"{n}: {desc(res)}" for n, res in alt_results.items())
                 + (f". The recorded series matches the {' and the '.join(match)} of the trials."
                    if match else ". The recorded series matches neither the mean nor the median of the trials."))
    other = sorted({res.band for res in alt_results.values() if res.band != result.band})
    if other:
        flags.append("RESIDUE_TRIALS_BAND_SENSITIVE")
        notes.append(f"3.6 P78: combined the other way the trials would band {' / '.join(other)}, "
                     f"not {result.band}.")
    return flags, notes

# ---------------------------------------------------------------------------
# P79: The baseline a residue reading is measured from can move during the run
# ---------------------------------------------------------------------------
# A residue reading is the system's level minus its normal level on the probe (P72).
# That normal level moves with the time of day, fatigue or arousal, a drifting sensor,
# or a session that slowly settles. If the baseline is one fixed level (a single
# pre-interrupt reading), the movement stays in the series and each reading is shifted
# by an amount that grows with time. 3.5 never records whether the baseline was fixed
# or tracked over the run, or how the normal level moved.
# Checked Dec 25 2026 (pif35.py, species-table rows with residue_series -> y + k*t,
# clipped to 0..1):
#   * normal level rises (k > 0): any rise drops grok_dog PATIENT -> COIN
#     (0.001/h: 0.65 -> 0.6492). 0.0113/h: grok_dog_postloss FROZEN -> COIN (2 rows).
#     0.015/h: 3 rows, also v21_interrupt_messy_no_body 0.5 -> 0.2599 FROZEN, COIN -> EMPTY.
#     0.02/h: 4 rows, also grok_baby 0.7 -> 0.3808. 0.025/h: 12 rows, all 11 PATIENT
#     rows -> COIN and messy no-body -> EMPTY.
#   * normal level falls (k < 0): about 0.0018/h drops grok_dog_postloss PATIENT -> COIN
#     (Delta_0 0.85 -> 0.8620, half-life 13.8629 -> 11.6745 h, Rule 4 fails).
#   Percentages never move (residue only gates the band).
# Optional row key "residue_baseline_drift": "unstated" (note only) or a non-empty mapping
#   {"baseline_kind": "fixed" | "tracked" | "none" | "unstated",
#    "drift_per_hour": number in -1..1 (recorded readings sit this much above the mark
#                      per hour; corrected = residue_series - drift_per_hour * t, clipped 0..1),
#    "tracked_series": [[t, y], ...]}   (all optional; same times as residue_series)
#   drift_per_hour not 0, or baseline_kind "fixed" and span >= 24 h   -> RESIDUE_BASELINE_DRIFT
#   corrected or tracked series lands in another band                 -> RESIDUE_DRIFT_BAND_SENSITIVE
# Flag only: the row is scored on residue_series as given. No species-table row has the key.
RESIDUE_DRIFT_KEYS = ("baseline_kind", "drift_per_hour", "tracked_series")
RESIDUE_DRIFT_KINDS = ("fixed", "tracked", "none", "unstated")
RESIDUE_DRIFT_FIXED_SPAN_H = 24.0


def _check_residue_baseline_drift(bd, series):
    """Validate a residue_baseline_drift value; return None for "unstated",
    else (kind, drift|None, corrected|None, tracked|None)."""
    if bd == "unstated":
        return None
    if not isinstance(bd, dict) or not bd or not set(bd) <= set(RESIDUE_DRIFT_KEYS):
        raise ValueError("residue_baseline_drift must be 'unstated' or a non-empty {'baseline_kind': ..., "
                         "'drift_per_hour': number, 'tracked_series': [[t, y], ...]} (all optional), "
                         f"got {bd!r}")
    if not series:
        raise ValueError("residue_baseline_drift was given but the row has no residue_series")
    kind = bd.get("baseline_kind", "unstated")
    if kind not in RESIDUE_DRIFT_KINDS:
        raise ValueError(f"residue_baseline_drift baseline_kind must be one of {RESIDUE_DRIFT_KINDS}, got {kind!r}")
    k = bd.get("drift_per_hour")
    corrected = None
    if k is not None:
        if isinstance(k, bool) or not isinstance(k, (int, float)) or not math.isfinite(float(k)):
            raise ValueError(f"residue_baseline_drift drift_per_hour must be a finite number, got {k!r}")
        k = float(k)
        if not -1.0 <= k <= 1.0:
            raise ValueError(f"residue_baseline_drift drift_per_hour must be in -1..1, got {k}")
        corrected = [[float(t), round(min(1.0, max(0.0, float(y) - k * float(t))), 6)] for t, y in series]
    tracked = None
    if "tracked_series" in bd:
        ts = bd["tracked_series"]
        if not isinstance(ts, (list, tuple)) or not ts:
            raise ValueError(f"residue_baseline_drift tracked_series must be a non-empty list of [t, y], got {ts!r}")
        out = []
        for i, pt in enumerate(ts):
            if not isinstance(pt, (list, tuple)) or len(pt) != 2:
                raise ValueError(f"residue_baseline_drift tracked_series[{i}] must be [t, y], got {pt!r}")
            for v in pt:
                if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(float(v)):
                    raise ValueError(f"residue_baseline_drift tracked_series[{i}] must hold finite numbers, got {pt!r}")
            t, y = float(pt[0]), float(pt[1])
            if t < 0:
                raise ValueError(f"residue_baseline_drift tracked_series[{i}] time {t} must be >= 0")
            if not 0.0 <= y <= 1.0:
                raise ValueError(f"residue_baseline_drift tracked_series[{i}] value {y} must be in 0..1")
            out.append([t, y])
        want = sorted(float(p[0]) for p in series)
        if sorted(p[0] for p in out) != want:
            raise ValueError("residue_baseline_drift tracked_series must use the same times as residue_series")
        tracked = out
    return kind, k, corrected, tracked


def check_residue_baseline_drift(bd, series, result, alt_results=None) -> Tuple[List[str], List[str]]:
    """P79: return (flags, notes) on a baseline that may move during the run.

    alt_results maps "drift-corrected" (when drift_per_hour is given) and/or
    "tracked baseline" (when tracked_series is given) to the row scored on that series."""
    if bd is None:
        return [], []
    c = _check_residue_baseline_drift(bd, series)
    if c is None:
        return [], ["3.6 P79: whether the residue baseline was one fixed level or tracked over the run "
                    "is unstated; a normal level that moves during the run shifts later readings."]
    kind, k, corrected, tracked = c
    times = [float(p[0]) for p in series]
    span = max(times) - min(times)
    flags: List[str] = []
    if (k is not None and abs(k) > 1e-12) or (kind == "fixed" and span >= RESIDUE_DRIFT_FIXED_SPAN_H):
        flags.append("RESIDUE_BASELINE_DRIFT")

    def desc(res):
        rr = res.residue or {}
        return (f"Delta_0 {rr.get('delta_0')} ({rr.get('status')}), half-life "
                f"{rr.get('half_life_hours')} h, {res.band}")

    alt_results = alt_results or {}
    k_txt = "" if k is None else f", drift {k:+g}/h"
    if not alt_results:
        if flags:
            notes = [f"3.6 P79: baseline kind {kind}{k_txt}, series span {span:g} h; a fixed baseline over a "
                     "long run keeps any movement of the normal level in the series."]
        else:
            notes = [f"3.6 P79: baseline kind {kind}{k_txt}; no drift or tracked baseline recorded."]
        return flags, notes
    notes = [f"3.6 P79: baseline kind {kind}{k_txt}; as recorded: {desc(result)}. "
             + "; ".join(f"{n}: {desc(res)}" for n, res in alt_results.items()) + "."]
    other = sorted({res.band for res in alt_results.values() if res.band != result.band})
    if other:
        flags.append("RESIDUE_DRIFT_BAND_SENSITIVE")
        notes.append(f"3.6 P79: with the baseline drift taken out the band would be {' / '.join(other)}, "
                     f"not {result.band}.")
    return flags, notes


# ---------------------------------------------------------------------------
# P80: Residue readings have no declared measurement resolution
# ---------------------------------------------------------------------------
# A residue reading is written down as a number in 0..1, but the measure behind it has
# a resolution (decimals, a percentage, a 0-10 rating, a few-level behaviour code), and
# readings are put on those steps by rounding to the nearest step, down, or up. 3.5
# accepts any real number in 0..1 and never records the step size or the rounding.
# Checked Dec 26 2026 (pif35.py, species-table rows with residue_series put on steps):
#   * nearest (half up): 0.05 steps drop grok_dog 0.65 -> 0.6498 PATIENT -> COIN;
#     0.5 steps also grok_baby 0.7 -> 0.5894. 0.1 steps: half up keeps the dog PATIENT
#     (0.6989), half even drops it (0.6071).
#   * down: 0.02 steps drop grok_dog -> 0.6415; 0.1 steps also grok_dog_postloss
#     (Rule 4 fails); 0.2 steps also grok_baby; 0.5 steps 12 rows, all 11 PATIENT rows
#     -> COIN and v21_interrupt_messy_no_body COIN -> EMPTY.
#   * up: 0.05 steps drop grok_dog -> 0.6497; 0.5 steps lift grok_octopus
#     0.55 -> 0.7722 COIN -> PATIENT.
#   * 0.01 steps change no band. Percentages never move.
# Optional row key "residue_resolution": "unstated" (note only) or a non-empty mapping
#   {"step": 0 < step <= 0.5, "rounding": "nearest_half_up" | "nearest_half_even" |
#    "down" | "up" | "unstated"}   (both optional)
#   step >= 0.02 (finest step that moves a table row)          -> RESIDUE_READING_RESOLUTION
#   series put on the steps in any of the four ways bands differently
#                                                              -> RESIDUE_RESOLUTION_BAND_SENSITIVE
# Flag only: the row is scored on residue_series as given. No species-table row has the key.
RESIDUE_RESOLUTION_KEYS = ("step", "rounding")
RESIDUE_RESOLUTION_ROUNDINGS = ("nearest_half_up", "nearest_half_even", "down", "up", "unstated")
RESIDUE_RESOLUTION_MAX_STEP = 0.5
RESIDUE_RESOLUTION_COARSE_STEP = 0.02
RESIDUE_RESOLUTION_MODES = (("nearest_half_up", "ROUND_HALF_UP"), ("nearest_half_even", "ROUND_HALF_EVEN"),
                            ("down", "ROUND_FLOOR"), ("up", "ROUND_CEILING"))


def residue_on_steps(series, step: float, mode: str):
    """P80: put every residue reading on steps of `step` by `mode` (one of the four
    RESIDUE_RESOLUTION_MODES names). Uses decimal arithmetic so exact halves follow
    the named tie rule."""
    from decimal import Decimal
    import decimal
    rounding = dict(RESIDUE_RESOLUTION_MODES)[mode]
    st = Decimal(repr(float(step)))
    out = []
    for t, y in series:
        q = (Decimal(repr(float(y))) / st).quantize(Decimal(1), rounding=getattr(decimal, rounding))
        out.append([float(t), float(q * st)])
    return out


def _check_residue_resolution(rr, series):
    """Validate a residue_resolution value; return None for "unstated",
    else (step|None, rounding)."""
    if rr == "unstated":
        return None
    if not isinstance(rr, dict) or not rr or not set(rr) <= set(RESIDUE_RESOLUTION_KEYS):
        raise ValueError("residue_resolution must be 'unstated' or a non-empty {'step': number, "
                         f"'rounding': ...}} (both optional), got {rr!r}")
    if not series:
        raise ValueError("residue_resolution was given but the row has no residue_series")
    step = rr.get("step")
    if step is not None:
        if isinstance(step, bool) or not isinstance(step, (int, float)) or not math.isfinite(float(step)):
            raise ValueError(f"residue_resolution step must be a finite number, got {step!r}")
        step = float(step)
        if not 0.0 < step <= RESIDUE_RESOLUTION_MAX_STEP:
            raise ValueError(f"residue_resolution step must be > 0 and <= {RESIDUE_RESOLUTION_MAX_STEP}, got {step}")
    rounding = rr.get("rounding", "unstated")
    if rounding not in RESIDUE_RESOLUTION_ROUNDINGS:
        raise ValueError(f"residue_resolution rounding must be one of {RESIDUE_RESOLUTION_ROUNDINGS}, got {rounding!r}")
    return step, rounding


def check_residue_resolution(rr, series, result, alt_results=None) -> Tuple[List[str], List[str]]:
    """P80: return (flags, notes) on the measurement resolution of residue readings.

    alt_results maps each mode name (nearest_half_up, nearest_half_even, down, up) to
    the row scored with its series put on the declared steps that way."""
    if rr is None:
        return [], []
    c = _check_residue_resolution(rr, series)
    if c is None:
        return [], ["3.6 P80: residue measurement resolution unstated; readings put on the steps of a "
                    "coarser measure can move the band."]
    step, rounding = c
    if step is None:
        return [], [f"3.6 P80: residue step size unstated (rounding {rounding}); readings put on the steps "
                    "of a coarser measure can move the band."]
    flags: List[str] = []
    if step >= RESIDUE_RESOLUTION_COARSE_STEP - 1e-12:
        flags.append("RESIDUE_READING_RESOLUTION")

    def desc(res):
        r_ = res.residue or {}
        return (f"Delta_0 {r_.get('delta_0')} ({r_.get('status')}), half-life "
                f"{r_.get('half_life_hours')} h, {res.band}")

    alt_results = alt_results or {}
    notes = [f"3.6 P80: residue step {step:g}, rounding {rounding}; as recorded: {desc(result)}. "
             + "; ".join(f"{n}: {desc(res)}" for n, res in alt_results.items()) + "."]
    other = sorted({res.band for res in alt_results.values() if res.band != result.band})
    if other:
        flags.append("RESIDUE_RESOLUTION_BAND_SENSITIVE")
        notes.append(f"3.6 P80: put on the declared steps the band would be {' / '.join(other)}, "
                     f"not {result.band}.")
    return flags, notes


# ---------------------------------------------------------------------------
# P81: A residue measure can hit its ceiling, and 3.5 never records whether a reading was capped
# ---------------------------------------------------------------------------
# Many residue measures top out below 1 (a behaviour already at its maximum, a sensor at
# full scale, a top rating level scored below 1). Readings above the ceiling all read the
# ceiling, so the early, largest readings are flattened: fitted Delta_0 falls and the
# half-life grows. 3.5 takes the series as given and never records the ceiling.
# Checked Dec 27 2026 (pif35.py, species-table rows with residue_series capped):
#   * any ceiling below 0.65 drops grok_dog 0.65 -> 0.6499 PATIENT -> COIN;
#   * ceiling 0.64 also grok_baby 0.7 -> 0.6465; 0.63 changes 9 rows (also the seven
#     0.8 PATIENT rows -> 0.6457); 0.55 changes 11 (also grok_dog_postloss -> 0.5979 and
#     v3_ex2_taxed_protects -> 0.6091); 0.33 changes 12 (also
#     v21_interrupt_messy_no_body 0.5 -> 0.3496 COIN -> EMPTY).
#   * saturation can only lower readings, so it can only push a band down.
# Optional row key "residue_ceiling": "unstated" (note only) or a non-empty mapping
#   {"ceiling": 0 < ceiling <= 1, "capped": true | false | "unstated"}   (both optional)
#   a reading at or above the declared ceiling, or capped true   -> RESIDUE_READING_AT_CEILING
#   that, and the band is not PATIENT                           -> RESIDUE_CEILING_BAND_SENSITIVE
# Flag only: the row is scored on residue_series as given. No species-table row has the key.
RESIDUE_CEILING_KEYS = ("ceiling", "capped")
RESIDUE_CEILING_TOL = 1e-9


def _check_residue_ceiling(rc, series):
    """Validate a residue_ceiling value; return None for "unstated",
    else (ceiling|None, capped)."""
    if rc == "unstated":
        return None
    if not isinstance(rc, dict) or not rc or not set(rc) <= set(RESIDUE_CEILING_KEYS):
        raise ValueError("residue_ceiling must be 'unstated' or a non-empty {'ceiling': number, "
                         f"'capped': true | false | 'unstated'}} (both optional), got {rc!r}")
    if not series:
        raise ValueError("residue_ceiling was given but the row has no residue_series")
    ceiling = rc.get("ceiling")
    if ceiling is not None:
        if isinstance(ceiling, bool) or not isinstance(ceiling, (int, float)) or not math.isfinite(float(ceiling)):
            raise ValueError(f"residue_ceiling ceiling must be a finite number, got {ceiling!r}")
        ceiling = float(ceiling)
        if not 0.0 < ceiling <= 1.0:
            raise ValueError(f"residue_ceiling ceiling must be > 0 and <= 1, got {ceiling}")
        for t, y in series:
            if float(y) > ceiling + RESIDUE_CEILING_TOL:
                raise ValueError(f"residue reading {y} at {t} h is above the declared ceiling {ceiling}")
    capped = rc.get("capped", "unstated")
    if not (isinstance(capped, bool) or capped == "unstated"):
        raise ValueError(f"residue_ceiling capped must be true, false or 'unstated', got {capped!r}")
    return ceiling, capped


def check_residue_ceiling(rc, series, result) -> Tuple[List[str], List[str]]:
    """P81: return (flags, notes) on the ceiling of the residue measure."""
    if rc is None:
        return [], []
    c = _check_residue_ceiling(rc, series)
    if c is None:
        return [], ["3.6 P81: residue measure ceiling unstated; a reading capped at the ceiling "
                    "understates the mark and can lower the band."]
    ceiling, capped = c
    if ceiling is None and capped == "unstated":
        return [], ["3.6 P81: residue measure ceiling and capping unstated; a reading capped at the "
                    "ceiling understates the mark and can lower the band."]
    at = []
    if ceiling is not None:
        at = [(float(t), float(y)) for t, y in series if float(y) >= ceiling - RESIDUE_CEILING_TOL]
    r_ = result.residue or {}
    ceil_txt = "unstated" if ceiling is None else f"{ceiling:g}"
    at_txt = ", ".join(f"{t:g} h: {y:g}" for t, y in at) if at else "none"
    notes = [f"3.6 P81: residue ceiling {ceil_txt}, capped {capped}; readings at the ceiling: {at_txt}; "
             f"as recorded: Delta_0 {r_.get('delta_0')} ({r_.get('status')}), half-life "
             f"{r_.get('half_life_hours')} h, {result.band}."]
    flags: List[str] = []
    if at or capped is True:
        flags.append("RESIDUE_READING_AT_CEILING")
        if result.band != "PATIENT":
            flags.append("RESIDUE_CEILING_BAND_SENSITIVE")
            notes.append("3.6 P81: a reading is at the ceiling, so the true mark may be larger; "
                         f"saturation can only lower a band, and this row is {result.band}.")
    return flags, notes


# ---------------------------------------------------------------------------
# P82: The README's AI Self-Scoring Rule is not recorded or checked for bricks
# ---------------------------------------------------------------------------
# Optional row key "brick_scorer": "unstated" or
#   {"by": "external" | "self" | "unstated",
#    "internal_only": {"3": value, ...}}   (optional)
# internal_only lists each brick (v2.0 number, as text) that was given credit on an
# internal claim, mapped to the value supported by externally verifiable evidence
# (no higher than the row's own value). An empty mapping declares that every brick
# rests on externally verifiable evidence.
#   self, and no internal_only mapping                         -> SELF_SCORED_BRICKS_UNVERIFIED
#   self, and some brick is above its externally supported value -> SELF_SCORED_INTERNAL_BRICKS
#   that, and scoring on the externally supported values bands differently
#                                                              -> SELF_SCORED_BRICKS_BAND_SENSITIVE
# Flag only: the row is scored on its own bricks as given. No species-table row has the key.
BRICK_SCORER_VALUES = ("external", "self", "unstated")


def _check_brick_scorer(bs, bricks):
    """Validate a brick_scorer value; return None for an unstated whole record,
    else (by, internal_only or None) with integer brick numbers."""
    if isinstance(bs, str) and bs == "unstated":
        return None
    if not isinstance(bs, dict) or "by" not in bs or not set(bs) <= {"by", "internal_only"}:
        raise ValueError("brick_scorer must be 'unstated' or {'by': 'external' | 'self' | 'unstated', "
                         f"'internal_only': {{brick number: value}} (optional)}}, got {bs!r}")
    by = bs["by"]
    if not isinstance(by, str) or by not in BRICK_SCORER_VALUES:
        raise ValueError(f"brick_scorer by must be one of {BRICK_SCORER_VALUES}, got {by!r}")
    if "internal_only" not in bs:
        return by, None
    items = bs["internal_only"]
    if not isinstance(items, dict):
        raise ValueError(f"brick_scorer internal_only must be a mapping of brick numbers to values, got {items!r}")
    out = {}
    for k, v in items.items():
        if not isinstance(k, str) or k not in [str(i) for i in range(1, 21)]:
            raise ValueError(f"brick_scorer internal_only brick must be text '1' to '20', got {k!r}")
        n = int(k)
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not 0.0 <= float(v) <= 1.0:
            raise ValueError(f"brick_scorer internal_only brick {n} must be a finite number in 0..1, got {v!r}")
        if float(v) > float(bricks[n - 1]):
            raise ValueError(f"brick_scorer internal_only brick {n}: externally supported value {v} is above "
                             f"the row's value {bricks[n - 1]}")
        out[n] = float(v)
    return by, out


def _brick_scorer_alternatives(internal, kw):
    primary = list(kw["bricks"])
    for n, v in internal.items():
        primary[n - 1] = v
    alt = dict(kw, bricks=primary)
    rb = kw.get("bricks_rater_b")
    if rb is not None:
        second = list(rb)
        for n, v in internal.items():
            second[n - 1] = min(float(second[n - 1]), v)
        alt["bricks_rater_b"] = second
    return alt


def check_brick_scorer(bs, bricks, result, alt_result=None) -> Tuple[List[str], List[str]]:
    """P82: return (flags, notes) on who scored the bricks and what the self-score rested on."""
    if bs is None:
        return [], []
    c = _check_brick_scorer(bs, bricks)
    if c is None or c[0] == "unstated":
        return [], ["3.6 P82: who scored the bricks is unstated; when an AI scores itself, the README's "
                    "AI Self-Scoring Rule allows only externally verifiable evidence."]
    by, internal = c
    if by == "external":
        if internal:
            listed = ", ".join(str(n) for n in sorted(internal))
            return [], [f"3.6 P82: bricks scored by an outside rater, who listed internal claims for bricks {listed}; "
                        "the README's AI Self-Scoring Rule applies to a system scoring itself."]
        return [], ["3.6 P82: bricks scored by an outside rater."]
    if internal is None:
        return ["SELF_SCORED_BRICKS_UNVERIFIED"], [
            "3.6 P82: the system scored its own bricks and the record does not say whether every brick rests on "
            "externally verifiable evidence (README: AI Self-Scoring Rule)."]
    raised = [n for n in sorted(internal) if float(bricks[n - 1]) > internal[n]]
    if not raised:
        return [], ["3.6 P82: self-scored bricks; every recorded brick value is externally supported."]
    if alt_result is None:
        raise ValueError("check_brick_scorer needs alt_result for self-scored internal brick credit")
    per = ", ".join(f"{n}: {float(bricks[n - 1]):g} -> {internal[n]:g}" for n in raised)
    flags = ["SELF_SCORED_INTERNAL_BRICKS"]
    notes = [f"3.6 P82: self-scored bricks include credit from internal claims (brick {per}); "
             f"as recorded {result.band} {result.pct_35}%, on externally supported values only "
             f"{alt_result.band} {alt_result.pct_35}%. The README's AI Self-Scoring Rule gives no credit "
             "for internal claims."]
    if alt_result.band != result.band:
        flags.append("SELF_SCORED_BRICKS_BAND_SENSITIVE")
        notes.append(f"3.6 P82: without the internal-claim credit the band would be {alt_result.band}, "
                     f"not {result.band}.")
    return flags, notes


# ---------------------------------------------------------------------------
# P83: The README's Paradox Rule (self-distinction) is not recorded or checked
# ---------------------------------------------------------------------------
# Optional row key "self_distinction": "unstated" or
#   {"outcome": "maintained" | "failed" | "unstated",
#    "basis": "behavioral" | "verbal" | "internal" | "unstated"}   (basis optional)
#   failed, and the row is PATIENT or COIN                     -> SELF_DISTINCTION_FAILED
#   maintained on verbal, internal or unstated evidence only,
#   and the row is PATIENT or COIN                             -> SELF_DISTINCTION_UNSUPPORTED
# Flag only. No species-table row has the key.
SELF_DISTINCTION_OUTCOMES = ("maintained", "failed", "unstated")
SELF_DISTINCTION_BASES = ("behavioral", "verbal", "internal", "unstated")


def check_self_distinction(sd, result) -> Tuple[List[str], List[str]]:
    """P83: return (flags, notes) on whether the system distinguished itself from its representations."""
    if sd is None:
        return [], []
    if isinstance(sd, str) and sd == "unstated":
        return [], ["3.6 P83: self-distinction is unstated (README: Paradox Rule, \"I am not that\")."]
    if not isinstance(sd, dict) or "outcome" not in sd or not set(sd) <= {"outcome", "basis"}:
        raise ValueError("self_distinction must be 'unstated' or {'outcome': 'maintained' | 'failed' | 'unstated', "
                         f"'basis': 'behavioral' | 'verbal' | 'internal' | 'unstated' (optional)}}, got {sd!r}")
    outcome = sd["outcome"]
    basis = sd.get("basis", "unstated")
    if not isinstance(outcome, str) or outcome not in SELF_DISTINCTION_OUTCOMES:
        raise ValueError(f"self_distinction outcome must be one of {SELF_DISTINCTION_OUTCOMES}, got {outcome!r}")
    if not isinstance(basis, str) or basis not in SELF_DISTINCTION_BASES:
        raise ValueError(f"self_distinction basis must be one of {SELF_DISTINCTION_BASES}, got {basis!r}")
    band = result.band
    if outcome == "unstated":
        if basis != "unstated":
            raise ValueError("self_distinction basis is given but outcome is 'unstated'")
        return [], ["3.6 P83: self-distinction is unstated (README: Paradox Rule, \"I am not that\")."]
    if outcome == "failed":
        note = (f"3.6 P83: the record says the system did not maintain the \"I am not that\" self-distinction "
                f"(basis: {basis}); the README's Paradox Rule calls this necessary for true identity. "
                f"Band as scored: {band} (unchanged).")
        return (["SELF_DISTINCTION_FAILED"] if band in ("PATIENT", "COIN") else []), [note]
    if basis == "behavioral":
        return [], [f"3.6 P83: self-distinction maintained on recorded behavioural evidence; band as scored: {band}."]
    note = (f"3.6 P83: self-distinction is recorded as maintained, but the basis is {basis}; "
            f"no behavioural evidence is recorded that the system separates itself from a representation of itself. "
            f"Band as scored: {band} (unchanged).")
    return (["SELF_DISTINCTION_UNSUPPORTED"] if band in ("PATIENT", "COIN") else []), [note]


# ---------------------------------------------------------------------------
# P57: Brick 1 (persistent embodied form) and the costable_self gate are never cross-checked
# ---------------------------------------------------------------------------
# Optional row key "costable_basis": what the costable self is made of:
#   "body"      - a persistent physical body (should agree with a high Brick 1)
#   "substrate" - a non-bodily costable substrate (compute, hardware, a colony's nest, ...)
#   "other"     - something else, described elsewhere in the row
#   "unstated"  - same as leaving the key out
# costable_self true with Brick 1 < FORM_GATE_LOW and basis not substrate/other:
#   COSTABLE_SELF_WITHOUT_FORM. costable_self false with Brick 1 >= FORM_GATE_HIGH:
#   FORM_WITHOUT_COSTABLE_SELF. Either way, when the row scored with costable_self
#   flipped gives another band: FORM_GATE_BAND_SENSITIVE. Flag only: the band does not change.
COSTABLE_BASES = ("body", "substrate", "other", "unstated")
FORM_GATE_LOW = 0.25
FORM_GATE_HIGH = 0.75


def check_form_gate(basis, costable_self, bricks, result, flipped_result=None) -> Tuple[List[str], List[str]]:
    """P57: return (flags, notes) when Brick 1 and costable_self disagree.

    `flipped_result` is the row scored with costable_self inverted."""
    if basis is not None and basis not in COSTABLE_BASES:
        raise ValueError(f"costable_basis must be one of {COSTABLE_BASES}, got {basis!r}")
    if basis in ("body", "substrate", "other") and not costable_self:
        raise ValueError(f"costable_basis {basis!r} needs costable_self true")
    b1 = float(bricks[0])
    flags: List[str] = []
    if costable_self and b1 < FORM_GATE_LOW:
        if basis in ("substrate", "other"):
            return [], [f"3.6 P57: Brick 1 (persistent embodied form) is {b1:g}, and the costable self is "
                        f"declared as {basis}, not a body."]
        flags.append("COSTABLE_SELF_WITHOUT_FORM")
        what = "a body" if basis == "body" else "nothing stated"
        note = (f"3.6 P57: costable_self is true (costable_basis: {what}), but Brick 1 (persistent embodied form) "
                f"is graded {b1:g}: the row says the self can be costed while grading it as having almost no "
                f"persistent form to cost. State costable_basis 'substrate' or 'other' if the cost falls on something else.")
    elif not costable_self and b1 >= FORM_GATE_HIGH:
        flags.append("FORM_WITHOUT_COSTABLE_SELF")
        note = (f"3.6 P57: Brick 1 (persistent embodied form) is graded {b1:g}, yet costable_self is false, so the "
                f"row is scored on the no-body path (PATIENT impossible).")
    else:
        return [], []
    if flipped_result is not None and flipped_result.band != result.band:
        flags.append("FORM_GATE_BAND_SENSITIVE")
        note += (f" With costable_self {'false' if costable_self else 'true'} this row would be "
                 f"{flipped_result.band}, not {result.band}.")
    return flags, [note]


# ---------------------------------------------------------------------------
# P58: only Dog Test Rule 4 is checked; Rules 1, 2, 3, 5 and the care period are never recorded
# ---------------------------------------------------------------------------
# Optional row key "dog_test" (a post-loss series is a Dog Test result):
#   {"trial": "mvv" | "confirmatory" | "other" | "unstated",
#    "care_months": months of pre-loss care before the loss (number >= 0),
#    "rules": {"1": true/false/null, "2": ..., "3": ..., "5": ...}}
# Rule 4 is computed from the residue series and may not be typed in. dog_test_protocol.md
# says a broken Rule 1 "zeros the execution window" and a broken Rule 5 "zeros the trial";
# Rules 2 and 3 are "immutable" pass conditions. In 3.5 none of this is an input.
#   DOG_TEST_UNRECORDED          post-loss row with no record, trial unstated, care_months missing,
#                                or any of rules 1/2/3/5 missing or null
#   DOG_TEST_RULE_BROKEN         any of rules 1/2/3/5 recorded false
#   DOG_TEST_CARE_SHORT          care_months below the trial minimum (MVV 3 months, confirmatory 15 years)
#   DOG_TEST_VOID_BAND_SENSITIVE any of the above, and the row scored with the post-loss series
#                                discarded (trial void) lands in another band
# Flag only: the band does not change.
DOG_TEST_TRIALS = ("mvv", "confirmatory", "other", "unstated")
DOG_TEST_RULES = ("1", "2", "3", "5")
DOG_TEST_KEYS = ("trial", "care_months", "rules")
DOG_TEST_MIN_CARE_MONTHS = {"mvv": 3.0, "confirmatory": 180.0}


def _check_dog_test(dt):
    if not isinstance(dt, dict):
        raise ValueError("dog_test must be an object with keys trial, care_months, rules")
    extra = set(dt) - set(DOG_TEST_KEYS)
    if extra:
        raise ValueError(f"dog_test has unknown keys {sorted(extra)}; allowed {DOG_TEST_KEYS}")
    trial = dt.get("trial", "unstated")
    if trial not in DOG_TEST_TRIALS:
        raise ValueError(f"dog_test trial must be one of {DOG_TEST_TRIALS}, got {trial!r}")
    cm = dt.get("care_months")
    if cm is not None and (isinstance(cm, bool) or not isinstance(cm, (int, float))
                           or not math.isfinite(cm) or cm < 0):
        raise ValueError(f"dog_test care_months must be a number >= 0, got {cm!r}")
    rules = dt.get("rules", {})
    if not isinstance(rules, dict):
        raise ValueError("dog_test rules must be an object keyed '1', '2', '3', '5'")
    for k, v in rules.items():
        if str(k) == "4":
            raise ValueError("dog_test rules: Rule 4 is computed from the residue series, not typed in")
        if str(k) not in DOG_TEST_RULES:
            raise ValueError(f"dog_test rules keys must be among {DOG_TEST_RULES}, got {k!r}")
        if v is not None and not isinstance(v, bool):
            raise ValueError(f"dog_test rule {k} must be true, false or null, got {v!r}")
    rules = {str(k): v for k, v in rules.items()}
    return trial, cm, rules


def check_dog_test(dt, context, result, void_result=None) -> Tuple[List[str], List[str]]:
    """P58: return (flags, notes) for the Dog Test rules the scorer cannot see.

    `void_result` is the row scored with the post-loss series discarded (trial void)."""
    if dt is None and context != "post_loss":
        return [], []
    if dt is not None:
        trial, cm, rules = _check_dog_test(dt)
    else:
        trial, cm, rules = "unstated", None, {}
    if context != "post_loss":
        return [], [f"3.6 P58: dog_test recorded, but residue_context is {context!r}; the Dog Test rules "
                    f"apply to a post-loss series, so the record is not checked against this row."]
    flags: List[str] = []
    parts: List[str] = []
    missing = [k for k in DOG_TEST_RULES if rules.get(k) is None]
    if dt is None or trial == "unstated" or cm is None or missing:
        flags.append("DOG_TEST_UNRECORDED")
        what = []
        if dt is None:
            what.append("no dog_test record")
        else:
            if trial == "unstated":
                what.append("trial type unstated")
            if cm is None:
                what.append("care period unstated")
            if missing:
                what.append("rules " + ", ".join(missing) + " not recorded")
        parts.append("only Rule 4 (post-loss residue) is checked; " + "; ".join(what))
    broken = [k for k in DOG_TEST_RULES if rules.get(k) is False]
    if broken:
        flags.append("DOG_TEST_RULE_BROKEN")
        parts.append("rule(s) " + ", ".join(broken) + " recorded as broken (the protocol voids the trial)")
    need = DOG_TEST_MIN_CARE_MONTHS.get(trial)
    if need is not None and cm is not None and cm < need:
        flags.append("DOG_TEST_CARE_SHORT")
        parts.append(f"care period {cm:g} months < {need:g} months required for a {trial} trial")
    if not flags:
        return [], [f"3.6 P58: Dog Test record complete ({trial}, {cm:g} months of care, rules 1, 2, 3, 5 kept)."]
    note = "3.6 P58: " + "; ".join(parts) + "."
    if void_result is not None and void_result.band != result.band:
        flags.append("DOG_TEST_VOID_BAND_SENSITIVE")
        note += f" If the trial is void and its post-loss series discarded, this row would be {void_result.band}, not {result.band}."
    return flags, [note]


# ---------------------------------------------------------------------------
# P59: a two-band intended label (COIN/PATIENT, EMPTY/COIN) cannot fail the self-check
# on the measurement that decides between its two bands
# ---------------------------------------------------------------------------
# The species-table self-check counts a row as a match when its band is any band named in
# intended_band ("COIN/PATIENT" passes COIN or PATIENT). With three bands, a two-band label
# only excludes one, and for some rows that one band is out of reach of every residue
# reading (or of any input at all). Optional row key "intended_band_primary": the single
# band from the label the author expects on the row's current data (the other band is the
# pre-registered alternative). Flags (multi-band labels only; legacy rows skipped):
#   INTENDED_BAND_MULTI          info: the label names more than one band
#   INTENDED_BAND_NO_PRIMARY     no intended_band_primary recorded for a multi-band label
#   INTENDED_BAND_PRIMARY_MISS   the row's band is in the label but is not the primary
#   INTENDED_BAND_RESIDUE_PROOF  no residue reading (delta_0 0..1 on the row's own sample
#                                times and lambda, or no series) gives a band outside the
#                                label: the residue measurement cannot make the row miss
#   INTENDED_BAND_ALL            the label names all three bands, so it can never miss
#   INTENDED_BAND_INVALID        the label names something other than EMPTY / COIN / PATIENT
# Flag only: the band does not change.
INTENDED_BANDS = ("EMPTY", "COIN", "PATIENT")
INTENDED_SWEEP_D0 = tuple(i / 20 for i in range(21))
INTENDED_SWEEP_LAMBDA = 0.6
INTENDED_SWEEP_HOURS = (0, 1, 2, 4, 8, 24)


def intended_parts(label) -> List[str]:
    return [p.strip() for p in str(label).split("/") if p.strip()]


def check_intended_band(label, primary, assertion, result, sweep_bands=None) -> Tuple[List[str], List[str]]:
    """P59: return (flags, notes) for a row's intended_band label.

    `sweep_bands` is the set of bands the row reaches over the residue sweep."""
    if label is None or assertion == "legacy":
        if primary is not None:
            raise ValueError("intended_band_primary needs a non-legacy intended_band")
        return [], []
    parts = intended_parts(label)
    bad = [p for p in parts if p not in INTENDED_BANDS]
    if bad:
        if primary is not None:
            raise ValueError(f"intended_band_primary needs a valid intended_band, got {label!r}")
        return ["INTENDED_BAND_INVALID"], [f"3.6 P59: intended_band {label!r} names {bad}, not one of {INTENDED_BANDS}; "
                                          f"the self-check can never match it."]
    if primary is not None and primary not in parts:
        raise ValueError(f"intended_band_primary must be one of the label's bands {parts}, got {primary!r}")
    if len(set(parts)) <= 1:
        return [], []
    flags = ["INTENDED_BAND_MULTI"]
    excluded = [b for b in INTENDED_BANDS if b not in parts]
    if not excluded:
        flags.append("INTENDED_BAND_ALL")
        return flags, [f"3.6 P59: intended_band {label} names every band, so the self-check passes whatever the scorer says."]
    note = (f"3.6 P59: intended_band {label} passes the self-check as {' or '.join(parts)}; only "
            f"{' or '.join(excluded)} counts as a miss.")
    if primary is None:
        flags.append("INTENDED_BAND_NO_PRIMARY")
        note += " No intended_band_primary is recorded, so nothing says which of the two bands was expected."
    elif result.band != primary:
        flags.append("INTENDED_BAND_PRIMARY_MISS")
        note += f" The recorded primary is {primary}, but the row scores {result.band}: a hidden miss."
    else:
        note += f" The recorded primary {primary} matches."
    if sweep_bands is not None and not (set(sweep_bands) & set(excluded)):
        flags.append("INTENDED_BAND_RESIDUE_PROOF")
        note += (f" No residue reading (delta_0 0 to 1, or no series) moves this row to {' or '.join(excluded)}: "
                 f"it reaches only {', '.join(b for b in INTENDED_BANDS if b in sweep_bands)}, so the residue "
                 f"measurement cannot make it miss.")
    return flags, [note]


def intended_residue_sweep(kw, residue) -> set:
    """Bands a row reaches when only its residue is varied (delta_0 0..1 on its own times/lambda, or none)."""
    series = kw.get("residue_series")
    hours = tuple(float(t) for t, _ in series) if series else (
        INTENDED_SWEEP_HOURS + ((48, 72) if kw.get("residue_context") == "post_loss" else ()))
    lam = (residue or {}).get("lambda_per_hour") or INTENDED_SWEEP_LAMBDA
    base = dict(kw, residue_clock=None, residue_control_series=None, residue_event=None, residue_time_unit=None)
    bands = {score(**dict(base, residue_series=None)).band}
    for d0 in INTENDED_SWEEP_D0:
        s = pif35.residue_series_from_curve(d0, lam, hours) if d0 > 0 else [[h, 0.0] for h in hours]
        bands.add(score(**dict(base, residue_series=s)).band)
    return bands


def self_check_summary(rows) -> dict:
    """P59: the species-table self-check split by label type (single-band vs multi-band)."""
    out = {"rows": 0, "legacy": 0, "single_band": 0, "single_band_match": 0, "multi_band": 0,
           "multi_band_match": 0, "multi_band_no_primary": 0, "multi_band_primary_match": 0,
           "residue_proof": 0}
    for row in rows:
        out["rows"] += 1
        if row.get("band_assertion") == "legacy":
            out["legacy"] += 1
            continue
        r = score_row(row)
        parts = intended_parts(row.get("intended_band", ""))
        hit = r.band in parts
        if len(set(parts)) <= 1:
            out["single_band"] += 1
            out["single_band_match"] += hit
            continue
        out["multi_band"] += 1
        out["multi_band_match"] += hit
        prim = row.get("intended_band_primary")
        if prim is None:
            out["multi_band_no_primary"] += 1
        elif r.band == prim:
            out["multi_band_primary_match"] += 1
        out["residue_proof"] += "INTENDED_BAND_RESIDUE_PROOF" in r.flags_36
    return out


def score_row(row: dict) -> PIF36Result:
    """Score one species-table row. Optional 3.6 row keys: residue_probe, free_copy,
    free_reset, bricks_rater_b (20 values), retest_due (ISO date), measured_on (P22),
    residue_noise_floor (P23, P34), trial_log (P28), residue_time_unit / residue_clock (P29),
    residue_control_series (P31), residue_event (P32), interrupt_dose (P41),
    residue_scale (P42), prior_interrupt (P43), residue_transform (P44),
    continuity_drop (P45), aggregation (P46), self_recognition (P47), interrupt_window (P49), cost_measure (P51),
    residue_activity (P52), brick_resolution (P53), brick_numbering (P54), cost_pair (P55), cost_basis (P56), costable_basis (P57),
    dog_test (P58), intended_band_primary (P59), rater_record (P60), cost_window (P63), time_scale (P64),
    residue_sampling (P65), residue_specificity (P66), cost_capacity (P67), cost_attribution (P68),
    cost_trials (P69), residue_measure (P70), grading_state (P71), residue_baseline (P72), residue_time_origin (P73), cost_noise_floor (P74), residue_direction (P75), residue_rebound (P76), residue_reading_window (P77), residue_reading_trials (P78), residue_baseline_drift (P79), residue_resolution (P80), residue_ceiling (P81), brick_scorer (P82), self_distinction (P83). P50 reads the existing
    interrupt_evidence key on the costable-self path (flag only).
    Optional opt-in key conditional_target_specificity (P98): if its data is missing,
    the gate reports insufficient evidence and caps PATIENT at COIN only when this key is present."""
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
        residue_time_unit=row.get("residue_time_unit"),
        residue_clock=row.get("residue_clock"),
        residue_control_series=row.get("residue_control_series"),
        residue_event=row.get("residue_event"),
    )
    r = score(**kw)
    if row_is_provisional(row):
        r.flags_36.append("PROVISIONAL_DATA")
        r.flags.append("PROVISIONAL_DATA")
    role = row.get("row_role")
    if role is not None and role not in ROW_ROLES:
        raise ValueError(f"row_role must be one of {ROW_ROLES}, got {role!r}")
    r.row_role = role
    ev = row.get("evidence_class")
    if ev is not None:
        for k, v in ev.items():
            if v not in EVIDENCE_CLASSES:
                raise ValueError(f"evidence_class[{k!r}] must be one of {EVIDENCE_CLASSES}, got {v!r}")
        present = [ev[k] for k in EVIDENCE_KEYS if k in ev]
        expected = min(present, key=EVIDENCE_CLASSES.index) if present else None
        if "overall" in ev and expected is not None and ev["overall"] != expected:
            raise ValueError(f"evidence_class overall must be the weakest input class ({expected}), got {ev['overall']!r}")
    r.evidence_class = ev
    bflags, bnotes = check_binding(row.get("measured_on"))
    r.flags_36.extend(bflags)
    r.flags.extend(bflags)
    r.notes.extend(bnotes)
    nflags, nnotes = check_noise_floor((r.residue or {}).get("delta_0"), row.get("residue_noise_floor"))
    r.flags_36.extend(nflags)
    r.flags.extend(nflags)
    r.notes.extend(nnotes)
    rflags, rnotes = check_rule4_noise(r.residue, row.get("residue_noise_floor"))
    r.flags_36.extend(rflags)
    r.flags.extend(rflags)
    r.notes.extend(rnotes)
    tflags, tnotes = check_trial_log(row.get("trial_log"))
    r.flags_36.extend(tflags)
    r.flags.extend(tflags)
    r.notes.extend(tnotes)
    dflags, dnotes = check_interrupt_dose(row.get("interrupt_dose"))
    r.flags_36.extend(dflags)
    r.flags.extend(dflags)
    r.notes.extend(dnotes)
    sflags, snotes = check_residue_scale(row.get("residue_scale"), row.get("residue_series"))
    r.flags_36.extend(sflags)
    r.flags.extend(sflags)
    r.notes.extend(snotes)
    pflags, pnotes = check_prior_interrupt(row.get("prior_interrupt"), r.residue)
    r.flags_36.extend(pflags)
    r.flags.extend(pflags)
    r.notes.extend(pnotes)
    xflags, xnotes = check_residue_transform(row.get("residue_transform"), r.residue)
    r.flags_36.extend(xflags)
    r.flags.extend(xflags)
    r.notes.extend(xnotes)
    drop = row.get("continuity_drop")
    protected = None
    if isinstance(drop, dict) and drop.get("reason") in CONTINUITY_SACRIFICE_REASONS and not row["protects_continuity"]:
        protected = score(**dict(kw, protects_continuity=True))
    cflags, cnotes = check_continuity_drop(drop, row["protects_continuity"], r, protected)
    r.flags_36.extend(cflags)
    r.flags.extend(cflags)
    r.notes.extend(cnotes)
    agg = row.get("aggregation")
    subject_results = None
    if isinstance(agg, dict) and agg.get("unit") == "group" and isinstance(agg.get("subject_series"), (list, tuple)):
        subject_results = [score(**dict(kw, residue_series=ser)) for ser in agg["subject_series"]]
    gflags, gnotes = check_aggregation(agg, r, subject_results)
    r.flags_36.extend(gflags)
    r.flags.extend(gflags)
    r.notes.extend(gnotes)
    sr = row.get("self_recognition")
    full = None
    if isinstance(sr, dict) and sr.get("test_modality", "unstated") not in ("unstated", sr.get("primary_modality", "unstated")) \
            and sr.get("primary_modality", "unstated") != "unstated":
        bricks_full = list(kw["bricks"])
        bricks_full[MIRROR_BRICK_INDEX] = 1.0
        extra = {}
        if kw.get("bricks_rater_b") is not None:
            extra["bricks_rater_b"] = list(kw["bricks_rater_b"])
            extra["bricks_rater_b"][MIRROR_BRICK_INDEX] = 1.0
        full = score(**dict(kw, bricks=bricks_full, **extra))
    mflags, mnotes = check_self_recognition(sr, kw["bricks"], r, full)
    r.flags_36.extend(mflags)
    r.flags.extend(mflags)
    r.notes.extend(mnotes)
    win = row.get("interrupt_window")
    post_end = None
    end = win.get("end") if isinstance(win, dict) else None
    if isinstance(end, (int, float)) and not isinstance(end, bool) and math.isfinite(end) and end >= 0 \
            and kw["residue_context"] == "interrupt" and kw["residue_series"]:
        after = [[float(t) - end, y] for t, y in kw["residue_series"] if float(t) >= end]
        if len(after) >= pif35.MIN_SAMPLES and any(float(t) < end for t, _ in kw["residue_series"]):
            post_end = score(**dict(kw, residue_series=after, residue_clock=None,
                                    residue_control_series=None, residue_event=None))
    wflags, wnotes = check_interrupt_window(win, kw["residue_series"], kw["residue_context"], r, post_end)
    r.flags_36.extend(wflags)
    r.flags.extend(wflags)
    r.notes.extend(wnotes)
    eflags, enotes = check_costable_interrupt_evidence("interrupt_evidence" in row, row.get("interrupt_evidence"),
                                                       row["costable_self"], r)
    r.flags_36.extend(eflags)
    r.flags.extend(eflags)
    r.notes.extend(enotes)
    cm = row.get("cost_measure")
    low = None
    if isinstance(cm, dict) and isinstance(cm.get("ratios"), dict) and len(cm["ratios"]) > 1:
        vals = [v for v in cm["ratios"].values()
                if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) and v >= 0]
        if len(vals) == len(cm["ratios"]) and min(vals) != kw["cost_ratio"]:
            low = score(**dict(kw, cost_ratio=float(min(vals))))
    kflags, knotes = check_cost_measure(cm, kw["cost_ratio"], r, low)
    r.flags_36.extend(kflags)
    r.flags.extend(kflags)
    r.notes.extend(knotes)
    act = row.get("residue_activity")
    act_res = None
    if isinstance(act, dict) and kw["residue_series"] and isinstance(act.get("counts"), list) \
            and len(act["counts"]) == len(kw["residue_series"]) - 1 \
            and all(isinstance(c, (int, float)) and not isinstance(c, bool) and math.isfinite(c) and c >= 0
                    for c in act["counts"]) and sum(act["counts"]) > 0:
        act_res = score(**dict(kw, residue_series=activity_time_series(kw["residue_series"], act["counts"]),
                               residue_clock=None, residue_control_series=None, residue_event=None))
    aflags, anotes = check_residue_activity(act, kw["residue_series"], r, act_res)
    r.flags_36.extend(aflags)
    r.flags.extend(aflags)
    r.notes.extend(anotes)
    bres = row.get("brick_resolution")
    g_res = lo_res = hi_res = None
    if bres is not None and bres != "unstated":
        step = _check_step(bres)
        rb = kw["bricks_rater_b"]

        def _alt(f):
            return score(**dict(kw, bricks=f(kw["bricks"]), bricks_rater_b=f(rb) if rb else rb))
        if brick_off_grid(kw["bricks"], step) or (rb and brick_off_grid(rb, step)):
            g_res = _alt(lambda b: bricks_on_grid(b, step))
        lo_res = _alt(lambda b: bricks_shifted(b, -step / 2))
        hi_res = _alt(lambda b: bricks_shifted(b, step / 2))
    gflags, gnotes = check_brick_resolution(bres, kw["bricks"], r, g_res, lo_res, hi_res)
    r.flags_36.extend(gflags)
    r.flags.extend(gflags)
    r.notes.extend(gnotes)
    bnum = row.get("brick_numbering")
    num_res = None
    if bnum in ("v1.x", "unstated"):
        rb = kw["bricks_rater_b"]
        num_res = score(**dict(kw, bricks=renumber_v1_to_v2(kw["bricks"]),
                               bricks_rater_b=renumber_v1_to_v2(rb) if rb else rb))
    uflags, unotes = check_brick_numbering(bnum, r, num_res)
    r.flags_36.extend(uflags)
    r.flags.extend(uflags)
    r.notes.extend(unotes)
    cpair = row.get("cost_pair")
    flip = None
    cr = kw["cost_ratio"]
    if cpair is not None:
        w, wo = _check_cost_pair(cpair)
        if abs(cr - wo / w) <= COST_PAIR_REL_TOL * (wo / w) and abs(cr - w / wo) > COST_PAIR_REL_TOL * (w / wo):
            flip = score(**dict(kw, cost_ratio=w / wo))
    elif 0 < cr < COST_BELOW_ONE_MAX:
        flip = score(**dict(kw, cost_ratio=1.0 / cr))
    dflags2, dnotes2 = check_cost_direction(cpair, cr, r, flip)
    r.flags_36.extend(dflags2)
    r.flags.extend(dflags2)
    r.notes.extend(dnotes2)
    basis = row.get("cost_basis")
    free = None
    if not kw["protects_continuity"] and float(cr) > pif35.COST_RATIO_FLAT and basis != "chosen":
        free = score(**dict(kw, cost_ratio=1.0))
    pflags, pnotes = check_non_protector_cost(basis, kw["protects_continuity"], cr, r, free)
    r.flags_36.extend(pflags)
    r.flags.extend(pflags)
    r.notes.extend(pnotes)
    cwin = row.get("cost_window")
    rate_res = event_res = dbl_res = None
    if cwin is not None:
        w_rate, w_event, w_dbl = cost_window_ratios(cr, cwin)
        if w_rate is not None:
            rate_res = score(**dict(kw, cost_ratio=w_rate))
        if w_event is not None:
            event_res = score(**dict(kw, cost_ratio=w_event))
        if w_dbl is not None:
            dbl_res = score(**dict(kw, cost_ratio=w_dbl))
    wflags2, wnotes2 = check_cost_window(cwin, cr, r, rate_res, event_res, dbl_res)
    r.flags_36.extend(wflags2)
    r.flags.extend(wflags2)
    r.notes.extend(wnotes2)
    tsc = row.get("time_scale")
    ts_res = None
    if tsc is not None and time_scale_applies(tsc, kw["residue_series"]):
        ts_res = score(**dict(kw, residue_series=time_scaled_series(kw["residue_series"], tsc["pace"]),
                              residue_clock=None, residue_control_series=None, residue_event=None))
    sflags, snotes = check_time_scale(tsc, kw["residue_series"], kw["residue_context"], r, ts_res)
    r.flags_36.extend(sflags)
    r.flags.extend(sflags)
    r.notes.extend(snotes)
    pflags, pnotes = check_residue_sampling(row.get("residue_sampling"), kw["residue_series"], r)
    r.flags_36.extend(pflags)
    r.flags.extend(pflags)
    r.notes.extend(pnotes)
    rspec = row.get("residue_specificity")
    spec_res = None
    if isinstance(rspec, dict):
        off = _check_residue_specificity(rspec, kw["residue_series"])
        spec_res = score(**dict(kw, residue_series=specific_residue_series(kw["residue_series"], off),
                                residue_clock=None, residue_control_series=None, residue_event=None))
    xflags, xnotes = check_residue_specificity(rspec, kw["residue_series"], r, spec_res)
    r.flags_36.extend(xflags)
    r.flags.extend(xflags)
    r.notes.extend(xnotes)
    ccap = row.get("cost_capacity")
    ceil_res = full_res = forg_res = None
    if ccap is not None:
        crat = cost_capacity_ratios(kw["cost_ratio"], ccap)
        if crat and crat["ceiling"] < pif35.COST_RATIO_FULL:
            ceil_res = score(**dict(kw, cost_ratio=crat["ceiling"]))
            full_res = score(**dict(kw, cost_ratio=pif35.COST_RATIO_FULL))
        if crat and crat["forgone"] is not None:
            forg_res = score(**dict(kw, cost_ratio=crat["forgone"]))
    kflags, knotes = check_cost_capacity(ccap, kw["cost_ratio"], r, ceil_res, full_res, forg_res)
    r.flags_36.extend(kflags)
    r.flags.extend(kflags)
    r.notes.extend(knotes)
    catt = row.get("cost_attribution")
    att_res = None
    if catt is not None:
        a_ratio = attributed_cost_ratio(kw["cost_ratio"], catt)
        if a_ratio is not None:
            att_res = score(**dict(kw, cost_ratio=a_ratio))
    aflags, anotes = check_cost_attribution(catt, kw["cost_ratio"], r, att_res)
    r.flags_36.extend(aflags)
    r.flags.extend(aflags)
    r.notes.extend(anotes)
    ctr = row.get("cost_trials")
    tr_res = None
    if ctr is not None:
        tc = _check_cost_trials(ctr, kw["cost_ratio"])
        if tc is not None and len(tc[0]) > 1:
            tr_res = [score(**dict(kw, cost_ratio=x)) for x in tc[0]]
    trflags, trnotes = check_cost_trials(ctr, kw["cost_ratio"], r, tr_res)
    r.flags_36.extend(trflags)
    r.flags.extend(trflags)
    r.notes.extend(trnotes)
    rmeas = row.get("residue_measure")
    ch_res = None
    if rmeas is not None:
        mc = _check_residue_measure(rmeas, kw["residue_series"])
        if mc is not None and len(mc[1]) > 1:
            ch_res = {n: r if n == mc[0] else score(**dict(kw, residue_series=ser, residue_clock=None,
                                                           residue_control_series=None, residue_event=None))
                      for n, ser in mc[1].items()}
    mflags, mnotes = check_residue_measure(rmeas, kw["residue_series"], r, ch_res)
    r.flags_36.extend(mflags)
    r.flags.extend(mflags)
    r.notes.extend(mnotes)
    gst = row.get("grading_state")
    gs_res = None
    if gst is not None:
        gc = _check_grading_state(gst)
        if gc is not None and gc[2]:
            gs_res = {n: score(**dict(kw, bricks=b, bricks_rater_b=None)) for n, b in gc[2].items()}
    gflags, gnotes = check_grading_state(gst, r, gs_res)
    r.flags_36.extend(gflags)
    r.flags.extend(gflags)
    r.notes.extend(gnotes)
    rbase = row.get("residue_baseline")
    rb_res = None
    if rbase is not None:
        bc = _check_residue_baseline(rbase, kw["residue_series"])
        if bc is not None:
            rb_res = {}
            if bc[3] is not None:
                rb_res["offset-corrected"] = score(**dict(kw, residue_series=bc[3], residue_clock=None,
                                                         residue_control_series=None, residue_event=None))
            for n, ser in bc[2].items():
                rb_res[n] = score(**dict(kw, residue_series=ser, residue_clock=None,
                                         residue_control_series=None, residue_event=None))
            rb_res = rb_res or None
    bflags, bnotes = check_residue_baseline(rbase, kw["residue_series"], r, rb_res)
    r.flags_36.extend(bflags)
    r.flags.extend(bflags)
    r.notes.extend(bnotes)
    rorig = row.get("residue_time_origin")
    ro_res = None
    if rorig is not None:
        oc = _check_residue_time_origin(rorig, kw["residue_series"])
        if oc is not None and oc[2]:
            # Score alternatives with stable 3.5: retiming puts the first reading after t = 0,
            # which 3.6's own P25 check (RESIDUE_ABOVE_OBSERVED) would block on its own.
            ro_res = {n: pif35.score(kw["bricks"], kw["cost_ratio"], kw["protects_continuity"],
                                     kw["costable_self"], kw["interrupt_evidence"], ser,
                                     kw["residue_context"])
                      for n, ser in oc[2].items()}
    oflags, onotes = check_residue_time_origin(rorig, kw["residue_series"], r, ro_res)
    r.flags_36.extend(oflags)
    r.flags.extend(oflags)
    r.notes.extend(onotes)
    cnoise = row.get("cost_noise_floor")
    cn_res = None
    if cnoise is not None:
        nc = _check_cost_noise(cnoise)
        if nc is not None and nc[0] > 1.0 and float(kw["cost_ratio"]) > pif35.COST_RATIO_FLAT:
            cn_res = score(**dict(kw, cost_ratio=noise_adjusted_cost_ratio(kw["cost_ratio"], nc[0])))
    cnflags, cnnotes = check_cost_noise(cnoise, kw["cost_ratio"], r, cn_res)
    r.flags_36.extend(cnflags)
    r.flags.extend(cnflags)
    r.notes.extend(cnnotes)
    rdir = row.get("residue_direction")
    rd_res = None
    if rdir is not None:
        dc = _check_residue_direction(rdir, kw["residue_series"])
        if dc is not None and (dc[0] is not None or dc[1]):
            rd_res = {}
            if dc[0] is not None:
                rd_res["signed"] = pif35.score(kw["bricks"], kw["cost_ratio"], kw["protects_continuity"],
                                               kw["costable_self"], kw["interrupt_evidence"],
                                               direction_size_series(signed=dc[0]), kw["residue_context"])
            if dc[1]:
                rd_res["probes"] = pif35.score(kw["bricks"], kw["cost_ratio"], kw["protects_continuity"],
                                               kw["costable_self"], kw["interrupt_evidence"],
                                               direction_size_series(probes=dc[1]), kw["residue_context"])
    rdflags, rdnotes = check_residue_direction(rdir, kw["residue_series"], r, rd_res)
    r.flags_36.extend(rdflags)
    r.flags.extend(rdflags)
    r.notes.extend(rdnotes)
    rreb = row.get("residue_rebound")
    rb_res = None
    if rreb is not None:
        rb_signed = _check_residue_rebound(rreb, kw["residue_series"])
        if rb_signed is not None:
            rb_res = pif35.score(kw["bricks"], kw["cost_ratio"], kw["protects_continuity"],
                                 kw["costable_self"], kw["interrupt_evidence"],
                                 [[t, abs(y)] for t, y in rb_signed], kw["residue_context"])
    rbflags, rbnotes = check_residue_rebound(rreb, kw["residue_series"], r, rb_res)
    r.flags_36.extend(rbflags)
    r.flags.extend(rbflags)
    r.notes.extend(rbnotes)
    rwin = row.get("residue_reading_window")
    rw_res = {}
    if rwin is not None:
        rwc = _check_residue_reading_window(rwin, kw["residue_series"])
        if rwc is not None:
            wl, wp, wi = rwc
            if wl is not None and wl > 0 and wp != "instant":
                lam_rec = (r.residue or {}).get("lambda_per_hour")
                if lam_rec and lam_rec > 0 and (r.residue or {}).get("status") not in ("UNKNOWN", "INSUFFICIENT", "NONE"):
                    est = instant_estimate_series(kw["residue_series"], float(lam_rec), wl, wp)
                    for _ in range(5):
                        er = pif35.score(kw["bricks"], kw["cost_ratio"], kw["protects_continuity"],
                                         kw["costable_self"], kw["interrupt_evidence"], est, kw["residue_context"])
                        l2 = (er.residue or {}).get("lambda_per_hour")
                        if not l2 or l2 <= 0:
                            break
                        est2 = instant_estimate_series(kw["residue_series"], float(l2), wl, wp)
                        if est2 == est:
                            break
                        est = est2
                    rw_res["instant estimate"] = pif35.score(kw["bricks"], kw["cost_ratio"], kw["protects_continuity"],
                                                             kw["costable_self"], kw["interrupt_evidence"], est,
                                                             kw["residue_context"])
            if wi is not None:
                rw_res["instant series"] = pif35.score(kw["bricks"], kw["cost_ratio"], kw["protects_continuity"],
                                                       kw["costable_self"], kw["interrupt_evidence"], wi,
                                                       kw["residue_context"])
    rwflags, rwnotes = check_residue_reading_window(rwin, kw["residue_series"], r, rw_res)
    r.flags_36.extend(rwflags)
    r.flags.extend(rwflags)
    r.notes.extend(rwnotes)
    rtri = row.get("residue_reading_trials")
    rt_res = {}
    if rtri is not None:
        rtc = _check_residue_reading_trials(rtri, kw["residue_series"])
        if rtc is not None and rtc[2] is not None and max(rtc[0]) > 1:
            ordered = sorted(kw["residue_series"], key=lambda p: float(p[0]))
            for name, fn in (("mean of trials", lambda t: sum(t) / len(t)), ("median of trials", _median)):
                alt = [[float(p[0]), fn(t)] for p, t in zip(ordered, rtc[2])]
                rt_res[name] = pif35.score(kw["bricks"], kw["cost_ratio"], kw["protects_continuity"],
                                           kw["costable_self"], kw["interrupt_evidence"], alt,
                                           kw["residue_context"])
    rtflags, rtnotes = check_residue_reading_trials(rtri, kw["residue_series"], r, rt_res)
    r.flags_36.extend(rtflags)
    r.flags.extend(rtflags)
    r.notes.extend(rtnotes)
    bdrift = row.get("residue_baseline_drift")
    bd_res = {}
    if bdrift is not None:
        dc = _check_residue_baseline_drift(bdrift, kw["residue_series"])
        if dc is not None:
            if dc[2] is not None:
                bd_res["drift-corrected"] = pif35.score(kw["bricks"], kw["cost_ratio"], kw["protects_continuity"],
                                                        kw["costable_self"], kw["interrupt_evidence"], dc[2],
                                                        kw["residue_context"])
            if dc[3] is not None:
                bd_res["tracked baseline"] = pif35.score(kw["bricks"], kw["cost_ratio"], kw["protects_continuity"],
                                                         kw["costable_self"], kw["interrupt_evidence"], dc[3],
                                                         kw["residue_context"])
    bdflags, bdnotes = check_residue_baseline_drift(bdrift, kw["residue_series"], r, bd_res)
    r.flags_36.extend(bdflags)
    r.flags.extend(bdflags)
    r.notes.extend(bdnotes)
    rres = row.get("residue_resolution")
    rr_res = {}
    if rres is not None:
        rc = _check_residue_resolution(rres, kw["residue_series"])
        if rc is not None and rc[0] is not None:
            for mode, _ in RESIDUE_RESOLUTION_MODES:
                rr_res[mode] = pif35.score(kw["bricks"], kw["cost_ratio"], kw["protects_continuity"],
                                           kw["costable_self"], kw["interrupt_evidence"],
                                           residue_on_steps(kw["residue_series"], rc[0], mode),
                                           kw["residue_context"])
    rrflags, rrnotes = check_residue_resolution(rres, kw["residue_series"], r, rr_res)
    r.flags_36.extend(rrflags)
    r.flags.extend(rrflags)
    r.notes.extend(rrnotes)
    rceil = row.get("residue_ceiling")
    if rceil is not None:
        _check_residue_ceiling(rceil, kw["residue_series"])
    rcflags, rcnotes = check_residue_ceiling(rceil, kw["residue_series"], r)
    r.flags_36.extend(rcflags)
    r.flags.extend(rcflags)
    r.notes.extend(rcnotes)
    cbasis = row.get("costable_basis")
    b1 = float(kw["bricks"][0])
    flipped_cs = None
    if (kw["costable_self"] and b1 < FORM_GATE_LOW and cbasis not in ("substrate", "other")) or             (not kw["costable_self"] and b1 >= FORM_GATE_HIGH):
        flipped_cs = score(**dict(kw, costable_self=not kw["costable_self"]))
    fflags, fnotes = check_form_gate(cbasis, kw["costable_self"], kw["bricks"], r, flipped_cs)
    r.flags_36.extend(fflags)
    r.flags.extend(fflags)
    r.notes.extend(fnotes)
    dt = row.get("dog_test")
    void = None
    if kw["residue_context"] == "post_loss":
        void = score(**dict(kw, residue_series=None, residue_clock=None,
                            residue_control_series=None, residue_event=None))
    tflags2, tnotes2 = check_dog_test(dt, kw["residue_context"], r, void)
    r.flags_36.extend(tflags2)
    r.flags.extend(tflags2)
    r.notes.extend(tnotes2)
    label = row.get("intended_band")
    assertion = row.get("band_assertion")
    sweep = None
    if label is not None and assertion != "legacy" and len(set(intended_parts(label))) > 1:
        sweep = intended_residue_sweep(kw, r.residue)
    iflags, inotes = check_intended_band(label, row.get("intended_band_primary"), assertion, r, sweep)
    r.flags_36.extend(iflags)
    r.flags.extend(iflags)
    r.notes.extend(inotes)
    rrflags, rrnotes = check_rater_record(row.get("rater_record"), row.get("bricks_rater_b") is not None)
    r.flags_36.extend(rrflags)
    r.flags.extend(rrflags)
    r.notes.extend(rrnotes)
    bs = row.get("brick_scorer")
    bs_alt = None
    if bs is not None:
        bc = _check_brick_scorer(bs, kw["bricks"])
        if bc is not None and bc[0] == "self" and bc[1]:
            if any(float(kw["bricks"][n - 1]) > v for n, v in bc[1].items()):
                bs_alt = score(**_brick_scorer_alternatives(bc[1], kw))
    bsflags, bsnotes = check_brick_scorer(bs, kw["bricks"], r, bs_alt)
    r.flags_36.extend(bsflags)
    r.flags.extend(bsflags)
    r.notes.extend(bsnotes)
    sdflags, sdnotes = check_self_distinction(row.get("self_distinction"), r)
    r.flags_36.extend(sdflags)
    r.flags.extend(sdflags)
    r.notes.extend(sdnotes)
    tsflags, tsnotes, tscap = check_target_specificity(row.get("target_specificity"), r)
    r.flags_36.extend(tsflags)
    r.flags.extend(tsflags)
    r.notes.extend(tsnotes)
    if tscap:
        r.band_reasons.append("3.6 P90: PATIENT capped at COIN; the cost or residue is not specific to the target, or the swap/twin test failed.")
        r.band = "COIN"
    if "conditional_target_specificity" in row:
        ctflags, ctnotes, ctcap = check_conditional_target_specificity(row["conditional_target_specificity"], r)
        r.flags_36.extend(ctflags)
        r.flags.extend(ctflags)
        r.notes.extend(ctnotes)
        if ctcap:
            reason = ("insufficient evidence" if "CONDITIONAL_TARGET_SPECIFICITY_INSUFFICIENT_EVIDENCE" in ctflags
                      else "the paid costs, neighbor choice, or history test did not support a chosen bond")
            if "CONDITIONAL_TARGET_SPECIFICITY_INSUFFICIENT_EVIDENCE" in ctflags and "CONDITIONAL_TARGET_SPECIFICITY_FAILED" in ctflags:
                reason = "insufficient evidence, and an available test failed"
            r.band_reasons.append(f"3.6 P98: PATIENT capped at COIN; {reason}.")
            r.band = "COIN"
    return r


# ---------------------------------------------------------------------------
# P90: cost and residue are never checked for being specific to the target
# ---------------------------------------------------------------------------
# A system that spends a lot, or shows a large mark, on every target alike can reach
# PATIENT, because nothing compares the target with a matched stranger. In the Dec 30
# 2026 simulations, raw care spending scored almost all evolved kingdom agents PATIENT
# although none had a partner-specific bond (P94), and crediting raw wear made an
# indiscriminate mortal script PATIENT (P90). The sandbox check kept a PATIENT only if
# partner-minus-stranger care >= 2, the swap scar difference >= 0.25, and the twin
# fraction >= 0.70 (sim06 test thresholds; sim11 and sim12).
# Optional row key "target_specificity": "unstated" or a dict with any of
#   partner_cost, stranger_cost        cost on the target and on a matched stranger (same unit, >= 0)
#   partner_residue, stranger_residue  residue for the target and for a matched stranger (same scale)
#   swap                               "pass" | "fail" | "not_tested"  (partner swap, balanced partners)
#   twins                              "pass" | "fail" | "not_tested"  (twin cross-fostering)
#   twin_fraction                      share of twin pairs in which each twin preferred its own partner, 0..1
# Opt-in gate: only when the key is given with data. If the excess is not target-specific
# (cost excess below TARGET_COST_EXCESS_MIN, residue excess below TARGET_RESIDUE_EXCESS_MIN,
# swap or twins "fail", or twin_fraction below TARGET_TWIN_FRACTION_MIN), PATIENT is capped
# at COIN. COIN and EMPTY never change, and the gate never raises a band.
# Flags:
#   TARGET_SPECIFICITY_FAILED    a provided comparison is not target-specific
#   TARGET_SPECIFICITY_CAPPED    the gate lowered PATIENT to COIN
#   TARGET_SPECIFICITY_NO_SWAP   excess given but no swap or twin result; a script with a fixed
#                                favorite can pass the excess comparison alone
#   TARGET_SPECIFICITY_MISSING   key given but no usable comparison
# Rows without the key are untouched.
TARGET_SPECIFICITY_KEYS = ("partner_cost", "stranger_cost", "partner_residue", "stranger_residue",
                           "swap", "twins", "twin_fraction")
TARGET_COST_EXCESS_MIN = 2.0
TARGET_RESIDUE_EXCESS_MIN = 0.10
TARGET_TWIN_FRACTION_MIN = 0.70
_TS_RESULTS = ("pass", "fail", "not_tested")


def _ts_number(name, v, low=None, high=None):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(float(v)):
        raise ValueError(f"target_specificity['{name}'] must be a finite number, got {v!r}")
    v = float(v)
    if low is not None and v < low:
        raise ValueError(f"target_specificity['{name}'] must be >= {low}, got {v!r}")
    if high is not None and v > high:
        raise ValueError(f"target_specificity['{name}'] must be <= {high}, got {v!r}")
    return v


def _check_target_specificity(ts):
    """Validate target_specificity; return None when absent or "unstated", else a dict of parsed values."""
    if ts is None or ts == "unstated":
        return None
    if not isinstance(ts, dict):
        raise ValueError(f"target_specificity must be \"unstated\" or a dict, got {ts!r}")
    extra = set(ts) - set(TARGET_SPECIFICITY_KEYS)
    if extra:
        raise ValueError(f"target_specificity has unknown keys {sorted(extra)}")
    out = {}
    for a, b, low in (("partner_cost", "stranger_cost", 0.0), ("partner_residue", "stranger_residue", None)):
        if (a in ts) != (b in ts):
            raise ValueError(f"target_specificity needs both '{a}' and '{b}', or neither")
        if a in ts:
            out[a] = _ts_number(a, ts[a], low)
            out[b] = _ts_number(b, ts[b], low)
    for k in ("swap", "twins"):
        if k in ts:
            if ts[k] not in _TS_RESULTS:
                raise ValueError(f"target_specificity['{k}'] must be one of {_TS_RESULTS}, got {ts[k]!r}")
            out[k] = ts[k]
    if "twin_fraction" in ts:
        out["twin_fraction"] = _ts_number("twin_fraction", ts["twin_fraction"], 0.0, 1.0)
    return out


def check_target_specificity(ts, result) -> Tuple[List[str], List[str], bool]:
    """P90: return (flags, notes, cap) for the opt-in target-specific gate."""
    if ts is None:
        return [], [], False
    data = _check_target_specificity(ts)
    if data is None:
        return [], ["3.6 P90: target specificity is unstated; cost and residue are not compared with a matched stranger."], False
    flags: List[str] = []
    notes: List[str] = []
    failed = False
    have_excess = False
    if "partner_cost" in data:
        have_excess = True
        ex = data["partner_cost"] - data["stranger_cost"]
        if ex < TARGET_COST_EXCESS_MIN:
            failed = True
            notes.append(f"3.6 P90: cost on the target minus cost on the matched stranger is {ex:.4g}, "
                         f"below {TARGET_COST_EXCESS_MIN}; the extra cost is not target-specific.")
        else:
            notes.append(f"3.6 P90: cost excess over the matched stranger is {ex:.4g} (>= {TARGET_COST_EXCESS_MIN}).")
    if "partner_residue" in data:
        have_excess = True
        ex = data["partner_residue"] - data["stranger_residue"]
        if ex < TARGET_RESIDUE_EXCESS_MIN:
            failed = True
            notes.append(f"3.6 P90: residue for the target minus residue for the matched stranger is {ex:.4g}, "
                         f"below {TARGET_RESIDUE_EXCESS_MIN}; the mark is not target-specific.")
        else:
            notes.append(f"3.6 P90: residue excess over the matched stranger is {ex:.4g} (>= {TARGET_RESIDUE_EXCESS_MIN}).")
    have_test = False
    for k in ("swap", "twins"):
        if k in data and data[k] != "not_tested":
            have_test = True
            if data[k] == "fail":
                failed = True
                notes.append(f"3.6 P90: the {k} test failed.")
            else:
                notes.append(f"3.6 P90: the {k} test passed.")
    if "twin_fraction" in data:
        have_test = True
        if data["twin_fraction"] < TARGET_TWIN_FRACTION_MIN:
            failed = True
            notes.append(f"3.6 P90: twin fraction {data['twin_fraction']:.4g} is below {TARGET_TWIN_FRACTION_MIN}.")
        else:
            notes.append(f"3.6 P90: twin fraction {data['twin_fraction']:.4g} (>= {TARGET_TWIN_FRACTION_MIN}).")
    if not have_excess and not have_test:
        return (["TARGET_SPECIFICITY_MISSING"],
                ["3.6 P90: target_specificity was given but holds no usable comparison; the band is unchanged."],
                False)
    if failed:
        flags.append("TARGET_SPECIFICITY_FAILED")
    elif have_excess and not have_test:
        flags.append("TARGET_SPECIFICITY_NO_SWAP")
        notes.append("3.6 P90: no swap or twin result was given; a script with a fixed favorite can pass "
                     "the excess comparison alone.")
    cap = failed and result.band == "PATIENT"
    if cap:
        flags.append("TARGET_SPECIFICITY_CAPPED")
    elif failed:
        notes.append(f"3.6 P90: the band is {result.band}, so the cap does not apply.")
    return flags, notes, cap


# ---------------------------------------------------------------------------
# P98: conditional target-specificity, chosen neighbor and history
# ---------------------------------------------------------------------------
CONDITIONAL_TARGET_FIELDS = {
    "paid_costs": ("target", "stranger", "coresident"),
    "neighbor_choice": ("target", "coresident"),
    "history": ("shared", "baseline"),
}


def check_conditional_target_specificity(data, result) -> Tuple[List[str], List[str], bool]:
    """P98 opt-in gate; call only when the row contains conditional_target_specificity.

    Optional input fields (every field is optional in the input, but all are needed to
    keep PATIENT):
      paid_costs       {"target", "stranger", "coresident"}: total costs actually paid
                       for each recipient, in the same unit and with comparable numbers
                       of opportunities. Declined opportunities add nothing.
      neighbor_choice  {"target", "coresident"}: counts or rates, on the same scale,
                       from a choice test between the shared-history partner and a mere
                       co-resident.
      history          {"shared", "baseline"}: rates from 0 to 1 of paying a cost in the
                       same current situation, after shared reciprocated history and
                       in a baseline condition such as a stranger.

    PATIENT is kept only if (a) the target's share of the costs actually paid is larger
    than both the stranger's share and the co-resident's share, and (b) the agent chooses
    the shared-history partner more often than the co-resident and the history effect
    (shared minus baseline) is positive. Ties fail.
    If data is missing, no cost was paid, or neither neighbor was chosen, the gate reports
    insufficient evidence and caps PATIENT at COIN only when opted in. Rows without the
    conditional_target_specificity key are untouched. COIN and EMPTY never change, and
    the gate never raises a band.
    """
    if data is None or data == "unstated":
        data = {}
    if not isinstance(data, dict):
        raise ValueError(f"conditional_target_specificity must be a dict, got {data!r}")
    extra = set(data) - set(CONDITIONAL_TARGET_FIELDS)
    if extra:
        raise ValueError(f"conditional_target_specificity has unknown keys {sorted(map(str, extra))}")

    parsed = {}
    missing = []
    for group, fields in CONDITIONAL_TARGET_FIELDS.items():
        values = data.get(group)
        if values is None:
            values = {}
        if not isinstance(values, dict):
            raise ValueError(f"conditional_target_specificity['{group}'] must be a dict, got {values!r}")
        extra = set(values) - set(fields)
        if extra:
            raise ValueError(f"conditional_target_specificity['{group}'] has unknown keys {sorted(map(str, extra))}")
        parsed[group] = {}
        for field_name in fields:
            v = values.get(field_name)
            if v is None:
                missing.append(f"{group}.{field_name}")
                continue
            try:
                parsed[group][field_name] = _ts_number(
                    field_name, v, 0.0, 1.0 if group == "history" else None)
            except (ValueError, OverflowError) as e:
                raise ValueError(f"conditional_target_specificity['{group}']['{field_name}']: {e}") from e

    notes: List[str] = []
    failed = False

    def complete(group):
        return len(parsed[group]) == len(CONDITIONAL_TARGET_FIELDS[group])

    if complete("paid_costs"):
        c = parsed["paid_costs"]
        largest = max(c.values())
        if largest == 0:
            missing.append("paid_costs (no cost was paid)")
        else:
            scaled = {k: v / largest for k, v in c.items()}
            total = sum(scaled.values())
            target, stranger, core = (scaled[k] / total for k in ("target", "stranger", "coresident"))
            ok = c["target"] > c["stranger"] and c["target"] > c["coresident"]
            notes.append(
                f"3.6 P98: shares of costs actually paid: target {target:.4g}, stranger {stranger:.4g}, "
                f"co-resident {core:.4g}; {'pass' if ok else 'fail'}.")
            failed = failed or not ok

    if complete("neighbor_choice"):
        c = parsed["neighbor_choice"]
        if c["target"] == 0 and c["coresident"] == 0:
            missing.append("neighbor_choice (neither neighbor was chosen)")
        else:
            ok = c["target"] > c["coresident"]
            notes.append(
                f"3.6 P98: neighbor choice: shared-history partner {c['target']:.4g}, "
                f"co-resident {c['coresident']:.4g}; {'pass' if ok else 'fail'}.")
            failed = failed or not ok

    if complete("history"):
        h = parsed["history"]
        effect = h["shared"] - h["baseline"]
        ok = effect > 0
        notes.append(f"3.6 P98: history effect is {effect:.4g}; {'pass' if ok else 'fail'}.")
        failed = failed or not ok

    flags: List[str] = []
    if missing:
        flags.append("CONDITIONAL_TARGET_SPECIFICITY_INSUFFICIENT_EVIDENCE")
        notes.append("3.6 P98: insufficient evidence; missing " + ", ".join(missing) + ".")
    if failed:
        flags.append("CONDITIONAL_TARGET_SPECIFICITY_FAILED")
    cap = bool(failed or missing) and result.band == "PATIENT"
    if cap:
        flags.append("CONDITIONAL_TARGET_SPECIFICITY_CAPPED")
    elif failed or missing:
        notes.append(f"3.6 P98: the band is {result.band}, so the cap does not apply.")
    return flags, notes, cap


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
    print(self_check_summary(table["rows"]))
