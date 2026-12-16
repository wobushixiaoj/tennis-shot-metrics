"""Single compositing path for review frames and encoded output."""

import os
from pathlib import Path
from functools import lru_cache
from bisect import bisect_right
import math
import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont
from .plan import (
    ROOT,
    LAYOUT as L,
    require,
    frame_state,
    contact,
    camera,
    display,
    ready,
    landed,
)
from .editorial import focus_points, JOINTS, lead_at, sampled_frame
from .torso import AXES, history, paint, sweep
from .face_dial import face_tip
from .motion_ribbon import motion_ribbon, JADE, COPPER
from .evidence_ink import impact, light_trail, ring, stroke, GOLD, MINT
from .landing_history import history_plate, court_scale, court_xy

C = L["ink"]


# Only probe named local files. Never install or copy fonts into a skill.
_REQUIRED = "击球拍面深高出仰角髋肩转幅估值近直约开盖首跳回落点示意图≈°−–—→0123456789"


def system_fonts():
    # Known SC faces in collections. Do not assume that index zero is SC.
    for root in (
        Path.home() / "Library/Fonts",
        Path.home() / ".local/share/fonts",
        Path("/Library/Fonts"),
        Path("/usr/local/share/fonts"),
        Path("/usr/share/fonts/opentype/noto"),
        Path("/usr/share/fonts/noto-cjk"),
        Path("/usr/share/fonts/opentype/source-han-sans"),
        Path("/usr/share/fonts/adobe-source-han-sans"),
    ):
        for filename, index in (
            ("NotoSansCJKsc-Bold.otf", 0),
            ("SourceHanSansSC-Bold.otf", 0),
            ("NotoSansCJK-Bold.ttc", 2),
            ("SourceHanSans-Bold.ttc", 2),
        ):
            yield root / filename, index
    if os.name == "nt":
        root = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"
        for name in ("msyhbd.ttc", "msyhbd.ttf", "simhei.ttf"):
            yield root / name, 0
    for folder in ("/System/Library/Fonts", "/System/Library/Fonts/Supplemental"):
        path = Path(folder) / "PingFang.ttc"
        if path.is_file():
            for i in range(24):
                try:
                    family, style = ImageFont.truetype(str(path), 32, index=i).getname()
                except OSError:
                    break
                if family == "PingFang SC" and style in ("Semibold", "Bold"):
                    yield path, i
    yield Path("/System/Library/Fonts/STHeiti Medium.ttc"), 1


def missing_glyphs(face, value):
    unknown = bytes(face.getmask(chr(0x378)))
    return sorted(
        c
        for c in set(value)
        if not c.isspace()
        and (not face.getmask(c).getbbox() or bytes(face.getmask(c)) == unknown)
    )


@lru_cache(maxsize=8)
def select_font(asset, custom, requested_index):
    if custom is not None:
        path = Path(custom).expanduser()
        try:
            index = int(
                requested_index
                if requested_index is not None
                else (
                    2
                    if path.name in ("NotoSansCJK-Bold.ttc", "SourceHanSans-Bold.ttc")
                    else 1 if path.name == "STHeiti Medium.ttc" else 0
                )
            )
            require(path.is_file() and index >= 0, "路径不存在或索引无效")
            face = ImageFont.truetype(str(path), 32, index=index)
            missing = missing_glyphs(face, _REQUIRED)
            require(not missing, "缺字 " + "".join(missing))
        except (OSError, ValueError, OverflowError) as exc:
            raise ValueError(
                f"请检查 TENNIS_FONT 和 TENNIS_FONT_INDEX（{exc}）"
            ) from exc
        return str(path), index, "custom"

    def candidates():
        yield asset, 0, "bundled"
        for path, index in system_fonts():
            yield path, index, "system"

    for path, index, source in candidates():
        try:
            if not path.is_file():
                continue
            face = ImageFont.truetype(str(path), 32, index=index)
            if not missing_glyphs(face, _REQUIRED):
                return str(path), index, source
        except (OSError, ValueError):
            continue
    raise ValueError(
        "未找到可用的简体中文字体。请用 TENNIS_FONT 指定已授权的本机中文粗体，TTC 可加 TENNIS_FONT_INDEX，或使用含字体的完整版。"
    )


def selected():
    return select_font(
        ROOT / "assets/RallyDisplaySC-Bold.otf",
        os.environ.get("TENNIS_FONT"),
        os.environ.get("TENNIS_FONT_INDEX"),
    )


def font_path():
    return selected()[0]


@lru_cache(maxsize=128)
def load_face(path, n, index):
    return ImageFont.truetype(path, n, index=index)


@lru_cache(maxsize=8)
def digit_face(custom):
    path = Path(
        custom or "/System/Library/Fonts/Supplemental/DIN Condensed Bold.ttf"
    ).expanduser()
    if path.is_file():
        try:
            if not missing_glyphs(load_face(str(path), 32, 0), "0123456789.–"):
                return str(path)
        except (OSError, ValueError):
            pass
    require(custom is None, "请检查 TENNIS_DIGITS 指定的数字字体和区间符号")
    return None


def font(n, digit=False):
    if digit:
        din = digit_face(os.environ.get("TENNIS_DIGITS"))
        if din:
            return load_face(din, n, 0)
    path, index, _ = selected()
    return load_face(path, n, index)


def typography():
    def info(face):
        family, weight = face.getname()
        return dict(family=family, weight=weight, index=face.index)

    return dict(
        chinese=info(font(46)),
        numbers=info(font(60, True)),
        source=selected()[2],
        custom=selected()[2] == "custom",
    )


@lru_cache(maxsize=1024)
def _check_glyphs(face, value):
    missing = missing_glyphs(face, value)
    require(
        not missing,
        "字体缺字 "
        + "".join(missing)
        + "，请通过 TENNIS_FONT 指定完整简体中文粗体后重试",
    )


def check_glyphs(value):
    _check_glyphs(font(32), value)


def txt(d, x, y, s, n, color, anchor="lt", digit=False):
    d.text((x, y), s, font=font(n, digit), fill=C.get(color, color), anchor=anchor)


def paste_fade(bg, asset, xy, progress):
    if progress <= 0:
        return
    if progress < 1:
        x, y = xy
        asset = Image.blend(
            bg.crop((x, y, x + asset.width, y + asset.height)),
            asset,
            progress * progress * (3 - 2 * progress),
        )
    bg.paste(asset, xy)


def face_draw(d, x, y, length, angle, col):
    # Ground line, vertical zero and racket are independent of camera yaw.
    d.line((x - 31, y + 2, x + 31, y + 2), fill="#748e80", width=2)
    for j in range(8):
        z = y - 5 - j * (length / 8)
        d.line((x, z, x, z - 6), fill="#9aae9e", width=2)
    if angle is None:
        return
    end = face_tip(angle, (x, y), length)
    d.line(((x, y), end), fill="#327861", width=10)
    d.line(((x, y), end), fill=col, width=5)
    d.ellipse((end[0] - 4, end[1] - 4, end[0] + 4, end[1] + 4), fill=col)


def read_frame(cap, f):
    cap.set(cv2.CAP_PROP_POS_FRAMES, f)
    ok, raw = cap.read()
    require(
        ok and abs(cap.get(cv2.CAP_PROP_POS_FRAMES) - f - 1) < 0.6, f"无法解码原帧 {f}"
    )
    return raw


def photo_crop(raw, photo):
    h, w = raw.shape[:2]
    ow = L["photo_width"]
    oh = L["detail"][3]
    width = round(photo["width"])
    height = round(width * oh / ow)
    cx, cy = photo["center"]
    x = max(0, min(w - width, round(cx - width / 2)))
    y = max(0, min(h - height, round(cy - height / 2)))
    a = cv2.cvtColor(
        cv2.resize(
            raw[y : y + height, x : x + width], (ow, oh), interpolation=cv2.INTER_CUBIC
        ),
        cv2.COLOR_BGR2RGB,
    )
    if "rim" in photo:
        upper, lower, across = photo["rim"]
        u, b = np.array(upper), np.array(lower)
        center = (u + b) / 2
        for lo, hi in [(-1.83, -1.03), (0.20, 0.80), (1.60, 2.38)]:
            q = np.linspace(lo, hi, 14)[:, None]
            curve = (
                center + (b - u) / 2 * np.sin(q) + np.array([across / 2, 0]) * np.cos(q)
            )
            pts = np.int32((curve - [x, y]) * [ow / width, oh / height])
            cv2.polylines(a, [pts], False, (34, 76, 57), 5, cv2.LINE_AA)
            cv2.polylines(a, [pts], False, (149, 247, 193), 2, cv2.LINE_AA)
    return Image.fromarray(a)


def card(lines):
    im = Image.new("RGB", L["copy"][2:], C["paper"])
    d = ImageDraw.Draw(im)
    for i, s in enumerate(lines):
        check_glyphs(s)
        n = 46 if not i else 41
        require(font(n).getlength(s) <= im.width, f"点评过宽，请改写：{s}")
        txt(d, 0, [3, 83, 139][i], s, n, "muted" if i else "ink")
    return im


def detail(
    photo=None, angle=None, *, coda=False, offset=0, unstable=False, example=False
):
    w, h = L["detail"][2:]
    im = Image.new("RGB", (w, h + 64), C["paper"])
    d = ImageDraw.Draw(im)
    if photo is None:
        txt(d, 0, 10, "拍面示意", 34, "ink")
        txt(d, w, 12, "出球向右 →", 28, "muted", "rt")
        d.rounded_rectangle(
            (0, 64, w - 1, h + 63), 13, fill="#e6ede1", outline=C["rule"], width=2
        )
        for i, (a, name, color) in enumerate(
            [
                (-24, "盖 −", "#355e5b"),
                (0, "直 0°", C["green"]),
                (24, "开 +", "#915d2b"),
            ]
        ):
            x = (i + 0.5) * w / 3
            face_draw(d, x, 64 + round(h * 0.63), 114, a, color)
            txt(d, x, 64 + h * 0.78, name, 35, color, "mt")
        return im
    if coda:
        txt(d, 0, 12, "收尾实帧", 32, "muted")
        im.paste(photo, (0, 64))
        d.rectangle((photo.width, 64, w - 1, h + 63), fill=C["deep"])
        txt(d, (w + photo.width) // 2, 150, "不计入", 29, "bone", "mt")
        return im
    title = "拍面示意" if example else "近帧拍面"
    if offset:
        title = f"触球{'后' if offset>0 else '前'}{abs(offset)}帧"
    elif unstable:
        title = "仅此帧"
    txt(d, 0, 12, title, 32, "muted")
    label = "近直" if angle == "near" else ""
    if type(angle) in (int, float):
        name = "近直" if abs(angle) <= 2 else "盖" if angle < 0 else "开"
        label = f"{name}  ≈{display('face',angle)}°"
    txt(d, w, 7, label, 39, "ink", "rt")
    im.paste(photo, (0, 64))
    cut = photo.width
    d.rectangle((0, 64, cut - 1, h + 63), outline="#6f897d", width=2)
    d.rectangle((cut, 64, w - 1, h + 63), fill=C["deep"])
    d.line((cut, 64, cut, h + 63), fill=C["jade"], width=2)
    cx = (w + cut) // 2
    txt(d, cx, 79, "侧视", 26, "sub", "mt")
    if angle is None:
        txt(d, cx, 154, "—", 32, "sub", "mt")
    else:
        ang = 0 if angle == "near" else angle
        length = min(
            90, ((w - cut) / 2 - 9) / max(0.01, abs(math.sin(math.radians(ang))))
        )
        face_draw(d, cx, 213, length, ang, C["jade"])
    txt(d, cx, 237, "0° 垂直", 26, "bone", "mt")
    return im


def axis(shots, start, active, values):
    w, h = L["table"][2:]
    left = 171
    step = (w - left - 7) / max(len(values), 4)
    wide = len(values) <= 7 and any(s.get("focus") for s in shots)
    half = round(min(step * 0.41, 58)) if wide else 31
    im = Image.new("RGB", (w, h), C["deep"])
    d = ImageDraw.Draw(im)
    txt(d, 17, 14, "逐拍估值", 28, "sub")
    d.line((15, 188, w - 15, 188), fill="#67826e", width=2)
    d.line((15, 290, w - 15, 290), fill=C["ridge"], width=1)
    for _, label, unit, y, col in L["rows"]:
        txt(d, 17, y, label, 29, col)
        txt(d, 22 + font(29).getlength(label), y - 1, unit, 23, "sub")
    for j, row in enumerate(values):
        x = round(left + (j + 0.5) * step)
        i = start + j
        if i == active:
            d.rounded_rectangle((x - half, 7, x + half, 282), radius=7, fill="#2a4640")
            d.rounded_rectangle((x - 17, 7, x + 17, 10), 2, fill=C["jade"])
        txt(
            d,
            x,
            16,
            "尾" if shots[i].get("coda") else str(i + 1),
            26,
            "bone" if i == active else "sub",
            "mt",
        )
        for (key, _, _, y, col), value in zip(L["rows"], row):
            if not value:
                continue
            digit = key == "depth" and value != "未测"
            ft = font((39 if digit else 37) if wide else (33 if digit else 32), digit)
            width = ft.getlength(value)
            if width <= step - 3:
                d.text((x, y - 2), value, font=ft, anchor="mt", fill=C[col])
            else:
                # Fit the condensed numeral style on computers without DIN Condensed.
                require(width <= 1.75 * step, "读数过宽，检查单位和精度")
                slot = Image.new("RGBA", (math.ceil(width) + 4, 39))
                ImageDraw.Draw(slot).text(
                    (2, 0), value, font=ft, fill=C[col], anchor="lt"
                )
                slot = slot.resize((int(step) - 5, 39), Image.Resampling.LANCZOS)
                im.paste(slot, (x - slot.width // 2, y - 2), slot)
    txt(d, 18, h - 36, "深度参照", 24, "sub")
    txt(d, left + 5, h - 36, "发球线 6.4 m", 25, "bone")
    txt(d, left + 218, h - 36, "底线 11.9 m", 25, "bone")
    mask = Image.new("L", (w, h))
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, w - 1, h - 1), 15, fill=255)
    return Image.composite(im, Image.new("RGB", (w, h), C["paper"]), mask)


ARM_EDGES = {"left": ((5, 7), (7, 9)), "right": ((6, 8), (8, 10))}


def arm_edges(shot):
    spec = shot.get("stroke")
    if spec is None:
        # Reproduce legacy snapshots with their original right-arm overlay.
        return ARM_EDGES["right"]
    if spec["grip"] == "two_handed":
        return ARM_EDGES["left"] + ARM_EDGES["right"]
    return ARM_EDGES.get(spec["hand"], ())


class Renderer:
    def __init__(self, path, plan, findings=()):
        faces = {r["shot"]: r["face"] for r in findings}
        self.p = plan
        self.heading = plan["title"]
        check_glyphs(self.heading)
        self.shots = plan["shots"]
        self.fps = plan["source"]["fps"]
        self.guide = detail()
        self.turns = {
            row["shot"] - 1: row["turn"]["late"] for row in findings if row.get("turn")
        }
        self.keys = {
            row["key"]
            for record in findings
            for row in record.get("axes", [])
            if row["visible"]
        }
        self.intro = card(L["opening"])
        self.cards = []
        self.leads = []
        self.cues = []
        self.photos = []
        self.plain = []
        self.tracks = []
        self.skeleton = []
        self.bearings = [
            {f: v for f, *v in shot.get("turn_xz", [])} for shot in self.shots
        ]
        self.frames = [contact(s) for s in self.shots]
        self.total = len(self.shots) - int(bool(self.shots[-1].get("coda")))
        self.points = [
            s["landing"]["court"]
            for s in self.shots
            if s.get("landing") and s["landing"].get("court") is not None
        ]
        self.fade = max(1, round(self.fps * L["transition_seconds"]))
        self.lut = np.uint8(
            np.clip(
                np.arange(256) + 6 * np.sin(np.pi * np.arange(256) / 255) ** 0.8, 0, 255
            )
        )
        cap = cv2.VideoCapture(str(path))
        try:
            for number, s in enumerate(self.shots, 1):
                self.leads.append(card(s["note"]["lines"][:1]))
                self.cues.append(
                    {f: np.array(row) for f, row in focus_points(s).items()}
                )
                metadata = faces.get(number, {})
                opts = dict(
                    coda=s.get("coda", False),
                    offset=metadata.get("offset", 0),
                    unstable=metadata.get("status") == "相邻帧开合不同",
                )
                self.skeleton.append({f: pose for f, pose in s.get("pose", [])})
                self.cards.append(card(s["note"]["lines"]))
                photo = photo_crop(read_frame(cap, s["photo"]["frame"]), s["photo"])
                self.plain.append(detail(photo, **opts))
                self.photos.append(
                    detail(
                        photo,
                        s["metrics"]["face"].get("value"),
                        **opts,
                    )
                )
                self.tracks.append(
                    {
                        k: {f: np.array(x) for f, *x in rows}
                        for k, rows in s.get("tracks", {}).items()
                    }
                )
        finally:
            cap.release()
        self.table = lru_cache(40)(lambda a, b, c: axis(self.shots, a, b, c))
        self.chart = lru_cache(32)(self._chart)

    def _chart(self, ids, age):
        w, h = L["court"][2:]
        count = len(ids)
        im = history_plate(
            self.points,
            count,
            age,
            w,
            h,
            font(53),
            font(55, True),
            count_label=f"{count:02d}",
            fit_outliers=True,
        )
        d = ImageDraw.Draw(im)
        d.rectangle((10, 7, 146, 41), fill=(12, 37, 32, 255))
        txt(d, 17, 13, "首跳落区", 26, "bone")
        val = self.shots[ids[-1]]["metrics"]["depth"].get("value")
        if isinstance(val, list):
            scale = court_scale(self.points)
            rx = self.points[count - 1][0]
            (x, y), (end, _) = [court_xy((rx / scale, v / scale), w, h) for v in val]
            d.line((x, y + 6, end, y + 6), fill="#ece093", width=1)
            for pos in (x, end):
                d.line((pos, y + 4, pos, y + 8), fill="#ece093", width=2)
        return im

    def scene(self, raw, f):
        w, h = L["main"][2:]
        l, t, width = camera(self.p["camera"], f)
        height = round(width * h / w)

        def project(a):
            return (np.asarray(a) - [l, t]) * [w / width, h / height]

        pic = cv2.cvtColor(
            cv2.resize(
                raw[t : t + height, l : l + width],
                (w, h),
                interpolation=cv2.INTER_CUBIC,
            ),
            cv2.COLOR_BGR2RGB,
        )
        pic = cv2.LUT(pic, self.lut)
        j = bisect_right(self.frames, f)
        if j < len(self.shots):
            self.body(pic, j, f, project)
        if j > 0:
            i = j - 1
            self.body(pic, i, f, project)
            s = self.shots[i]
            delta = (f - contact(s)) / self.fps
            ball = self.tracks[i].get("ball", {})
            cross = s.get("crossing")
            end = cross["frame"] if cross else max(ball, default=contact(s))
            opacity = min(1, 2 * (1 - (f - end) / (self.fps * L["ball_trail_seconds"])))
            if opacity > 0:
                overlay = pic.copy()
                light_trail(overlay, ball, f, contact(s), end, project, GOLD, width=5)
                if f in ball and f <= end:
                    ring(
                        overlay,
                        project(ball[f]),
                        (8, 8),
                        GOLD,
                        3,
                        [(-80, 40), (65, 162), (180, 255)],
                        1,
                    )
                if contact(s) in ball:
                    impact(overlay, project(ball[contact(s)]), delta / 0.23)
                if cross and end <= f <= end + self.fps * 0.1:
                    ring(
                        overlay,
                        project(cross["ball"]),
                        (11, 9),
                        GOLD,
                        3,
                        [(-80, 25), (80, 163), (197, 269)],
                        1,
                    )
                    if "tape" in cross:
                        a = project(cross["tape"])
                        stroke(
                            overlay, a + [-14, 3], a + [14, 3], (220, 236, 220), 3, 1
                        )
                pic = cv2.addWeighted(overlay, opacity, pic, 1 - opacity, 0)
        return Image.fromarray(pic)

    def body(self, pic, i, f, project):
        tr = self.tracks[i]
        age = (f - contact(self.shots[i])) / self.fps
        cue = self.shots[i].get("focus", {})
        target = cue.get("target")
        active = target in JOINTS and cue["window"][0] <= f <= cue["window"][1]
        if age > 0.24 and not active:
            return
        samples = self.skeleton[i]
        step = self.shots[i].get("body_stride", 1)
        k = sampled_frame(samples, f, step)
        q = samples.get(k)
        if q:
            overlay = pic.copy()
            for a, b in [
                (5, 11),
                (6, 12),
                (11, 13),
                (13, 15),
                (12, 14),
                (14, 16),
                *arm_edges(self.shots[i]),
            ]:
                if q[a] is None or q[b] is None:
                    continue
                u, v = project(q[a]), project(q[b])
                if (a, b) in ((5, 11), (6, 12)):
                    stroke(overlay, u, u + 0.24 * (v - u), (119, 183, 163), 2)
                    stroke(overlay, v, v + 0.2 * (u - v), (119, 183, 163), 2)
                else:
                    stroke(overlay, u, v, (102, 192, 172), 2, 1)
            cv2.addWeighted(overlay, 0.54, pic, 0.46, 0, dst=pic)
            overlay = pic.copy()
            for key in AXES:
                seq = history(samples, k, step, key, project, self.fps)
                estimate = sweep(seq, self.bearings[i], k, step, key)
                paint(
                    overlay,
                    seq,
                    key,
                    estimate=estimate,
                    emphasis=active and key == target and f >= lead_at(self.shots[i]),
                )
            strength = 0.96 if age <= 0 else 0.96 * max(0, 1 - age / 0.24)
            cv2.addWeighted(overlay, strength, pic, 1 - strength, 0, dst=pic)
        if active and target not in AXES and f >= lead_at(self.shots[i]):
            self.highlight(pic, i, f, project, target, step)
        wrist = None
        for name, color in (("leg", JADE), ("arm", COPPER), ("other_arm", COPPER)):
            if (
                active
                and target not in AXES
                and (
                    (name == "leg" and target.endswith("_foot"))
                    or (name != "leg" and target.endswith("_arm"))
                )
            ):
                continue
            pts = tr.get(name, {})
            step = self.shots[i].get("body_stride", 1)
            last = next((k for k in range(f, f - step, -1) if k in pts), None)
            if last is None:
                continue
            seq = []
            for k in range(last, last - L["motion_samples"] * step, -step):
                if k not in pts:
                    break
                seq.append(project(pts[k].reshape(2, 2)))
            # Two nearby wrists on one grip should not produce overlapping rings.
            overlap = (
                name == "other_arm"
                and wrist is not None
                and np.linalg.norm(seq[0][1] - wrist) < 26
            )
            if name == "arm":
                wrist = seq[0][1]
            motion_ribbon(
                pic,
                seq[::-1],
                np.ones((len(seq), 2), bool),
                color,
                (0.28 if active else 0.57 if overlap else 0.93)
                * max(0, min(1, 1 - age / 0.18)),
                foot=name == "leg",
                bracket=not overlap and not active,
            )
        rack = tr.get("racket", {})
        if rack and age >= -0.25:
            light_trail(
                pic,
                rack,
                f,
                max(min(rack), contact(self.shots[i]) - int(0.22 * self.fps)),
                contact(self.shots[i]) + 1,
                project,
                MINT,
                width=4,
            )

    def highlight(self, pic, i, f, project, target, step):
        points = self.cues[i]
        f = sampled_frame(points, f, step)
        if f is None:
            return
        seq = []
        for k in range(f, f - step * L["motion_samples"], -step):
            if k not in points:
                break
            seq.append(project(points[k].reshape(2, 2)))
        foot = target.endswith("_foot")
        color = JADE if foot else COPPER
        motion_ribbon(
            pic, seq[::-1], np.ones((len(seq), 2), bool), color, 1.0, foot=foot
        )
        ring(
            pic,
            seq[0][1],
            (21, 21),
            color[1],
            3,
            [(12, 114), (136, 236), (256, 348)],
            1,
        )

    def frame(self, raw, f):
        state = frame_state(self.shots, f)
        i = state["current"]
        active = state["active"]
        im = Image.new("RGB", L["canvas"], C["paper"])
        d = ImageDraw.Draw(im)
        d.rounded_rectangle((52, 56, 59, 93), 3, fill=C["green"])
        txt(d, 80, 54, self.heading, 42, "ink")
        if self.keys:
            # Keep the two labels in place. Both readings refer to one short
            # pre-contact window and clear at the next preparation.
            turn = (
                self.turns.get(i)
                if i >= 0 and f >= self.frames[i] and not state["history"]
                else None
            )
            compact = font(42).getlength(self.heading) > 196
            top = 102 if compact else 59
            if turn:
                txt(
                    d,
                    346 if compact else 284,
                    top + 3,
                    "转幅" if compact else "触球前转幅",
                    29,
                    "muted",
                )
            for x, key, label, color in [
                (449, "shoulders", "肩", "#b35326"),
                (594, "hips", "髋", "#207960"),
            ]:
                if key not in self.keys:
                    continue
                txt(d, x, top, label, 34, color)
                if turn:
                    amount = f"≈{turn[key]}°" if key in turn else "—"
                    txt(d, x + 43, top + 1, amount, 32, "ink")
                else:
                    d.line((x + 45, top + 18, x + 80, top + 18), color, 4)
                    d.ellipse((x + 75, top + 13, x + 85, top + 23), fill=color)
        num = min(self.total, L["columns_per_page"])
        j = max(0, active - state["page"])
        for k in range(num):
            if state["page"] + k >= self.total:
                break
            x = 82 + k * 23
            d.line(
                (x, 116, x + 13, 116),
                fill=C["green"] if k <= j else C["rule"],
                width=4 if k == j else 2,
            )
        im.paste(self.scene(raw, f), L["main"][:2])
        base = L["main"][1] + L["main"][3]
        d.line((52, base + 4, 1028, base + 4), fill=C["rule"], width=2)
        if i >= 0 and self.shots[i].get("coda"):
            txt(d, 52, base + 27, "逐拍回看", 38, "green")
        else:
            index = f"{max(0,i)+1:02d}"
            txt(d, 52, base + 26, index, 60, "green", digit=True)
            txt(
                d,
                68 + font(60, True).getlength(index),
                base + 40,
                f"/ {self.total}",
                28,
                "muted",
            )
        if state["history"]:
            txt(d, 232, base + 40, "上拍回看", 30, "green")
        xy = tuple(L["copy"][:2])
        dest = (L["detail"][0], L["detail"][1] - 64)
        if i < 0 or (i == 0 and not self.shots[0].get("focus")):
            im.paste(self.guide, dest)
            im.paste(self.intro, xy)
        if i >= 0:
            s = self.shots[i]
            angle_at = ready(s, "face")
            photo = (
                self.photos[i]
                if angle_at is not None and f >= angle_at
                else self.plain[i]
            )
            at = max(contact(s), s["photo"]["frame"], s.get("take", 0))
            if s.get("focus"):
                if i == 0 and f < at:
                    im.paste(self.guide, dest)
                elif i > 0 and f < at:
                    # Keep one visibly historical photo until current contact. Never flash the intro.
                    previous = self.plain[i - 1].copy()
                    caption = ImageDraw.Draw(previous)
                    caption.rectangle((0, 0, previous.width, 63), fill=C["paper"])
                    txt(caption, 0, 12, "上拍实帧", 32, "muted")
                    paste_fade(im, previous, dest, 0.76)
                if state["lead"] and lead_at(s) < s["note"]["from"]:
                    paste_fade(im, self.leads[i], xy, (f - lead_at(s) + 1) / self.fade)
            paste_fade(
                im,
                photo,
                dest,
                (1 if s.get("focus") and f >= at else (f - at + 1) / self.fade),
            )
            if state["copy"]:
                paste_fade(
                    im, self.cards[i], xy, (f - s["note"]["from"] + 1) / self.fade
                )
        if state["history"]:
            # De-emphasise the finished shot without removing its result mid-read.
            for corner, size in (
                (xy, L["copy"][2:]),
                (dest, [L["detail"][2], L["detail"][3] + 64]),
            ):
                x, y = corner
                w, h = size
                area = im.crop((x, y, x + w, y + h))
                im.paste(
                    Image.blend(area, Image.new("RGB", (w, h), C["paper"]), 0.20),
                    corner,
                )
        im.paste(self.table(state["page"], active, state["values"]), L["table"][:2])
        if state["points"]:
            diff = f - landed(self.shots[state["points"][-1]])
            m = self.chart(state["points"], diff + 1 if diff < 16 else 0)
            im.paste(m, L["court"][:2], m)
        return im


def layout_example():
    """Offline, synthetic guide to the current layout. Never a source of observations."""
    im = Image.new("RGB", L["canvas"], C["paper"])
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((52, 56, 59, 93), 3, fill=C["green"])
    txt(d, 80, 54, "排版示意", 42, "ink")
    for x, word, color in ((449, "肩", "#b35326"), (594, "髋", "#207960")):
        txt(d, x, 59, word, 34, color)
        d.line((x + 45, 77, x + 80, 77), color, 4)
        d.ellipse((x + 75, 72, x + 85, 82), fill=color)
    for k in range(10):
        d.line(
            (82 + k * 23, 116, 95 + k * 23, 116),
            C["green" if k <= 5 else "rule"],
            4 if k == 5 else 2,
        )

    # Use real panel renderers over an illustrated court, never a personal frame.
    scene = Image.new("RGB", L["main"][2:], "#a9cfc4")
    g = ImageDraw.Draw(scene)
    g.rectangle((0, 108, 1080, 267), fill="#224843")
    for x in range(0, 1080, 130):
        g.line((x, 108, x, 267), "#366359", 4)
    g.rectangle((0, 267, 1080, 528), fill="#4b7972")
    g.polygon(
        [(327, 276), (1080, 276), (1080, 528), (907, 528)],
        "#ad6547",
        outline="#fae4c3",
        width=4,
    )
    g.line((588, 389, 1080, 374), "#fae4c3", 4)
    for x in range(827, 1081, 11):
        g.line((x, 195 - (x - 827) // 9, x, 298 + (x - 827) // 3), C["deep"], 2)
    g.line((827, 195, 1080, 167), C["bone"], 7)
    g.line((827, 185, 827, 305), C["deep"], 8)
    g.ellipse((58, 419, 304, 445), fill="#29574c")

    def segment(pts, color, width):
        g.line(pts, color, width, joint="curve")
        for x, y in pts:
            r = width // 2
            g.ellipse((x - r, y - r, x + r, y + r), color)

    skin = "#e2aa75"
    for a, b, c in [
        ((169, 279), (142, 357), (87, 419)),
        ((201, 281), (235, 343), (254, 417)),
    ]:
        segment([a, b, c], skin, 24)
        segment([a, ((a[0] + b[0]) // 2, (a[1] + b[1]) // 2)], "#132e37", 49)
        segment([c, (c[0] + 31, 424)], C["bone"], 16)
    g.polygon([(155, 165), (247, 182), (219, 285), (144, 273)], "#eaf2d6")
    g.ellipse((171, 102, 222, 164), skin)
    g.pieslice((167, 95, 220, 156), 180, 360, C["deep"])
    g.line((166, 126, 235, 123), C["deep"], 8)
    segment([(231, 192), (277, 216), (300, 167)], skin, 20)
    segment([(158, 184), (236, 217), (151, 148)], skin, 21)
    g.line((151, 148, 125, 106), C["bone"], 8)
    g.ellipse((65, 45, 138, 119), outline="#fbb979", width=6)
    segment([(158, 184), (231, 192)], "#ff9559", 7)
    segment([(156, 269), (211, 280)], C["jade"], 7)
    g.line(
        [(365 + 55 * i, round(224 - 17 * i + 0.62 * i * i)) for i in range(12)],
        C["honey"],
        5,
    )
    g.ellipse((959, 101, 981, 123), "#e4ff6e")
    im.paste(scene, L["main"][:2])
    points = [(-2, 7), (2, 9), (1, 8), (-1, 10), (-2, 8)]
    plate = history_plate(
        points,
        len(points),
        0,
        *L["court"][2:],
        font(53),
        font(55, True),
        count_label="05",
    )
    im.paste(plate, L["court"][:2], plate)
    base = L["main"][1] + L["main"][3]
    d.line((52, base + 4, 1028, base + 4), fill=C["rule"], width=2)
    txt(d, 52, base + 26, "06", 60, "green", digit=True)
    txt(d, 68 + font(60, True).getlength("06"), base + 40, "/ 10", 28, "muted")
    im.paste(
        card(["球高，别只看拍面。", "拍头也在向上挥，", "球高出网带两米。"]),
        L["copy"][:2],
    )
    photo = Image.new("RGB", (L["photo_width"], L["detail"][3]), "#204340")
    p = ImageDraw.Draw(photo)
    p.ellipse((100, 12, 194, 183), outline=C["honey"], width=6)
    p.line((147, 180, 147, 223), C["bone"], 7)
    for dy in range(-65, 66, 13):
        r = round(43 * math.sqrt(1 - (dy / 80) ** 2))
        p.line((147 - r, 98 + dy, 147 + r, 98 + dy), C["sub"], 2)
    for dx in range(-32, 33, 8):
        h = round(80 * math.sqrt(1 - (dx / 44) ** 2))
        p.line((147 + dx, 98 - h, 147 + dx, 98 + h), C["sub"], 1)
    photo = photo.rotate(
        9, resample=Image.Resampling.BICUBIC, center=(147, 98), fillcolor="#204340"
    )
    ImageDraw.Draw(photo).ellipse((195, 79, 231, 115), fill="#e4ff6e")
    panel = detail(photo, 9, example=True)
    im.paste(panel, (L["detail"][0], L["detail"][1] - 64))
    values = [
        ["0.8", "−5", "10", "1.0", "7–9"],
        ["0.9", "−9", "11", "1.3", "8–10"],
        ["1.0", "+3", "12", "1.6", "9–11"],
        ["1.1", "−7", "13", "1.9", "9–11"],
        ["1.2", "+6", "14", "1.0", "8–10"],
        ["0.8", "+9", "15", "2.0", ""],
    ] + [[""] * 5 for _ in range(4)]
    im.paste(axis([{}] * 10, 0, 5, values), L["table"][:2])
    return im
