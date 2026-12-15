"""Check that a rendered comparison has observable inputs. Never score the stroke."""

import numpy as np
from .torso import audit_axes
from .plan import NAMES, contact, text
from .stroke_evidence_clock import observed_segments

LAYERS = dict(
    arm="持拍臂", leg="腿部", racket="拍心", ball="出球", shoulders="肩线", hips="髋线"
)


def calibration(plan):
    """A floor mapping cannot justify a measurement above the floor."""
    data = plan.get("camera_calibration") or {}
    if not isinstance(data, dict):
        return "missing"
    try:

        def matrix(name):
            a = np.asarray(data[name], float)
            if (
                a.shape != (3, 3)
                or not np.isfinite(a).all()
                or np.linalg.matrix_rank(a) != 3
            ):
                raise ValueError(name)
            return a

        if "ground_homography" in data and "K" not in data:
            matrix("ground_homography")
            return "ground"
        k, r = matrix("K"), matrix("R")
        t = np.asarray(data["t"], float)
        if (
            t.shape == (3,)
            and np.isfinite(t).all()
            and min(k[0, 0], k[1, 1]) > 0
            and np.linalg.det(r) > 0
            and np.allclose(r.T @ r, np.eye(3), atol=1e-4)
        ):
            return "camera"
    except (KeyError, TypeError, ValueError, OverflowError, np.linalg.LinAlgError):
        pass
    return "missing"


def layer_windows(s, fps, end):
    t = contact(s)
    left = min(s["events"][key]["frame"] for key in ("opponent_contact", "preparation"))
    stop = min(end - 1, t + int(0.18 * fps))
    return {
        "arm": (left, stop),
        "leg": (left, stop),
        "racket": (max(left, t - int(0.22 * fps)), min(end - 1, t + 1)),
        "ball": (t, (s.get("crossing") or {}).get("frame", end - 1)),
    }


def segments(s, key, bounds):
    """Count only pairs the renderer can join, including alternate visible pose edges."""
    lo, hi = bounds
    stride = s.get("body_stride", 1) if key in ("arm", "leg") else 1
    tracks = s.get("tracks", {})
    spec = s.get("stroke") or {}
    double = spec.get("grip") == "two_handed"
    names = ("arm", "other_arm") if key == "arm" and double else (key,)
    samples = [[row[0] for row in tracks.get(k, [])] for k in names]
    if key in ("leg", "arm"):
        edges = (
            [(13, 15), (14, 16)]
            if key == "leg"
            else [
                edge
                for hand, edge in [("left", (7, 9)), ("right", (8, 10))]
                if double or spec.get("hand") == hand
            ]
        )
        for a, b in edges:
            samples.append(
                [
                    f
                    for f, pose in s.get("pose", [])
                    if pose[a] is not None and pose[b] is not None
                ]
            )
    return len(
        {
            pair
            for frames in samples
            for pair in observed_segments(frames, hi, lo, hi, stride)
        }
    )


def reviewed(proof, lo, hi):
    if not isinstance(proof, dict) or not text(proof.get("method")):
        return False
    frames = proof.get("frames")
    return (
        isinstance(frames, list)
        and all(type(f) is int and lo <= f <= hi for f in frames)
        and len(set(frames)) >= min(2, hi - lo + 1) > 0
    )


def assess(plan):
    mode = calibration(plan)
    issues, layers, pairs, missing, unpaired = [], [], [], [], []
    shots = plan["shots"]
    for i, s in enumerate(shots):
        if s.get("coda"):
            continue
        n = i + 1
        metrics = s["metrics"]
        measured = {
            k for k in NAMES if "value" in metrics[k] and metrics[k]["value"] != "near"
        }
        if measured & {"height", "face", "launch", "clearance"} and mode != "camera":
            issues.append(f"第{n}拍 缺有效相机标定 K、R、t，地面映射不能支撑空中读数")
        elif (
            "depth" in measured or (s.get("landing") or {}).get("court") is not None
        ) and mode == "missing":
            issues.append(f"第{n}拍 落区需地面映射或相机标定")
        if (
            "face" in measured
            and metrics["face"].get("sample_frame") != s["photo"]["frame"]
        ):
            issues.append(f"第{n}拍 拍面估角未绑定特写原帧 sample_frame")
        if any("missing" in metrics[k] for k in NAMES):
            missing.append(n)
        # A qualitative near-vertical face is an observation, not a numerical angle.
        if (
            measured & {"height", "face"} or metrics["face"].get("value") == "near"
        ) and measured & {"launch", "clearance", "depth"}:
            pairs.append(n)
        else:
            unpaired.append(n)
        end = contact(shots[n]) if n < len(shots) else plan["source"]["frames"]
        windows = layer_windows(s, plan["source"]["fps"], end)
        checks = s.get("track_recheck", {})
        if not isinstance(checks, dict):
            issues.append(f"第{n}拍 track_recheck 应按轨迹类型记录")
            checks = {}
        for key, bounds in windows.items():
            count = segments(s, key, bounds)
            proof = checks.get(key)
            row = dict(shot=n, key=key, segments=count, window=list(bounds))
            if count == 0:
                row["recheck"] = proof
                row["needs_review"] = not reviewed(proof, *bounds)
                if row["needs_review"]:
                    issues.append(
                        f"第{n}拍 {LAYERS[key]}无连续观测，补查 F{bounds[0]}–{bounds[1]}"
                    )
            layers.append(row)
        if plan.get("run"):
            for row in audit_axes(plan, s):
                lo, hi = row["window"]
                key = row["key"]
                complete = row["longest"] >= 3
                row.update(
                    shot=n, segments=max(row["longest"] - 1, 0), incomplete=not complete
                )
                if not complete:
                    proof = checks.get(key)
                    row["recheck"] = proof
                    # One per-axis log may span both sampling bands. Validate the
                    # whole log against this shot, then require evidence per gap.
                    valid = reviewed(
                        proof, s["events"]["preparation"]["frame"], contact(s)
                    )
                    row["needs_review"] = not (
                        valid
                        and reviewed(
                            dict(
                                proof,
                                frames=[f for f in proof["frames"] if lo <= f <= hi],
                            ),
                            lo,
                            hi,
                        )
                    )
                    if row["needs_review"]:
                        issues.append(
                            f"第{n}拍 {LAYERS[key]}成片连续可见不足 3 帧，查 F{lo}–{hi} 的两端、遮挡和裁框"
                        )
                layers.append(row)
    gaps = [r for r in layers if r["segments"] == 0 or r.get("incomplete")]
    if issues:
        level = "pending"
    elif not pairs or not any(
        r["segments"] and not r.get("incomplete") for r in layers
    ):
        level = "diagnostic"
    elif gaps or missing:
        level = "limited"
    else:
        level = "paired"
    return dict(
        level=level,
        calibration=mode,
        issues=issues,
        layers=layers,
        paired=pairs,
        unpaired=unpaired,
        missing_metrics=missing,
    )


LABELS_BY_LEVEL = {
    "pending": "待补证",
    "diagnostic": "仅诊断",
    "limited": "部分可测",
    "paired": "逐拍可对照",
}


def describe(result):
    title = LABELS_BY_LEVEL[result["level"]]
    msg = f"{title}。有触球与回球对照 {len(result['paired'])} 拍。"
    if result["unpaired"]:
        msg += "缺少一侧读数的拍次 " + "、".join(map(str, result["unpaired"])) + "。"
    gaps = sorted(
        {
            f"第{r['shot']}拍{LAYERS[r['key']]}"
            for r in result["layers"]
            if not r["segments"] or r.get("incomplete")
        }
    )
    if gaps:
        msg += "连续观测不足 " + "、".join(gaps) + "。"
    return msg
