"""Contrast-edged screen ink for measured points on a moving court shot (RGB)."""

import cv2
import numpy as np

from .stroke_evidence_clock import observed_segments

DARK = (19, 48, 40)
MINT = (115, 252, 207)
CORAL = (255, 153, 110)
GOLD = (255, 218, 80)


def pixel(xy):
    return tuple(np.rint(xy).astype(int))


def stroke(canvas, a, b, color, width, border=0):
    a, b = pixel(a), pixel(b)
    if border:
        cv2.line(canvas, a, b, DARK, width + 2 * border, cv2.LINE_AA)
    cv2.line(canvas, a, b, color, width, cv2.LINE_AA)


def ring(canvas, xy, radii, color, width, arcs, border=0):
    for a, b in arcs:
        if border:
            cv2.ellipse(
                canvas, pixel(xy), radii, 0, a, b, DARK, width + 2 * border, cv2.LINE_AA
            )
        cv2.ellipse(canvas, pixel(xy), radii, 0, a, b, color, width, cv2.LINE_AA)


def light_trail(
    canvas, samples, now, first, last, project, color, *, stride=1, width=4
):
    """Only observed consecutive segments; a brighter leading end suggests direction."""
    segs = observed_segments(samples, now, first, last, stride)
    if not segs:
        return
    head = min(now, last)
    for a, b in segs:
        u = np.clip((b - first) / max(1, head - first), 0, 1)
        col = tuple(
            int(x)
            for x in np.add(np.multiply(color, 0.45 + 0.55 * u), (12, 12, 8)).clip(
                0, 255
            )
        )
        stroke(
            canvas,
            project(samples[a]),
            project(samples[b]),
            col,
            max(2, round(width * (0.5 + 0.5 * u))),
            1,
        )


def impact(canvas, xy, age):
    """A short expanding ring on the recorded contact point, never over the ball core."""
    if not 0 <= age < 1:
        return
    r = int(10 + 35 * (1 - (1 - age) ** 2))
    angle = int(24 * age)
    spans = [(s + angle, s + angle + 63) for s in (-80, 42, 162)]
    ring(
        canvas,
        xy,
        (r, max(7, round(r * 0.84))),
        GOLD,
        max(2, round(5 - 3 * age)),
        spans,
        2,
    )
    ring(
        canvas,
        xy,
        (r + 6, round(r * 0.84) + 6),
        (255, 246, 170),
        2,
        [(s + 12, s + 34) for s, _ in spans],
    )


def net_bracket(canvas, ball, tape):
    """Show the observed ball and top tape in their shared camera projection."""
    ball, tape = np.asarray(ball), np.asarray(tape)
    delta = tape - ball
    length = np.linalg.norm(delta)
    if length > 1:
        axis = delta / length
        for k in range(13, int(length) - 3, 11):
            stroke(
                canvas,
                ball + k * axis,
                ball + min(k + 4, length - 3) * axis,
                MINT,
                3,
                1,
            )
    stroke(canvas, tape - [13, 0], tape + [13, 0], MINT, 4, 1)
    ring(canvas, ball, (13, 13), GOLD, 3, [(-70, 36), (64, 165), (188, 267)], 2)
