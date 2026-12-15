"""Audit five reported quantities separately from raw timing and non-scored footage."""

from collections import Counter
from .quality import assess, reviewed
from .plan import LAYOUT, contact, require

LABELS = {key: label for key, label, *_ in LAYOUT["rows"]}


def status(metric):
    if "value" not in metric:
        return "missing"
    if metric["value"] == "near":
        return "qualitative"
    if isinstance(metric["value"], list):
        return "interval"
    return "estimate"


def coverage(plan):
    shots = plan["shots"]
    counts = Counter()
    fields = {k: Counter() for k in LABELS}
    gaps, excluded = [], []
    for i, shot in enumerate(shots, 1):
        if shot.get("coda"):
            excluded.append({"shot": i, "reason": shot["coda_reason"]})
            continue
        for key in LABELS:
            m = shot["metrics"][key]
            state = status(m)
            counts[state] += 1
            fields[key][state] += 1
            if state in ("missing", "qualitative"):
                gaps.append(
                    {
                        "shot": i,
                        "key": key,
                        "status": state,
                        "reason": m.get("missing") or m["basis"],
                        "recheck": m.get("recheck"),
                    }
                )
    report = {
        "scored": len(shots) - len(excluded),
        "excluded": excluded,
        "cells": sum(counts.values()),
        "counts": dict(counts),
        "fields": {k: dict(v) for k, v in fields.items()},
        "gaps": gaps,
    }
    report["quality"] = assess(plan)
    report["outstanding"] = outstanding(plan, report)
    if report["outstanding"]:
        report["quality"]["level"] = "pending"
    return report


def summary(report):
    c = Counter(report["counts"])
    return (
        f'{report["scored"]} 拍共 {report["cells"]} 项，'
        f'数值 {c["estimate"]}，区间 {c["interval"]}，仅定性 {c["qualitative"]}，'
        f'缺测 {c["missing"]}。收尾 {len(report["excluded"])} 拍单列。'
    )


def outstanding(plan, report):
    pending = []
    for item in report["gaps"]:
        proof = item.get("recheck") or {}
        if not isinstance(proof, dict):
            proof = {}
        frames = proof.get("frames", [])
        i = item["shot"] - 1
        s = plan["shots"][i]
        start = min(
            s["events"][key]["frame"] for key in ("preparation", "opponent_contact")
        )
        end = (
            contact(plan["shots"][i + 1])
            if i + 1 < len(plan["shots"])
            else plan["source"]["frames"]
        )
        key = item["key"]
        t = contact(s)
        if key in ("face", "height"):
            lo, hi = s["events"]["player_contact"]["interval"]
            valid = reviewed(proof, start, end - 1) and any(
                lo <= f <= hi for f in frames
            )
        else:
            # Inspect the actual flight, not just two frames at contact.
            cross = (s.get("crossing") or {}).get("frame")
            landing = (s.get("landing") or {}).get("frame")
            last = end - 1
            if i + 1 < len(plan["shots"]):
                last = min(
                    last, plan["shots"][i + 1]["events"]["opponent_contact"]["frame"]
                )
            lo = (cross or t) if key == "depth" else t
            hi = (cross or last) if key == "launch" else last
            event = {"depth": landing, "clearance": cross}.get(key)
            valid = (
                reviewed(proof, start, end - 1)
                and (
                    lo in frames
                    if hi <= lo
                    else len({f for f in frames if lo < f <= hi}) >= min(2, hi - lo)
                )
                and (event is None or min(frames) <= event <= max(frames))
            )
        if not valid:
            pending.append(f'第{i+1}拍的{LABELS[item["key"]]}')
    return pending


def check_delivery(plan, report):
    # Inspect the current plan even if a caller retained a pre-edit report.
    report = coverage(plan)
    pending = report["outstanding"]
    require(
        not pending,
        "请 Agent 查看补证图，补测或记录 recheck 后直接重试 deliver："
        + "、".join(pending),
    )
    require(
        any(k in report["counts"] for k in ("estimate", "interval")),
        "全片无可量化项，仅提供诊断及补拍建议",
    )

    result = report["quality"]
    require(not result["issues"], "需补证：" + "；".join(result["issues"]))
    return result


def windows(plan):
    """Choose where to LOOK, never assign event times from these offsets."""
    n = plan["source"]["frames"]
    for i, s in enumerate(plan["shots"]):
        if s.get("coda"):
            continue
        t = contact(s)
        end = contact(plan["shots"][i + 1]) if i + 1 < len(plan["shots"]) else n

        def around(at, left, right):
            return list(
                range(max(0, t if at > t else 0, at - left), min(end, at + right + 1))
            )

        for k in LABELS:
            if status(s["metrics"][k]) not in ("missing", "qualitative"):
                continue
            crop = None
            if k in ("height", "face"):
                frames = around(t, 3, 3)
                if k == "face":
                    x, y = s["photo"]["center"]
                    radius = max(40, round(s["photo"]["width"] * 0.85))
                    a, b = max(0, int(x) - radius), max(0, int(y) - radius)
                    crop = [
                        a,
                        b,
                        min(plan["source"]["width"] - a, 2 * radius),
                        min(plan["source"]["height"] - b, 2 * radius),
                    ]
            elif k == "launch":
                frames = around(t, 0, 9)
            else:
                obs = s.get("crossing" if k == "clearance" else "landing")
                if obs:
                    frames = around(obs["frame"], 5, 5)
                else:
                    start = (
                        (s.get("crossing") or {}).get("frame", t) if k == "depth" else t
                    )
                    stop = (s.get("landing") or {}).get("frame", end - 1)
                    if i + 1 < len(plan["shots"]):
                        stop = min(
                            stop,
                            plan["shots"][i + 1]["events"]["opponent_contact"]["frame"],
                        )
                    step = max(1, (stop - start + 22) // 23)
                    frames = sorted(set(range(start, stop + 1, step)) | {stop})
            yield i + 1, k, frames, crop
