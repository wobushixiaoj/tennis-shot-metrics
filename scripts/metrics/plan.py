"""Bindings use decoded source-frame indices. A value and its reveal belong to the same shot."""

from pathlib import Path
from hashlib import sha256
import json, math
from bisect import bisect_right
from .face_dial import face_read

# Keep the old identifier readable without rewriting archived evidence.
PLAN_SCHEMA = "tennis-metrics/1"
READABLE_SCHEMAS = (PLAN_SCHEMA, "tennis-shot-metrics/1")
ROOT = Path(__file__).resolve().parents[2]
LAYOUT = json.loads((ROOT / "assets/layout.json").read_text(encoding="utf8"))
NAMES = [r[0] for r in LAYOUT["rows"]]
EVENTS = ("opponent_contact", "preparation", "bounce", "player_contact")


def digest(path):
    h = sha256()
    with Path(path).open("rb") as f:
        for chunk in iter(lambda: f.read(1024**2), b""):
            h.update(chunk)
    return h.hexdigest()


def write(path, obj):
    Path(path).write_text(
        json.dumps(obj, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
        encoding="utf8",
    )


def read(path):
    return json.loads(Path(path).read_text(encoding="utf8"))


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def number(n):
    return type(n) in (int, float) and math.isfinite(n)


def text(s):
    return isinstance(s, str) and s.strip() and "\n" not in s


# Type describes the near player's return. A serve received after a bounce
# still belongs to the groundstroke path.
KINDS = {"forehand": "正手", "backhand": "反手", "groundstroke": "落地球（正反手不清）"}
HANDS = {"right": "右手", "left": "左手", "unknown": "持拍手不清"}
GRIPS = {"one_handed": "单手", "two_handed": "双手", "unknown": "握法不清"}
STYLES = {"drive": "抽击", "slice": "切削", "unknown": ""}
UNSUPPORTED = {
    "serve": "本人发球没有对方来球",
    "volley": "本人截击在来球落地前触球",
    "overhead": "高压球需要单独的判据",
}


def stroke_label(shot):
    spec = shot.get("stroke")
    if spec is None:
        return "未记录"
    kind = KINDS[spec["kind"]]
    grip = GRIPS[spec["grip"]]
    if spec["kind"] == "backhand" and spec["grip"] != "unknown":
        kind = "单反" if spec["grip"] == "one_handed" else "双反"
    elif spec["grip"] != "one_handed":
        kind += f"（{grip}）"
    return "·".join(filter(None, [HANDS[spec["hand"]], kind, STYLES[spec["style"]]]))


def check_strokes(shots):
    # Older plans have no stroke metadata anywhere. Never mix old defaults
    # into a newly annotated rally, including a missing entry in the middle.
    if all(
        "stroke" not in shot and not shot.get("tracks", {}).get("other_arm")
        for shot in shots
    ):
        return
    for i, shot in enumerate(shots, 1):
        spec = shot.get("stroke")
        label = f"第{i}拍 "
        require(isinstance(spec, dict), label + "缺拍型记录")
        kind = spec.get("kind")
        if kind in UNSUPPORTED:
            raise ValueError(
                label + UNSUPPORTED[kind] + "，暂不支持完整落地球复盘，请单列该拍"
            )
        require(kind in KINDS, label + "请先核对是否落地后回击，再记录拍型")
        for key, options in (("hand", HANDS), ("grip", GRIPS), ("style", STYLES)):
            require(spec.get(key) in options, label + "拍型字段无效 " + key)
        require(text(spec.get("basis")), label + "缺拍型依据或不确定原因")
        tracks = shot.get("tracks", {})
        if tracks.get("other_arm"):
            require(
                spec["grip"] == "two_handed", label + "第二条持拍臂轨迹仅用于双手击球"
            )


def blank():
    return {
        "stroke": {
            "kind": None,
            "hand": "unknown",
            "grip": "unknown",
            "style": "unknown",
            "basis": "",
        },
        "events": {k: {"frame": None, "interval": [], "basis": ""} for k in EVENTS},
        "observation": "",
        "note": {"lines": [], "from": None, "uses": []},
        "photo": {"frame": None, "center": [], "width": None},
        "crossing": None,
        "landing": None,
        "metrics": {k: {"missing": ""} for k in NAMES},
        "pose": [],
        "tracks": {"arm": [], "other_arm": [], "leg": [], "racket": [], "ball": []},
    }


def contact(s):
    return s["events"]["player_contact"]["frame"]


def display(k, v):
    if v is None:
        return ""
    if k == "face":
        return "近直" if v == "near" else face_read(v)
    if k == "depth" and isinstance(v, list):
        return "–".join(f"{x:g}" for x in v)
    if k == "launch":
        return str(round(v))
    if k == "clearance" and 0 < v < 0.05:
        return "<0.1"
    return f"{v:.1f}"


def ready(s, k):
    x = s["metrics"][k]
    if "value" in x:
        return x["from"]
    return None


def values(s, f):
    return tuple(
        (
            display(k, s["metrics"][k]["value"])
            if ready(s, k) is not None and f >= ready(s, k)
            else ""
        )
        for k in NAMES
    )


def landed(s):
    pt = s.get("landing")
    return pt.get("from", pt["frame"]) if pt and pt.get("court") is not None else None


def frame_state(shots, f):
    # New plans can reveal a supported movement before the contact photo.
    current = (
        bisect_right(
            [
                (
                    min(contact(s), s["note"].get("lead_from", s["note"]["from"]))
                    if s.get("focus")
                    else max(contact(s), s["photo"]["frame"], s.get("take", 0))
                )
                for s in shots
            ],
            f,
        )
        - 1
    )
    history = (
        current >= 0
        and current + 1 < len(shots)
        and bool(shots[current].get("focus"))
        and f
        >= max(
            shots[current]["note"]["from"],
            shots[current + 1]["events"]["preparation"]["frame"],
        )
    )
    active = bisect_right([contact(s) for s in shots], f) - 1
    if current >= 0 and shots[current].get("focus"):
        active = current
    per = LAYOUT["columns_per_page"]
    # The ending retains its own photo and copy, without five unscored cells
    # or a new blank page when it follows a full table.
    count = len(shots) - int(bool(shots[-1].get("coda")))
    lo = max(0, min(active, count - 1)) // per * per

    def visible_cells(s):
        row = list(values(s, f))
        for i, k in enumerate(NAMES):
            m = s["metrics"][k]
            frames = m.get("recheck", {}).get("frames", [])
            if "missing" in m and frames and f >= max(contact(s), max(frames)):
                row[i] = "未测"
        return tuple(row)

    return {
        "current": current,
        "history": history,
        "lead": current >= 0
        and shots[current]["note"].get("lead_from", shots[current]["note"]["from"])
        <= f,
        "active": active,
        "page": lo,
        "copy": current >= 0 and shots[current]["note"]["from"] <= f,
        "values": tuple(visible_cells(s) for s in shots[lo : min(count, lo + per)]),
        "points": tuple(
            i for i, s in enumerate(shots) if landed(s) is not None and landed(s) <= f
        ),
    }


def camera(keys, f):
    j = bisect_right([k[0] for k in keys], f)
    if j in (0, len(keys)):
        return keys[0 if j == 0 else -1][1:]
    a, b = keys[j - 1 : j + 1]
    t = (f - a[0]) / (b[0] - a[0])
    u = t * t * (3 - 2 * t)
    return [round(x + (y - x) * u) for x, y in zip(a[1:], b[1:])]


def validate(p, identity):
    require(
        p.get("schema") in READABLE_SCHEMAS and p.get("source") == identity,
        "素材或计划格式不匹配，请重新绑定原片",
    )
    w, h, n = identity["width"], identity["height"], identity["frames"]
    if "audio_alignment" in p:
        audio = p["audio_alignment"]
        require(
            isinstance(audio, dict)
            and number(audio.get("lag_seconds"))
            and abs(audio["lag_seconds"]) < n / identity["fps"]
            and text(audio.get("basis")),
            "音画校正须有本片时差与依据",
        )

    def frame(f):
        return type(f) == int and 0 <= f < n

    def point(v):
        return (
            isinstance(v, list)
            and len(v) == 2
            and all(map(number, v))
            and 0 <= v[0] < w
            and 0 <= v[1] < h
        )

    require(text(p.get("title")) and len(p["title"]) <= 12, "需简短片名")
    require(p.get("camera"), "请确定保留人、脚、拍和过网的取景")
    last = -1
    for f, x, y, width in p["camera"]:
        require(
            frame(f)
            and f > last
            and all(type(v) == int for v in [x, y, width])
            and x >= 0
            and y >= 0
            and width > 0
            and x + width <= w
            and y + round(width * LAYOUT["main"][3] / LAYOUT["main"][2]) <= h,
            "取景越界或时序错误",
        )
        last = f
    shots = p.get("shots")
    require(shots, "逐拍记录为空")
    check_strokes(shots)
    prev = -1
    for i, s in enumerate(shots):
        label = f"第{i+1}拍 "

        def need(ok, why):
            require(ok, label + why)

        events = s.get("events", {})
        for k in EVENTS:
            ev = events.get(k, {})
            iv = ev.get("interval", [])
            f = ev.get("frame")
            need(
                frame(f)
                and len(iv) == 2
                and all(map(frame, iv))
                and iv[0] <= f <= iv[1]
                and text(ev.get("basis")),
                "未解决的事件 " + k,
            )
        opp, prep, bounce, t = [events[k]["frame"] for k in EVENTS]
        need(
            prev < opp < bounce < t and prev < prep <= t,
            "检查来球、准备与触球的原片时钟",
        )
        prev = t
        end = contact(shots[i + 1]) if i + 1 < len(shots) else n
        need(frame(end) or end == n, "下一拍触球缺失")
        need(text(s.get("observation")), "缺逐拍观察")
        photo = s.get("photo", {})
        iv = events["player_contact"]["interval"]
        need(
            frame(photo.get("frame")) and iv[0] <= photo["frame"] <= iv[1],
            "特写需使用触球区间原帧",
        )
        need(
            point(photo.get("center"))
            and number(photo.get("width"))
            and 2 <= photo["width"] <= w
            and photo["width"] * LAYOUT["detail"][3] / LAYOUT["photo_width"] <= h,
            "特写裁框不合法",
        )
        if "rim" in photo:
            need(
                len(photo["rim"]) == 3
                and all(point(v) for v in photo["rim"][:2])
                and number(photo["rim"][2])
                and photo["rim"][2] > 0,
                "拍框标记无效",
            )
        cross = s.get("crossing")
        land = s.get("landing")
        for ob in [cross, land]:
            if ob is None:
                continue
            need(
                frame(ob.get("frame"))
                and t < ob["frame"] < end
                and point(ob.get("ball"))
                and text(ob.get("basis")),
                "回球证据或球心无效",
            )
        if cross and "tape" in cross:
            need(point(cross["tape"]), "网带坐标无效")
        if land:
            need(not cross or land["frame"] > cross["frame"], "首跳必须晚于过网")
            need(
                frame(land.get("from", land["frame"]))
                and land["frame"] <= land.get("from", land["frame"]) < end,
                "首跳显示时间错误",
            )
            if land.get("court") is not None:
                need(
                    len(land["court"]) == 2
                    and all(map(number, land["court"]))
                    and land["court"][1] >= 0,
                    "落点必须为对场坐标",
                )
        for k in NAMES:
            v = s.get("metrics", {}).get(k, {})
            if "value" not in v:
                need(text(v.get("missing")), "缺测原因未说明 " + k)
                continue
            need(
                "missing" not in v
                and text(v.get("basis"))
                and frame(v.get("from"))
                and t <= v["from"] < end,
                k + " 依据或显示时间缺失",
            )
            value = v["value"]
            if k == "face" and "sample_frame" in v:
                need(
                    frame(v["sample_frame"])
                    and v["sample_frame"] == photo["frame"]
                    and v["from"] >= v["sample_frame"],
                    "拍面估角须绑定同一张近触球原帧，不能提前显示",
                )
            if k == "face" and value == "near":
                continue
            if k == "depth" and isinstance(value, list):
                need(
                    len(value) == 2
                    and all(map(number, value))
                    and 0 <= value[0] < value[1],
                    "球深区间无效",
                )
            else:
                need(
                    number(value)
                    and (k not in ("height", "depth") or value >= 0)
                    and (k not in ("face", "launch") or abs(value) <= 90),
                    k + " 数值错误",
                )
            if k == "launch":
                need(v["from"] > t, "出球仰角需要离拍后的观测")
            if k == "clearance":
                need(
                    cross and cross.get("tape") and v["from"] >= cross["frame"],
                    "球高不能早于实球过网，须有当地网带",
                )
            if k == "depth":
                need(land and v["from"] >= land["frame"], "球深必须来自回球首跳")
                if land.get("court") is not None:
                    need(v["from"] == landed(s), "小场与球深未同步")
                    depth = land["court"][1]
                    need(
                        (
                            value[0] <= depth <= value[1]
                            if isinstance(value, list)
                            else abs(depth - value) < 0.11
                        ),
                        "球深与小场落点不符",
                    )
        note = s["note"]
        need(
            isinstance(note.get("lines"), list)
            and 1 <= len(note["lines"]) <= 3
            and all(text(x) for x in note["lines"]),
            "一条判断，最多两行说明",
        )
        take = s.get("take", t)
        need(
            frame(take)
            and t <= take < end
            and frame(note["from"])
            and max(t, take, photo["frame"]) <= note["from"] < end,
            "点评显示时刻不合法",
        )
        need(isinstance(note.get("uses"), list), "note.uses 应列出引用的读数")
        for field in note["uses"]:
            need(
                field in NAMES
                and ready(s, field) is not None
                and ready(s, field) <= note["from"],
                "点评依赖的读数未到 " + field,
            )
        step = s.get("body_stride", 1)
        need(
            type(step) == int and 1 <= step <= max(1, round(identity["fps"] / 20)),
            "检查身体采样步长",
        )
        prev_pose = -1
        for fr, q in s.get("pose", []):
            need(
                frame(fr)
                and prev_pose < fr < end
                and fr >= min(prep, opp)
                and len(q) == 17
                and all(v is None or point(v) for v in q),
                "姿态时间或坐标无效",
            )
            prev_pose = fr
        need(isinstance(s.get("turn_xz", []), list), "转动估计须按原帧提供")
        if s.get("turn_xz"):
            need(text(s.get("turn_basis")), "转动估计需注明姿态模型、原帧与核对方法")
            available = dict(s.get("pose", []))
            prev_turn = -1
            for row in s["turn_xz"]:
                need(
                    isinstance(row, list)
                    and len(row) == 5
                    and frame(row[0])
                    and prev_turn < row[0]
                    and row[0] in available,
                    "肩髋估计须对应本拍原帧，按帧递增",
                )
                prev_turn = row[0]
                need(
                    all(
                        pt is None
                        or (
                            available[row[0]][j] is not None
                            and isinstance(pt, list)
                            and len(pt) == 2
                            and all(number(n) for n in pt)
                        )
                        for j, pt in zip((5, 6, 11, 12), row[1:])
                    ),
                    "遮挡或无效肩髋不能计算转动",
                )
        for name, track in s.get("tracks", {}).items():
            need(name in ("arm", "other_arm", "leg", "racket", "ball"), "轨迹类型无效")
            prev_f = -1
            for row in track:
                need(
                    len(row) == (5 if name in ("arm", "other_arm", "leg") else 3)
                    and frame(row[0])
                    and prev_f < row[0] < end
                    and point(row[1:3])
                    and (len(row) == 3 or point(row[3:5])),
                    name + " 轨迹无效",
                )
                need(row[0] >= (t if name == "ball" else min(opp, prep)), "轨迹串拍")
                prev_f = row[0]
        if s.get("coda"):
            need(
                i == len(shots) - 1 and i > 0 and text(s.get("coda_reason")),
                "仅末次非评估收尾可省点评，须有原因",
            )
    return len(shots) * len(EVENTS)
