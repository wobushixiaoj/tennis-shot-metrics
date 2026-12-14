"""Draw a short exposure of one measured limb on an RGB image, in screen pixels."""

import cv2
import numpy as np

# Cool support and warm swing. Gold stays available for the real ball.
JADE = ((32, 170, 153), (99, 236, 204), (207, 255, 231))
COPPER = ((202, 88, 49), (255, 162, 108), (255, 230, 197))


def motion_ribbon(image, limb, visible, palette, strength, *, foot=False, bracket=True):
    """Blend in place. `limb` is ordered history of two joint positions, oldest first.

    Only the uninterrupted, visible suffix can make a trail. Missing or implausibly
    discontinuous observations never bridge a gap or extrapolate an endpoint.
    """
    if not 0 <= strength <= 1:
        raise ValueError("strength must be in [0,1]")
    p = np.asarray(limb, dtype=float)
    ok = np.asarray(visible, dtype=bool)
    if p.ndim != 3 or p.shape[1:] != (2, 2) or ok.shape != p.shape[:2]:
        raise ValueError("expected N ordered pairs of visible screen joints")
    if len(p) == 0 or strength == 0:
        return
    valid = ok.all(axis=1) & np.isfinite(p).all(axis=(1, 2))
    if not valid[-1]:
        return
    cut = len(p) - 1
    while cut > 0 and valid[cut - 1]:
        scale = np.linalg.norm(p[cut, 1] - p[cut, 0])
        if np.linalg.norm(p[cut] - p[cut - 1], axis=1).max() > max(34.0, 1.4 * scale):
            break
        cut -= 1
    p = p[cut:]
    h, w = image.shape[:2]
    lo = np.maximum([0, 0], np.floor(p.min(axis=(0, 1)) - 22).astype(int))
    hi = np.minimum([w, h], np.ceil(p.max(axis=(0, 1)) + 23).astype(int))
    if np.any(hi <= lo):
        return
    target = image[lo[1] : hi[1], lo[0] : hi[0]]
    shape = target.shape[:2]
    p = p - lo
    silk, rim, white = [np.zeros(shape, np.uint8) for _ in range(3)]
    pt = lambda v: tuple(np.rint(v).astype(int))
    n = len(p)
    for t in range(1, n):
        u = t / (n - 1)
        a, b = p[t - 1]
        c, d = p[t]
        fade = u * u
        # Limit the translucent surface to the distal part of the moving limb.
        frac = 0.69 if foot else 0.48
        poly = np.rint([a + (b - a) * frac, b, d, c + (d - c) * frac]).astype(np.int32)
        if abs(cv2.contourArea(poly)) > 2:
            cv2.fillConvexPoly(silk, poly, round(24 + 68 * fade), cv2.LINE_AA)
        if np.linalg.norm(d - b) > 0.35:
            cv2.line(
                rim,
                pt(b),
                pt(d),
                round(38 + 204 * fade),
                max(2, round(2 + 6 * fade)),
                cv2.LINE_AA,
            )
            cv2.line(
                white,
                pt(b),
                pt(d),
                round(12 + 137 * fade),
                max(1, round(2 * fade)),
                cv2.LINE_AA,
            )
    a, b = p[-1]
    v = b - a
    length = np.linalg.norm(v)
    if length < 3:
        return
    unit = v / length
    normal = np.array([-unit[1], unit[0]])
    cv2.line(rim, pt(a + v * 0.18), pt(b - unit * 3), 225, 5, cv2.LINE_AA)
    cv2.line(
        white, pt(a + v * 0.35 + normal), pt(b - unit * 4 + normal), 187, 2, cv2.LINE_AA
    )
    # Short, open brackets keep the joint itself readable and do not suggest a pressure measurement.
    angle = int(np.degrees(np.arctan2(unit[1], unit[0])))
    for start in ((28, 200) if bracket else ()):
        cv2.ellipse(
            rim,
            pt(b),
            (14, 9) if foot else (11, 11),
            angle,
            start,
            start + 92,
            231,
            3,
            cv2.LINE_AA,
        )
    bloom = cv2.GaussianBlur(rim, (17, 17), 3.8)
    edge = cv2.dilate(rim, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5)))
    result = target.astype(np.float32)
    for mask, color, opacity in (
        (bloom, palette[0], 0.95),
        (silk, palette[1], 0.92),
        (edge, (22, 48, 43), 0.50),
        (rim, palette[1], 0.98),
        (white, palette[2], 1.0),
    ):
        weight = mask.astype(np.float32)[:, :, None] * (strength * opacity / 255.0)
        result += (np.asarray(color, np.float32) - result) * weight
    target[:] = np.clip(result, 0, 255).astype(np.uint8)
