"""Optional local pose candidates. Does not download weights or change the plan."""

import argparse
from pathlib import Path
import cv2
import numpy as np
from metrics.plan import read, write, require, digest, contact
from metrics.run import verify_run
from shot import identify

COCO = (0, 2, 5, 7, 8, 11, 12, 13, 14, 15, 16, 23, 24, 25, 26, 27, 28)


def candidates(result, crop):
    x, y, w, h = crop
    if len(result.pose_landmarks) != 1:
        return [None] * 17
    landmarks = result.pose_landmarks[0]

    def point(j):
        p = landmarks[j]
        if not (
            0 <= p.x < 1
            and 0 <= p.y < 1
            and min(p.visibility or 0, p.presence or 0) >= 0.65
        ):
            return None
        return [round(x + p.x * w, 2), round(y + p.y * h, 2)]

    return [point(k) for k in COCO]


def draw_sample(pic, points, crop, frame):
    x, y, w, h = crop
    for a, b in (
        (5, 6),
        (11, 12),
        (5, 7),
        (7, 9),
        (6, 8),
        (8, 10),
        (11, 13),
        (12, 14),
        (13, 15),
        (14, 16),
    ):
        if points[a] and points[b]:
            u, v = [
                tuple(np.rint(np.subtract(points[k], [x, y])).astype(int))
                for k in (a, b)
            ]
            color = (
                (75, 158, 255)
                if a == 5 and b == 6
                else (161, 255, 74) if a == 11 and b == 12 else (210, 216, 141)
            )
            cv2.line(pic, u, v, color, 3, cv2.LINE_AA)
    ratio = min(362 / w, 240 / h)
    pane = np.zeros((268, 362, 3), np.uint8)
    dst = cv2.resize(pic, (max(1, round(w * ratio)), max(1, round(h * ratio))))
    pane[: dst.shape[0], : dst.shape[1]] = dst
    cv2.putText(
        pane,
        str(frame),
        (8, 261),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.6,
        (220, 250, 250),
        1,
        cv2.LINE_AA,
    )
    return pane


def collect(detector, mp, video, plan, crop, out):
    cap = cv2.VideoCapture(str(video))
    info = plan["source"]
    x, y, w, h = crop
    rows = []
    try:
        for i, shot in enumerate(plan["shots"], 1):
            lo = shot["events"]["preparation"]["frame"]
            t = contact(shot)
            end = (
                contact(plan["shots"][i]) if i < len(plan["shots"]) else info["frames"]
            )
            hi = min(t + round(0.2 * info["fps"]), end - 1)
            require(0 <= lo < t <= hi < info["frames"], f"第{i}拍请先核对准备和击球帧")
            frames = sorted(
                set(np.linspace(lo, t, min(10, t - lo + 1), dtype=int).tolist() + [hi])
            )
            seq = []
            bearings = []
            review = []
            cap.set(cv2.CAP_PROP_POS_FRAMES, lo)
            for f in range(lo, hi + 1):
                ok, raw = cap.read()
                require(ok and abs(cap.get(1) - f - 1) < 0.6, f"无法解码 F{f}")
                roi = raw[y : y + h, x : x + w]
                rgb = cv2.cvtColor(roi, cv2.COLOR_BGR2RGB)
                pred = detector.detect(
                    mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
                )
                points = candidates(pred, crop)
                seq.append([f, points])
                if len(pred.pose_world_landmarks) == 1:
                    world = pred.pose_world_landmarks[0]
                    row = [f]
                    for j in (5, 6, 11, 12):
                        m = world[COCO[j]]
                        row.append(
                            [round(m.x, 5), round(m.z, 5)] if points[j] else None
                        )
                    bearings.append(row)
                if f in frames:
                    review.append(draw_sample(roi, points, crop, f))
            while len(review) % 4:
                review.append(np.zeros_like(review[0]))
            panel = np.vstack(
                [np.hstack(review[k : k + 4]) for k in range(0, len(review), 4)]
            )
            name = f"pose-{i:02d}.jpg"
            ok, data = cv2.imencode(".jpg", panel)
            require(ok, "无法生成姿态核对图")
            (out / name).write_bytes(data.tobytes())
            rows.append(
                dict(shot=i, contact=t, pose=seq, turn_xz=bearings, review=name)
            )
            print(f"候选 {i}/{len(plan['shots'])} · F{lo}–{hi}", flush=True)
    finally:
        cap.release()
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("video", "plan", "output"):
        parser.add_argument(key, type=Path)
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument(
        "--crop", nargs=4, type=int, required=True, metavar=("X", "Y", "W", "H")
    )
    parser.add_argument("--independent", action="store_true")
    args = parser.parse_args()
    plan = read(args.plan)
    verify_run(plan, args.plan, args.independent)
    src = plan["source"]
    require(identify(args.video) == src, "姿态原片与计划不符")
    x, y, w, h = args.crop
    require(
        x >= 0
        and y >= 0
        and w > 0
        and h > 0
        and x + w <= src["width"]
        and y + h <= src["height"],
        "请用原片内仅含目标人的裁框",
    )
    require(args.model.is_file(), "缺少本地 Pose Landmarker .task 模型")
    import mediapipe as mp

    api = mp.tasks.vision
    opts = api.PoseLandmarkerOptions(
        base_options=mp.tasks.BaseOptions(model_asset_path=str(args.model)),
        num_poses=2,
        min_pose_detection_confidence=0.4,
        min_pose_presence_confidence=0.4,
    )
    with api.PoseLandmarker.create_from_options(opts) as detector:
        args.output.mkdir(parents=True, exist_ok=False)
        rows = collect(detector, mp, args.video, plan, args.crop, args.output)
    write(
        args.output / "candidates.json",
        dict(
            source=src["sha256"],
            run=plan.get("run"),
            model=digest(args.model),
            crop=args.crop,
            shots=rows,
        ),
    )
    print("请 Agent 核对 pose-XX.jpg 与原帧，剔除错人、错侧和遮挡后写入本次计划。")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, TypeError, KeyError, ImportError, OSError) as exc:
        raise SystemExit(
            f"姿态候选未生成，查 references/runtime.md 或直接核对局部原帧。{exc}"
        )
