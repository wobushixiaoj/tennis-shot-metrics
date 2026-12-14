"""Render a landing history from confirmed bounces on the unmodified source clock."""

from bisect import bisect_right
from PIL import Image, ImageDraw


def landing_state(ordered_frames, source_frame, accent_frames=16):
    """A point appears on its first observed bounce and remains across stroke changes."""
    count = bisect_right(ordered_frames, source_frame)
    age = source_frame - ordered_frames[count - 1] if count else -1
    return count, age + 1 if 0 <= age < accent_frames else 0


def court_xy(point, width, height):
    lateral, depth = (
        point  # metres from court centre, positive depth towards the opponent
    )
    return (
        18 + (depth + 11.885) / 23.77 * (width - 50),
        55 + (lateral + 5.485) / 10.97 * (height - 72),
    )


def court_scale(points):
    return max([1.0] + [max(abs(x) / 5.485, abs(y) / 11.885) for x, y in points])


def history_plate(
    points,
    count,
    accent,
    width,
    height,
    label_font,
    count_font,
    *,
    count_label=None,
    fit_outliers=False,
):
    if not 0 <= count <= len(points):
        raise ValueError("The landing count must refer to observed points")
    s = 2
    plate = Image.new("RGBA", (width * s, height * s))
    d = ImageDraw.Draw(plate)

    def box(x0, y0, x1, y1):
        return tuple(round(v * s) for v in (x0, y0, x1, y1))

    def stroke(a, b, color, weight):
        d.line(box(*a, *b), fill=color, width=round(weight * s))

    # A long/wide out-ball must stay outside the lines. Use a single scale for
    # the whole rally, so already revealed points never move on the diagram.
    scale = court_scale(points) if fit_outliers else 1.0

    def at(x, y):
        return court_xy((x / scale, y / scale), width, height)

    def circle(x, y, radius, color, weight=None):
        bounds = box(x - radius, y - radius, x + radius, y + radius)
        if weight is None:
            d.ellipse(bounds, fill=color)
        else:
            d.ellipse(bounds, outline=color, width=round(weight * s))

    d.rounded_rectangle(
        box(1, 1, width - 2, height - 2),
        radius=15 * s,
        fill=(12, 37, 32, 243),
        outline=(110, 149, 126, 220),
        width=2 * s,
    )
    d.text(
        (18 * s, 14 * s),
        "回球落点",
        font=label_font,
        anchor="lt",
        fill=(209, 229, 212, 255),
    )
    d.text(
        ((width - 18) * s, 12 * s),
        count_label if count_label is not None else f"{count:02d} / {len(points):02d}",
        font=label_font if count_label is not None else count_font,
        anchor="rt",
        fill=(224, 249, 167, 255),
    )
    d.rectangle(box(*at(-5.485, 0), *at(5.485, 11.885)), fill=(30, 63, 51, 252))
    d.rectangle(
        box(*at(-5.485, -11.885), *at(5.485, 11.885)),
        outline=(154, 181, 160, 255),
        width=2 * s,
    )
    for x in (-4.115, 4.115):
        stroke(at(x, -11.885), at(x, 11.885), (126, 153, 134, 255), 1.5)
    for y in (-6.4, 6.4):
        stroke(at(-4.115, y), at(4.115, y), (126, 153, 134, 255), 1.5)
    stroke(at(0, -6.4), at(0, 6.4), (126, 153, 134, 255), 1.5)
    nx, ny = at(-5.485, 0)
    stroke((nx, ny - 3), (nx, at(5.485, 0)[1] + 3), (182, 203, 184, 255), 2)

    centers = [at(*p) for p in points[:count]]
    for x, y in centers:
        if not (7 < x < width - 7 and 44 < y < height - 6):
            raise ValueError(
                "Recorded point is outside the diagram; change the projection margins"
            )
    if centers:
        x, y = centers[-1]
        if accent:
            circle(x, y, 11 + accent * 0.40, (150, 208, 106, 205), 1.5)
        circle(x, y, 9, (14, 40, 32, 255), 3.5)
        circle(x, y, 8.3, (237, 255, 127, 255), 2.0)
    # Paint every core after the halo so a new halo cannot erase an adjacent old point.
    for i, (x, y) in enumerate(centers):
        newest = i == count - 1
        circle(x, y, 6.6 if newest else 6.0, (12, 39, 34, 255))
        circle(
            x,
            y,
            4.7 if newest else 3.9,
            (231, 255, 100, 255) if newest else (137, 238, 207, 255),
        )
    return plate.resize((width, height), Image.Resampling.LANCZOS)
