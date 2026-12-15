"""Source-bound visual cues, timing and measurement checks for new runs."""

import math
from .torso import audit_axes, AXES, history, paired_change
import numpy as np
from .plan import contact, ready, require, text, LAYOUT, camera

# COCO indices are anatomical, independent of camera orientation.
JOINTS = dict(
    left_foot=(13, 15),
    right_foot=(14, 16),
    left_arm=(7, 9),
    right_arm=(8, 10),
    shoulders=(5, 6),
    hips=(11, 12),
)


def focus_points(s):
    cue = s.get("focus", {})
    target = cue.get("target")
    if target not in JOINTS:
        return {}
    lo, hi = cue["window"]
    a, b = JOINTS[target]
    pose = {f: q for f, q in s.get("pose", []) if lo <= f <= hi}
    side, _, part = target.partition("_")
    track = None
    if part == "foot" and s.get("leg_side") == side:
        track = "leg"
    if part == "arm" and s["stroke"]["hand"] in ("left", "right"):
        track = "arm" if s["stroke"]["hand"] == side else "other_arm"
    samples = {
        f: pts
        for f, *pts in s["tracks"].get(track, [])
        if lo <= f <= hi and f not in pose
    }
    samples.update({f: q[a] + q[b] for f, q in pose.items() if q[a] and q[b]})
    return samples


def sampled_frame(points, f, step):
    return next((k for k in range(f, f - step, -1) if k in points), None)


def lead_at(s):
    return s["note"].get("lead_from", s["note"]["from"])


def check_focus(p, i):
    shots = p["shots"]
    s = shots[i]
    if s.get("coda"):
        return

    def need(ok, msg):
        require(ok, f"第{i+1}拍 " + msg)

    cue = s.get("focus")
    need(
        isinstance(cue, dict) and text(cue.get("why")),
        "focus.why 须说明画面如何支持判断及回球结果或排除的误解",
    )
    target = cue.get("target")
    need(
        target in (*JOINTS, "face", "ball", "landing", "contact"),
        "请按本拍选择 focus.target",
    )
    w = cue.get("window")
    need(
        isinstance(w, list) and len(w) == 2 and all(type(f) is int for f in w),
        "请填 focus.window 起止原帧",
    )
    lo, hi = w
    note = s["note"]
    lead = lead_at(s)
    t = contact(s)
    start = min(s["events"][k]["frame"] for k in ("preparation", "opponent_contact"))
    end = contact(shots[i + 1]) if i + 1 < len(shots) else p["source"]["frames"]
    need(start <= lo <= hi < end, "重点窗口越界")
    need("take" not in s, "新任务用 lead_from 和 from 控制节奏，特写随实际触球帧切换")
    need("stroke" in s, "需逐拍确认拍型")
    need(isinstance(note.get("lead_uses", []), list), "lead_uses 需为列表")
    need(type(lead) is int and start <= lead <= note["from"], "首句早于本拍或晚于结果")
    if i:
        need(lead > shots[i - 1]["note"]["from"], "首句抢占上一拍尚未显示的结果")
    if lead < note["from"]:
        need(
            len(note["lines"]) > 1 and isinstance(note.get("lead_uses"), list),
            "提前首句要有后文和 lead_uses",
        )
    for k in note.get("lead_uses", []):
        need(
            k in note["uses"] and ready(s, k) is not None and ready(s, k) <= lead,
            "首句使用了未到的读数 " + k,
        )
    if target in JOINTS:
        next_prep = (
            shots[i + 1]["events"]["preparation"]["frame"]
            if i + 1 < len(shots)
            else end
        )
        need(
            hi < next_prep and lo <= lead <= hi,
            "身体重点须与首句同拍同窗，不能延续到下一拍准备",
        )
        samples = focus_points(s)
        stride = s.get("body_stride", 1)
        # Inspect actual visible coordinates, including the source-to-canvas crop.
        frames = set()
        skeleton = dict(s.get("pose", []))
        for f, pts in samples.items():
            x, y, width = camera(p["camera"], f)
            height = round(width * LAYOUT["main"][3] / LAYOUT["main"][2])
            if all(
                x <= u < x + width and y <= v < y + height
                for u, v in (pts[:2], pts[2:])
            ):
                if target in AXES:

                    def project(v):
                        return (np.asarray(v) - [x, y]) * np.divide(
                            LAYOUT["main"][2:], [width, height]
                        )

                    if (
                        len(
                            history(
                                skeleton, f, stride, target, project, p["source"]["fps"]
                            )
                        )
                        < 2
                        or f > t + 0.2 * p["source"]["fps"]
                    ):
                        continue
                frames.add(f)
        # Raw samples can fall entirely between encoded frames, especially at 120 fps.
        rate = p["source"]["fps"] * LAYOUT["speed"] / LAYOUT["fps"]
        visible = []
        for index in range(math.floor(lead / rate), math.ceil((hi + 1) / rate) + 1):
            f = round(index * rate)
            if lead <= f <= hi:
                k = sampled_frame(frames, f, stride)
                if k is not None and (k + stride in frames or k - stride in frames):
                    visible.append(f)
        need(
            len(visible) >= 2
            and visible[-1]
            >= lead + round(p["source"]["fps"] * LAYOUT["transition_seconds"] / 2),
            f"{target} 在首句附近无连续可见证据，请核对左右、遮挡、裁切和时间",
        )
    elif target in ("face", "contact"):
        need(
            lo <= s["photo"]["frame"] <= hi and lead >= max(t, s["photo"]["frame"]),
            "特写判断需等到本拍原帧",
        )
        if target == "face":
            need(
                ready(s, "face") is not None and lead >= ready(s, "face"),
                "拍面方向尚未确认",
            )
    elif target == "landing":
        land = s.get("landing") or {}
        need(
            land.get("court") is not None
            and lo <= land["frame"] <= hi
            and lead >= land.get("from", land["frame"]),
            "落点判断须等到回球首跳确认",
        )
    else:
        pts = [r[0] for r in s["tracks"]["ball"] if lo <= r[0] <= hi]
        need(
            t <= lo <= lead <= hi and any(b == a + 1 for a, b in zip(pts, pts[1:])),
            "球路重点须有同一球的连续观测",
        )


def face_review(p, s):
    """Report variation between exposures separately from within-frame mark sensitivity."""
    from measure import Camera

    face = s["metrics"]["face"]
    sample = s["photo"]["frame"]
    if "value" in face:
        require(face["from"] >= sample, "拍面不能早于实帧")
    row = dict(offset=sample - contact(s), sample=sample)
    value = face.get("value")
    if value is None or value == "near":
        return dict(row, status="未测" if value is None else "近直")
    window = face.get("window", [])
    require(
        isinstance(window, list)
        and all(isinstance(x, dict) and type(x.get("frame")) is int for x in window),
        "拍面窗口应按帧记录",
    )
    frames = [x["frame"] for x in window]
    require(
        all(f in frames for f in (contact(s) - 1, contact(s), contact(s) + 1))
        and sample in frames,
        "数字拍面需用 face.window 记录触球前、中、后三帧框沿和柄轴，含所选特写",
    )
    require(
        all(
            0 <= f < p["source"]["frames"]
            and abs(f - contact(s)) <= max(1, abs(row["offset"]))
            for f in frames
        ),
        "拍面复核帧越界",
    )
    camera_model = Camera(p["camera_calibration"])
    measured = [x for x in window if "hoop" in x]
    require(
        len(set(frames)) == len(frames)
        and len(measured) >= 2
        and all("hoop" in x or text(x.get("missing")) for x in window),
        "缺失曝光须解释遮挡，至少两张可核对框沿",
    )
    for entry in measured:
        marks = entry["hoop"]
        require(
            isinstance(marks, list)
            and len(marks) == 8
            and all(
                0 <= m < p["source"]["height" if j in (1, 3, 7) else "width"]
                for j, m in enumerate(marks)
            ),
            "拍面标点须在原图内",
        )
    result = camera_model.window(measured)
    ranges = {o["frame"]: o.get("limits") for o in result}
    require(
        sum(bool(v) for v in ranges.values()) >= 2,
        "还需可核对的相邻拍框，检查遮挡或改为定性",
    )
    limits = ranges.get(sample)
    require(
        limits
        and limits[0] * limits[1] > 0
        and limits[0] - 0.5 <= value <= limits[1] + 0.5
        and value * limits[0] > 0,
        "所选帧的拍面方向或数值缺乏支持，核查标点，跨零时改为有依据的近直或未测",
    )
    change = any(v and v[0] * v[1] > 0 and v[0] * value < 0 for v in ranges.values())
    status = (
        "相邻帧开合不同"
        if change
        else (
            "邻帧不全"
            if len(measured) < len(window) or not all(ranges.values())
            else "所选帧估角"
        )
    )
    return dict(row, limits=ranges, status=status)


def review(p):
    rows = []
    for i, s in enumerate(p["shots"]):
        check_focus(p, i)
    for i, s in enumerate(p["shots"]):
        if s.get("coda"):
            continue
        try:
            face = face_review(p, s)
        except (KeyError, ValueError, TypeError) as e:
            raise ValueError(f"第{i+1}拍 请复核拍面和标定 {e}") from e
        note = s["note"]
        next_lead = lead_at(p["shots"][i + 1]) if i + 1 < len(p["shots"]) else None
        until = (
            min(next_lead, contact(p["shots"][i + 1]))
            if next_lead is not None
            else p["source"]["frames"]
        )
        seconds = (until - note["from"]) / p["source"]["fps"] / LAYOUT["speed"]
        if next_lead is None:
            seconds += LAYOUT["end_read_seconds"]
        axes = list(audit_axes(p, s))
        rows.append(
            dict(
                shot=i + 1,
                focus=s["focus"],
                lead=lead_at(s),
                full=note["from"],
                read_seconds=round(seconds, 2),
                lines=note["lines"],
                face=face,
                axes=axes,
                turn={k: paired_change(axes, k) for k in ("early", "late")},
            )
        )
    return rows
