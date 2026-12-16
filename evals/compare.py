"""Offline paired review of two sealed runs. Never infer accuracy from agreement."""

import sys
import json
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from metrics.plan import EVENTS, contact, require, read, digest
from metrics.editorial import review


def compare(first, second):
    require(first["source"] == second["source"], "只能核对同一原片")
    left, right = first["shots"], second["shots"]
    result = dict(counts=[len(left), len(right)], matched=[], unmatched=[])

    def match(a, b):
        x, y = (s["events"]["player_contact"]["interval"] for s in (a, b))
        return max(x[0], y[0]) <= min(x[1], y[1])

    seen = set()
    for i, s in enumerate(left, 1):
        hits = [(j, t) for j, t in enumerate(right, 1) if match(s, t)]
        if len(hits) != 1 or sum(match(a, hits[0][1]) for a in left) != 1:
            result["unmatched"].append(["A", i])
            continue
        j, t = hits[0]
        seen.add(j)
        row = dict(
            pair=[i, j],
            same_scope=bool(s.get("coda")) == bool(t.get("coda")),
            event_frame_delta={
                k: t["events"][k]["frame"] - s["events"][k]["frame"] for k in EVENTS
            },
            same_photo=s["photo"]["frame"] == t["photo"]["frame"],
        )
        if not s.get("coda") and not t.get("coda"):
            row["metrics"] = {
                k: [s["metrics"][k].get("value"), t["metrics"][k].get("value")]
                for k in s["metrics"]
            }
            a, b = row["metrics"]["face"]
            if row["same_photo"] and all(type(x) in (int, float) for x in (a, b)):
                row["same_exposure_face_delta_deg"] = b - a
        result["matched"].append(row)
    result["unmatched"] += [["B", j] for j in range(1, len(right) + 1) if j not in seen]
    return result


def load(directory):
    evidence = directory / "evidence.json"
    audit = read(directory / "audit.json")
    require(
        digest(evidence) == audit["plan"]
        and digest(directory / "review.mp4") == audit["sha256"],
        "产物与记录不一致",
    )
    p = read(evidence)
    require(p["source"]["sha256"] == audit["source"], "原片身份不一致")
    return p, dict(
        mode=p.get("run", {}).get("mode", "legacy"),
        playback=audit["playback"],
        quality=audit["coverage"]["quality"]["level"],
        events=audit["events"],
    )


if __name__ == "__main__":
    first, a = load(Path(sys.argv[1]))
    second, b = load(Path(sys.argv[2]))
    out = compare(first, second)
    out["runs"] = [a, b]
    out["current_review_prompts"] = {
        str(r["shot"]): r["review_prompts"]
        for r in review(second)
        if r["review_prompts"]
    }
    print(json.dumps(out, ensure_ascii=False, indent=2))
