"""Screen axes and optional short changes of model-estimated XZ bearings."""

import math
import cv2
import numpy as np
from .plan import LAYOUT, camera, contact
from .evidence_ink import pixel, stroke
from .motion_ribbon import COPPER, JADE

AXES = {"shoulders": (5, 6), "hips": (11, 12)}


def axis(q, key, project, bounds=None):
    """Both ends must be visible and separated in the exported view."""
    a, b = AXES[key]
    if q is None or q[a] is None or q[b] is None:
        return None
    ends = project([q[a], q[b]])
    w, h = bounds or LAYOUT["main"][2:]
    if (ends < 0).any() or (ends >= [w, h]).any():
        return None
    span = ends[1] - ends[0]
    if np.linalg.norm(span) < 10:
        return None
    return ends


def adjacent(a, b):
    """Suppress endpoint swaps, jumps and unstable direction near foreshortening."""
    u, v = a[1] - a[0], b[1] - b[0]
    norms = np.linalg.norm(u) * np.linalg.norm(v)
    return np.dot(u, v) > 0.72 * norms and np.linalg.norm(a - b, axis=1).max() < max(
        22, 0.85 * np.sqrt(norms)
    )


def history(samples, k, step, key, project, fps, bounds=None):
    seq = []
    for frame in range(k, k - round(0.24 * fps) - 1, -step):
        ends = axis(samples.get(frame), key, project, bounds)
        if ends is None or (seq and not adjacent(seq[-1], ends)):
            break
        seq.append(ends)
    return seq[::-1]


def paint(pic, seq, key, *, emphasis=False, estimate=None):
    """Recenter past spans on the current midpoint. Pure travel creates no fan."""
    if len(seq) < 2:
        return
    color = COPPER if key == "shoulders" else JADE
    a, b = seq[-1]
    center = (a + b) / 2
    rays = np.array([(q[1] - q[0]) / 2 for q in seq])
    # Keep the actual spread of the joints. No arbitrary preset angle.
    if estimate:
        turn_arc(pic, seq[-1], key, estimate)
    elif len(seq) >= 3 and np.linalg.norm(rays[0] - rays[-1]) >= 3:
        for sign in (-1, 1):
            curve = center + sign * rays
            stroke(pic, center, curve[0], color[0], 2)
            cv2.polylines(
                pic, [np.rint(curve).astype(np.int32)], False, color[1], 2, cv2.LINE_AA
            )
    stroke(pic, a, b, color[1], 5 if emphasis else 3, 1)
    stroke(pic, a + 0.15 * (b - a), a + 0.53 * (b - a), color[2], 2)
    for point in (a, b):
        cv2.circle(pic, pixel(point), 5 if emphasis else 4, color[0], -1, cv2.LINE_AA)
        cv2.circle(pic, pixel(point), 3 if emphasis else 2, color[2], -1, cv2.LINE_AA)


def source_turns(info, samples, xz, step, spans):
    """Choose representative estimates on the native clock before output sampling.

    Require support at neighbouring native samples. A visible arc in a single
    encoded frame is neither necessary nor sufficient for a measurement.
    """
    if not xz:
        return {}
    lo, hi = spans["early"][0], spans["late"][1]
    bounds = (info["width"], info["height"])
    observed = {k: q for k, q in samples.items() if lo <= k <= hi}
    turns = {}
    for key in AXES:
        turns[key] = {}
        for k in sorted(observed.keys() & xz.keys()):
            seq = history(observed, k, step, key, np.asarray, info["fps"], bounds)
            value = sweep(seq, xz, k, step, key)
            if value:
                turns[key][k] = value
    chosen = {}
    for phase, (start, stop) in spans.items():
        supported = {}
        for key, readings in turns.items():
            supported[key] = {
                (v["first"], k): v
                for k, v in readings.items()
                if start <= k <= stop
                and any(
                    j in readings and start <= j <= stop for j in (k - step, k + step)
                )
            }
        active = [set(windows) for windows in supported.values() if windows]
        overlap = sorted(set.intersection(*active)) if active else []
        if overlap:
            window = overlap[len(overlap) // 2]
            for key in AXES:
                if window in supported[key]:
                    chosen[phase, key] = supported[key][window]
    return chosen


def audit_axes(plan, s):
    """Evaluate cues at output exposure times, not just the raw sample count."""
    fps = plan["source"]["fps"]
    rate = fps * LAYOUT["speed"] / LAYOUT["fps"]
    lo = s["events"]["preparation"]["frame"]
    hi = contact(s)
    step = s.get("body_stride", 1)
    samples = dict(s.get("pose", []))
    # Sampling bands for review, not inferred biomechanical phase boundaries.
    cut = min(hi, max((lo + hi) // 2 + 1, hi - round(0.36 * fps)))
    spans = {"early": (lo, max(lo, cut - 1)), "late": (cut, hi)}
    xz = {f: v for f, *v in s.get("turn_xz", [])}
    chosen = source_turns(plan["source"], samples, xz, step, spans)
    by_phase = {phase: {} for phase in spans}
    for key in AXES:
        seen = {name: [] for name in spans}
        for n in range(
            max(0, math.floor(lo / rate) - 1), math.ceil((hi + 0.5) / rate) + 1
        ):
            f = round(n * rate)
            if not lo <= f <= hi:
                continue
            k = next((j for j in range(f, f - step, -1) if j in samples), None)
            if k is None or k - step < lo:
                continue
            x, y, w = camera(plan["camera"], f)
            sw, sh = LAYOUT["main"][2:]

            def project(v):
                return (np.asarray(v) - [x, y]) * [sw / w, sh / round(w * sh / sw)]

            pts = axis(samples.get(k), key, project)
            prev = axis(samples.get(k - step), key, project)
            if pts is None or prev is None or not adjacent(prev, pts):
                continue
            v = pts[1] - pts[0]
            # Undirected projected tilt, positive clockwise, independent of hand.
            tilt = (math.degrees(math.atan2(v[1], v[0])) + 90) % 180 - 90
            point = dict(
                output=n,
                source=k,
                tilt_deg=round(tilt, 1),
                width_px=round(float(np.linalg.norm(v)), 1),
            )
            if xz:
                estimate = sweep(
                    history(samples, k, step, key, project, fps), xz, k, step, key
                )
                if estimate:
                    point["turn_estimate"] = estimate
            seen["late" if f >= cut else "early"].append(point)
        for phase, items in seen.items():
            by_phase[phase][key] = items
    for phase, window in spans.items():
        for key, items in by_phase[phase].items():
            longest = run = 0
            previous = None
            for pt in items:
                run = run + 1 if pt["output"] == previous else 1
                longest = max(longest, run)
                previous = pt["output"] + 1
            ink = [item for item in items if "turn_estimate" in item]
            candidates = ink or items
            yield dict(
                key=key,
                phase=phase,
                window=list(window),
                visible=len(items),
                longest=longest,
                arc_frames=len(ink),
                source_turn=chosen.get((phase, key)),
                example=candidates[len(candidates) // 2] if candidates else None,
            )


def sweep(seq, xz, k, step, key):
    """Model XZ bearings, in image-view convention. No use of screen-line tilt as yaw."""
    if not xz or len(seq) < 4:
        return None
    offset = 0 if key == "shoulders" else 2
    bearings = []
    for j, ends in enumerate(reversed(seq)):
        row = xz.get(k - j * step)
        if row is None or any(v is None for v in row[offset : offset + 2]):
            break
        a, b = np.array(row[offset : offset + 2], float)
        x, z = b - a
        # Require the same anatomical ordering and sufficient model span.
        if not 0.10 < math.hypot(x, z) < 0.7 or (ends[1, 0] - ends[0, 0]) * x <= 0:
            break
        angle = math.degrees(math.atan2(-z, x))
        if bearings:
            angle = bearings[-1] + (angle - bearings[-1] + 180) % 360 - 180
            if abs(angle - bearings[-1]) > 28:
                break
        bearings.append(angle)
    if len(bearings) < 4:
        return None
    # Two short endpoint medians reject isolated 1-frame jumps. Never peek ahead.
    count = min(3, len(bearings) // 2)
    start = float(np.median(bearings[-count:]))
    finish = float(np.median(bearings[:count]))
    span = finish - start
    if not 11 <= abs(span) <= 100:
        return None
    return dict(
        first=k - (len(bearings) - 1) * step,
        last=k,
        start_deg=round(start, 1),
        change_deg=round(span, 1),
    )


def turn_arc(pic, ends, key, estimate):
    """Two tapered arcs turn around the midpoint of the observed axis."""
    palette = COPPER if key == "shoulders" else JADE
    center = ends.mean(axis=0)
    direction = ends[1] - ends[0]
    length = np.linalg.norm(direction)
    forward = direction / length
    normal = np.array([-forward[1], forward[0]])
    r = float(np.clip(length * 0.68 + 11, 30, 49))
    delta = math.radians(estimate["change_deg"])
    # Anchor the arc heads just outside the observed ends. Only the angular
    # difference is drawn, never the model's absolute camera-space orientation.
    t = np.linspace(-delta, 0, 24)
    rim = r * (np.cos(t[:, None]) * forward + np.sin(t[:, None]) * normal)
    opacity = min(1.0, (abs(estimate["change_deg"]) - 10) / 12)
    for sign in (1, -1):
        pts = center + sign * rim
        curve = np.rint(pts).astype(np.int32)
        x, y = np.maximum(0, np.floor(center - r - 6).astype(int))
        patch = pic[y : int(center[1] + r + 7), x : int(center[0] + r + 7)]
        before = patch.copy()
        shade = patch.copy()
        sector = np.vstack(
            (curve, np.rint(center + sign * rim[::-1] * 0.52).astype(np.int32))
        )
        cv2.fillPoly(shade, [np.int32(sector - [x, y])], palette[1], cv2.LINE_AA)
        cv2.addWeighted(shade, 0.27, patch, 0.73, 0, dst=patch)
        cv2.polylines(pic, [curve], False, (23, 48, 41), 5, cv2.LINE_AA)
        cv2.polylines(pic, [curve], False, palette[1], 2, cv2.LINE_AA)
        cv2.polylines(pic, [curve[8:]], False, palette[1], 4, cv2.LINE_AA)
        cv2.polylines(pic, [curve[10:]], False, palette[2], 2, cv2.LINE_AA)
        cv2.circle(pic, pixel(pts[-1]), 2, palette[2], -1, cv2.LINE_AA)
        cv2.addWeighted(patch, opacity, before, 1 - opacity, 0, dst=patch)


def paired_change(rows, phase):
    """Use the same source interval for both magnitudes, never independent peaks."""
    values = {}
    for row in rows:
        if row["phase"] != phase:
            continue
        if "source_turn" in row:
            item = row["source_turn"]
        else:
            # Historical, already sampled review files do not have native estimates.
            if row["arc_frames"] < 2 or row["longest"] < 3:
                continue
            item = (row.get("example") or {}).get("turn_estimate")
        if item:
            values[row["key"]] = item
    windows = {(v["first"], v["last"]) for v in values.values()}
    if len(windows) != 1:
        return None
    first, last = windows.pop()
    return dict(
        first=first,
        last=last,
        **{key: round(abs(v["change_deg"])) for key, v in values.items()}
    )
