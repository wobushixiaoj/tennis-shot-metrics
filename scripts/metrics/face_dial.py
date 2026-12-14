"""Side-view racket-face key: vertical = 0, open = positive, outgoing ball to the right."""

from math import cos, isfinite, radians, sin


def face_read(degrees):
    if not isfinite(degrees) or abs(degrees) > 90:
        raise ValueError("face tilt must be between -90 and 90 degrees")
    rounded = round(degrees)
    return f"+{rounded}" if rounded > 0 else f"−{abs(rounded)}" if rounded < 0 else "0"


def face_tip(degrees, origin, length):
    face_read(degrees)
    a = radians(degrees)
    # Open string bed looks towards the sky: its upper edge tips AWAY from the net.
    return origin[0] - length * sin(a), origin[1] - length * cos(a)
