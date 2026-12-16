"""Local agent tools. Use 'python scripts/shot.py --help'."""

import argparse, csv, math, os, subprocess, sys, re, tempfile
from pathlib import Path
from metrics.preflight import run_doctor

# Keep doctor usable in a fresh environment before native dependencies load.
if __name__ != "__main__" or sys.argv[1:2] != ["doctor"]:
    import cv2
    import numpy as np
    from PIL import Image, ImageDraw
    from imageio_ffmpeg import get_ffmpeg_exe
    from metrics.plan import (
        LAYOUT as L,
        EVENTS,
        ROOT,
        blank,
        contact,
        stroke_label,
        read,
        write,
        digest,
        require,
        validate,
        values,
    )
    from metrics.coverage import (
        coverage,
        summary,
        windows,
        check_delivery,
        LABELS,
    )
    from metrics.quality import describe, LABELS_BY_LEVEL, LAYERS
    from metrics.run import begin, verify_run, lineage, describe_run
    from metrics.playback import verify
    from metrics.editorial import review
    from metrics.render import Renderer, read_frame, font, typography

    cv2.setNumThreads(2)


def layout_reference(independent=False):
    """Select a viewing aid for the agent. No example is used by the compositor."""
    custom = None if independent else os.environ.get("TENNIS_LAYOUT_REFERENCE")
    packaged = ROOT / "assets/layout-reference.png"
    for candidate in ([Path(custom).expanduser(), packaged] if custom else [packaged]):
        try:
            with Image.open(candidate) as image:
                if image.format == "PNG" and image.size == tuple(L["canvas"]):
                    image.verify()
                    return candidate
        except (OSError, SyntaxError):
            continue
    return None


def identify(src):
    require(Path(src).is_file(), "请提供本地视频文件")
    cap = cv2.VideoCapture(str(src))
    try:
        require(cap.isOpened(), "打不开视频")
        w, h, n, fps = [cap.get(k) for k in (3, 4, 7, 5)]
        require(min(w, h, n, fps) > 0, "无法识别源片时钟")
        return {
            "sha256": digest(src),
            "width": int(w),
            "height": int(h),
            "frames": int(n),
            "fps": fps,
        }
    finally:
        cap.release()


def sheet(src, dst, frames, crop=None):
    require(0 < len(frames) <= 48, "每张最多 48 帧")
    cols = min(4, len(frames))
    w, h = 392, 244
    board = Image.new("RGB", (cols * w, math.ceil(len(frames) / cols) * h), "#132b2a")
    d = ImageDraw.Draw(board)
    cap = cv2.VideoCapture(str(src))
    try:
        for j, f in enumerate(frames):
            a = read_frame(cap, f)
            if crop:
                x, y, cw, ch = crop
                require(
                    min(x, y) >= 0
                    and min(cw, ch) > 0
                    and x + cw <= a.shape[1]
                    and y + ch <= a.shape[0],
                    "裁框越界",
                )
                a = a[y : y + ch, x : x + cw]
            im = Image.fromarray(cv2.cvtColor(a, cv2.COLOR_BGR2RGB))
            scale = min((w - 4) / im.width, (h - 25) / im.height)
            im = im.resize(
                (int(im.width * scale), int(im.height * scale)),
                Image.Resampling.LANCZOS,
            )
            x = j % cols * w
            y = j // cols * h
            board.paste(im, (x, y))
            d.text((x + 5, y + h - 21), f"F{f}", fill="white", font=font(17))
    finally:
        cap.release()
    board.save(dst, quality=94)


def note_text(lines):
    # A headline may have no terminal punctuation on screen. Keep it distinct in plain text.
    title, *body = lines
    sep = (
        " "
        if title.endswith(("。", "？", "！", "，", "、", "…", "?", "!", ".", ","))
        else "。"
    )
    return title + (sep + "".join(body) if body else "")


def write_table(p, dst, origins=None, findings=()):
    header = (
        ["拍次", "持拍手与拍型"]
        + [f"{label} ≈{unit}" for _, label, unit, _, _ in L["rows"]]
        + ["触球源帧", "过网源帧", "首跳源帧", "点评"]
    )
    report = coverage(p)
    quality = report["quality"]
    rows = [header, ["---"] * len(header)]
    details = []
    with dst.with_suffix(".csv").open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(
            header
            + [
                "对方触球帧",
                "本人准备帧",
                "来球落地帧",
                "近触球特写帧",
                "拍面依据",
                "全片覆盖",
                "补查说明",
            ]
        )
        for i, s in enumerate(p["shots"], 1):
            if s.get("coda"):
                details.append("收尾（不计入有效拍）　" + s["coda_reason"])
                continue
            row = [
                str(i),
                stroke_label(s),
                *(v or "未测" for v in values(s, p["source"]["frames"])),
                str(contact(s)),
                str((s.get("crossing") or {}).get("frame", "")),
                str((s.get("landing") or {}).get("frame", "")),
                note_text(s["note"]["lines"]).replace("|", "/"),
            ]
            rows.append(row)
            notes = " / ".join(
                LABELS[x["key"]] + " " + x["reason"]
                for x in report["gaps"]
                if x["shot"] == i
            )
            limitations = {
                LAYERS[r["key"]] + " " + r["recheck"]["method"]
                for r in quality["layers"]
                if r["shot"] == i
                and r.get("recheck")
                and r.get("needs_review") is False
            }
            notes = " / ".join(filter(None, [notes, *sorted(limitations)]))
            if notes:
                details.append(f"- 第{i}拍　" + notes)
            face = s["metrics"]["face"]
            writer.writerow(
                row
                + [
                    s["events"][k]["frame"]
                    for k in ("opponent_contact", "preparation", "bounce")
                ]
                + [
                    s["photo"]["frame"],
                    face.get("basis", face.get("missing", "")),
                    LABELS_BY_LEVEL[quality["level"]],
                    notes,
                ]
            )
    if findings and any(x.get("axes") for x in findings):
        details.append("## 肩髋转动复核")
        details.append(
            "橙色为肩，青色为髋。下列角度仅指所列原片短时段内模型估计的方向变化量，取绝对值。各时段可能不同，不能相减作肩髋分离角，也不代表整拍转幅或发力大小。片头区域在触球后保留本拍触球前那一段的估计。短横线表示没有同时段的可靠估计，不能读作零。"
        )
        for finding in findings:
            items = []
            for name, label in (("early", "准备段"), ("late", "触球前")):
                section = finding["turn"][name]
                if section:
                    parts = "、".join(
                        f"{LAYERS[key]}约 {section[key]}°"
                        for key in ("shoulders", "hips")
                        if key in section
                    )
                    items.append(
                        f'{label} F{section["first"]}–{section["last"]} {parts}'
                    )
            details.append(
                f'- 第{finding["shot"]}拍　'
                + (
                    "，".join(items)
                    if items
                    else "无可报告的连续转幅估计，以画面可见部位为准。"
                )
            )
    for finding in findings:
        face = finding["face"]
        offset = face["offset"]
        if offset or face["status"] in ("相邻帧开合不同", "邻帧不全"):
            which = (
                f"触球中心{'后' if offset>0 else '前'}{abs(offset)}帧"
                if offset
                else "触球区间中心帧"
            )
            details.append(
                f'- 第{finding["shot"]}拍　拍面 F{face["sample"]}，{which}。{face["status"]}，不能据此反推触球瞬间或出球原因。'
            )
    if origins:
        details.extend(["## 取证记录", describe_run(origins)])
        for r in origins["shots"]:
            parts = (
                "、".join(LABELS[k] + v for k, v in r["metrics"].items())
                or "收尾不计入"
            )
            details.append(
                f'- 第{r["shot"]}拍　事件{r["events"]}，轨迹{r["tracks"]}，{parts}'
            )
    table = "\n".join("|" + "|".join(r) + "|" for r in rows)
    dst.write_text(
        "\n\n".join(
            [
                "# " + p["title"],
                "拍面以垂直为零，开正盖负。击球高从地面量，球高从穿网位置的网带量，球深从网到回球首跳。读数为估计，不判线。",
                "拍面取所示近触球原帧估计，可能与实际接触瞬间不同。近直为定性观察。"
                + summary(report),
                describe(quality),
                table,
                *details,
            ]
        )
        + "\n",
        encoding="utf8",
    )


PLAYER = """<!doctype html><html lang="zh"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>逐拍复盘</title><style>
body{margin:0;background:#102825;color:#f6f6ed;font:16px system-ui;text-align:center}video{display:block;width:min(100%,59vh);aspect-ratio:3/4;margin:auto;cursor:pointer}input{width:min(60vw,36vh);accent-color:#adf1d8}
button,a{font:inherit;background:#21403b;color:#adf1d8;border:0;border-radius:7px;padding:8px 12px;margin:4px;text-decoration:none}
</style><video playsinline preload="auto"></video>
<div><button id="play">播放</button><input type="range" id="seek" min="0" step="0.01" value="0" aria-label="进度"><span id="time"></span></div><p hidden>视频读取失败。请检查同目录的 review.mp4。<button id="retry">重试</button></p>
<button data-rate="0.5">半速</button><button data-rate="1">原速</button><a href="review.mp4" download>下载成片</a><a href="shots.md" download>逐拍表</a><a href="shots.csv" download>CSV</a>
<script>
const v=document.querySelector("video"),error=document.querySelector("p");
const toggle=document.querySelector("#play"),seek=document.querySelector("#seek");
toggle.onclick=v.onclick=()=>v.paused?v.play():v.pause();
v.onplay=()=>toggle.textContent="暂停";
v.onpause=()=>toggle.textContent="播放";
v.onloadedmetadata=()=>seek.max=v.duration;
v.ontimeupdate=()=>{seek.value=v.currentTime;document.querySelector("#time").textContent=v.currentTime.toFixed(1)+" s"};
seek.oninput=()=>v.currentTime=Number(seek.value);
v.onerror=()=>error.hidden=false;
function load(){error.hidden=true;v.src="review.mp4";v.load()}
document.querySelector("#retry").onclick=load;
document.querySelectorAll("[data-rate]").forEach(b=>b.onclick=()=>v.playbackRate=Number(b.dataset.rate));
load()
</script></html>"""


def audio_filter(plan, duration):
    rate = L["speed"]
    lag = (plan.get("audio_alignment") or {}).get("lag_seconds", 0.0)
    filters = [f"atempo={rate}"]
    if lag > 0:
        filters.extend((f"atrim=start={lag/rate}", "asetpts=PTS-STARTPTS"))
    elif lag < 0:
        filters.append(f"adelay={round(-lag/rate*1000)}:all=1")
    return ",".join(filters + [f"atrim=duration={duration}", "apad"])


def movie(src, r, dst):
    fps = L["fps"]
    w, h = L["canvas"]
    meta = r.p["source"]
    rate = L["speed"]
    count = math.ceil(meta["frames"] / r.fps / rate * fps)
    tail = round(L["end_read_seconds"] * fps)
    cmd = [
        get_ffmpeg_exe(),
        "-nostdin",
        "-hide_banner",
        "-loglevel",
        "error",
        "-f",
        "rawvideo",
        "-pixel_format",
        "rgb24",
        "-video_size",
        f"{w}x{h}",
        "-framerate",
        str(fps),
        "-i",
        "pipe:0",
        "-i",
        str(src),
        "-map",
        "0:v:0",
        "-map",
        "1:a:0?",
        "-c:v",
        "libx264",
        "-threads",
        "4",
        "-preset",
        "veryfast",
        "-crf",
        "17",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-b:a",
        "192k",
        "-af",
        audio_filter(r.p, count / fps),
        "-t",
        str((count + tail) / fps),
        "-movflags",
        "+faststart",
        "-n",
        str(dst),
    ]
    cap = cv2.VideoCapture(str(src))
    k = -1
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    try:
        for j in range(count + tail):
            if j < count:
                f = min(meta["frames"] - 1, round(j * r.fps * rate / fps))
                if j == count - 1:
                    f = meta["frames"] - 1
                while k < f:
                    require(cap.grab(), f"原片在第 {k+1} 帧中断")
                    k += 1
                ok, a = cap.retrieve()
                require(ok, f"原帧 {k} 解码失败")
                data = r.frame(a, f).tobytes()
            proc.stdin.write(data)
            if j % 90 == 0:
                print(f"{j+1}/{count+tail}", flush=True)
    finally:
        cap.release()
        proc.stdin.close()
        status = proc.wait()
    require(status == 0, "FFmpeg 导出失败")
    cap = cv2.VideoCapture(str(dst))
    try:
        require(
            int(cap.get(7)) == count + tail and cap.get(5) == fps, "成片帧数或帧率不符"
        )
        for i in [0, count // 2, count + tail - 1]:
            require(read_frame(cap, i).shape[:2] == (h, w), "成片尺寸不符")
    finally:
        cap.release()
    print(f"{count+tail}/{count+tail} 已导出，待实播")
    probe = subprocess.run(
        [get_ffmpeg_exe(), "-hide_banner", "-i", str(src)],
        stderr=subprocess.PIPE,
        text=True,
        errors="replace",
    )
    audio = bool(re.search(r"Stream #.*Audio:", probe.stderr))
    return {
        "frames": count + tail,
        "fps": fps,
        "source_audio": audio,
        "sha256": digest(dst),
        "playback": "pending",
    }


def recover(src, p, dst):
    dst.mkdir(parents=True, exist_ok=False)
    report = coverage(p)
    report["source"] = p["source"]["sha256"]
    report["sheets"] = []
    for index, key, frames, crop in windows(p):
        name = f"s{index:02d}-{key}.jpg"
        sheet(src, dst / name, frames, crop)
        report["sheets"].append(
            dict(shot=index, key=key, frames=frames, crop=crop, file=name)
        )
    quality = report["quality"]
    torso_sheets = set()
    for row in quality["layers"]:
        if row["segments"] and not row.get("incomplete"):
            continue
        lo, hi = row["window"]
        # An overview for the agent, never fabricated trajectory samples.
        frames = np.linspace(lo, hi, min(12, hi - lo + 1), dtype=int).tolist()
        key = row["key"]
        if "phase" in row:
            key = "torso-" + row["phase"]
            if (row["shot"], key) in torso_sheets:
                continue
            torso_sheets.add((row["shot"], key))
        name = f"s{row['shot']:02d}-track-{key}.jpg"
        sheet(src, dst / name, frames)
        report["sheets"].append(
            dict(shot=row["shot"], key=key, frames=frames, file=name)
        )
    print(describe(quality), *quality["issues"], sep="\n")
    if torso_sheets:
        print(
            "请 Agent 查看 torso 图，优先用 scripts/pose.py 取原片姿态，核对后再写入 pose 和 turn_xz，详见 references/runtime.md。"
        )
    write(dst / "coverage.json", report)
    print(summary(report))
    print("补证图已保存，请实看后补测或记录 recheck，再继续 deliver。", dst, flush=True)


def review_sheets(path, r, findings, out, *, encoded):
    """One phone-width sequence per shot. Use decoded MP4 frames for the final pass."""
    if not findings:
        return
    cap = cv2.VideoCapture(str(path))
    try:
        n = r.p["source"]["frames"]
        step = r.fps * L["speed"] / L["fps"]
        for row in findings:
            i = row["shot"] - 1
            s = r.shots[i]
            lo, hi = row["focus"]["window"]
            # A near-contact window can map to the same encoded frame as contact.
            # Include a genuine transition frame rather than two identical panels.
            first = (
                lo
                if abs(lo - contact(s)) > step
                else max(s["events"]["preparation"]["frame"], contact(s) - 2 * r.fade)
            )
            frames = [first, row["lead"] + r.fade, contact(s), row["full"] + r.fade]
            if row["lead"] == row["full"]:
                frames[1] = min(row["lead"], hi)
            if i + 1 < len(r.shots):
                frames.append(r.shots[i + 1]["events"]["preparation"]["frame"])
            else:
                frames.append(n - 1)
            # Show the actual preparation and forward motion even on a ball/face-led beat.
            torso = [
                v["example"]["source"]
                for v in row.get("axes", [])
                if v["example"] and v["key"] == "shoulders"
            ]
            frames = sorted(set(frames + torso))
            board = Image.new("RGB", (330 * len(frames), 470), "#132b2a")
            draw = ImageDraw.Draw(board)
            for k, f in enumerate(sorted(max(0, min(n - 1, v)) for v in frames)):
                if encoded:
                    frame = round(f / step)
                    im = Image.fromarray(
                        cv2.cvtColor(read_frame(cap, frame), cv2.COLOR_BGR2RGB)
                    )
                    label = f"{frame/L['fps']:.2f}s"
                else:
                    im = r.frame(read_frame(cap, f), f)
                    label = f"F{f}"
                board.paste(
                    im.resize((330, 440), Image.Resampling.LANCZOS), (330 * k, 30)
                )
                draw.text((330 * k + 5, 2), label, fill="white", font=font(20))
            board.save(out / f"review-{i+1:02}.jpg", quality=95)
    finally:
        cap.release()


def run():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    doctor = sub.add_parser(
        "doctor", help="检查本地交付环境，可选原片和已存在的任务父目录"
    )
    doctor.add_argument("video", nargs="?", type=Path)
    doctor.add_argument("--work-dir", type=Path)
    doctor.add_argument("--json", action="store_true")
    doctor.add_argument("--independent", action="store_true", help="只用包内参考图")
    sub.add_parser("verify").add_argument("output", type=Path)
    for key in ("inspect", "sheet", "check", "recover", "preview", "render", "deliver"):
        arg = sub.add_parser(key)
        arg.add_argument("video", type=Path)
        if key in ("check", "recover", "preview", "render", "deliver"):
            arg.add_argument("plan", type=Path)
        if key != "check":
            arg.add_argument("output", type=Path)
        if key == "inspect":
            arg.add_argument("--shots", type=int, default=1)
            mode = arg.add_mutually_exclusive_group()
            mode.add_argument(
                "--independent", action="store_true", help="独立测试，不加载历史证据"
            )
            mode.add_argument(
                "--reuse", type=Path, help="日常制作，加载同源证据并重审点评"
            )
        elif key != "sheet":
            arg.add_argument(
                "--independent", action="store_true", help="确认本次计划属于独立测试"
            )
        if key == "sheet":
            arg.add_argument("--crop", type=int, nargs=4, metavar=("X", "Y", "W", "H"))
            arg.add_argument("--frames", type=int, nargs="+", required=True)
        if key == "preview":
            arg.add_argument("--frames", type=int, nargs="+")
    a = parser.parse_args()
    if a.action == "verify":
        verify(a.output.resolve())
        return
    if a.action == "doctor":
        run_doctor(a)
        return
    src = a.video.resolve()
    meta = identify(src)
    n = meta["frames"]
    if a.action == "sheet":
        require(
            all(0 <= k < n for k in a.frames) and not a.output.exists(),
            "帧越界或输出已存在",
        )
        sheet(src, a.output, a.frames, a.crop)
        return
    if a.action == "inspect":
        require(a.shots >= 1, "请提供正拍数")
        width = min(meta["width"], int(meta["height"] * L["main"][2] / L["main"][3]))
        y = (meta["height"] - round(width * L["main"][3] / L["main"][2])) // 2
        plan = {
            "schema": "tennis-shot-metrics/1",
            "source": meta,
            "title": "回合复盘",
            "camera": [[0, (meta["width"] - width) // 2, y, width]],
            "shots": [blank() for _ in range(a.shots)],
        }
        begin(plan, a.output, independent=a.independent, reuse=a.reuse)
        sheet(
            src,
            a.output / "source.jpg",
            np.linspace(0, n - 1, min(n, 24), dtype=int).tolist(),
        )
        print(meta)
        print("已取证据总览。Agent 填写计划，补查后用 deliver 交付视频和表格。")
        return
    p = read(a.plan)
    prior = verify_run(p, a.plan, a.independent)
    if a.action == "recover":
        require(p.get("source") == meta, "补证原片不匹配")
        require(
            all(
                all(
                    isinstance(s["events"].get(k, {}).get("frame"), int) for k in EVENTS
                )
                for s in p["shots"]
            ),
            "请先用 sheet 核实四事件，再按拍补测",
        )
        recover(src, p, a.output)
        return
    total = validate(p, meta)
    origins = lineage(p, prior)
    print(describe_run(origins))
    report = coverage(p)
    quality = report["quality"]
    print(summary(report))
    print(describe(quality), *quality["issues"], sep="\n")
    if p.get("run"):
        for i, s in enumerate(p["shots"], 1):
            if s.get("coda"):
                continue
            entries = [r for r in quality["layers"] if r["shot"] == i and "phase" in r]
            if not any(r["arc_frames"] for r in entries):
                print(
                    f"第{i}拍无可用的转动短弧。查看 pose.py 及原片，无法核实则仅保留可见轴线并说明。"
                )
    pending = report["outstanding"]
    if pending:
        print("待补查，运行 recover 获取原帧：" + "、".join(pending))
    if a.action == "deliver":
        if pending or any(r.get("needs_review") for r in quality["layers"]):
            a.output.parent.mkdir(parents=True, exist_ok=True)
            folder = Path(tempfile.mkdtemp(prefix="recheck-", dir=a.output.parent))
            recover(src, p, folder / "evidence")
        check_delivery(p, report)
    findings = review(p) if p.get("run") else []
    for row in findings:
        print(
            f'第{row["shot"]}拍 {row["focus"]["target"]} F{row["lead"]} 首句 → F{row["full"]} 全文，留读约 {row["read_seconds"]} 秒。{row["face"]["status"]}'
        )
        for prompt in row.get("review_prompts", []):
            print(f'第{row["shot"]}拍 待目检 · {prompt}')
        if (
            row["lead"] - contact(p["shots"][row["shot"] - 1])
            > meta["fps"] * L["transition_seconds"]
        ):
            print("首句晚于触球，请考虑先给观众看已发生的动作，结果出现再补全。")
        if row["read_seconds"] < 1.0:
            print("留读偏短，请简化末句、调整出现时机或仅将辅助信息留在表里。")
    r = Renderer(src, p, findings)
    if quality["level"] == "diagnostic":
        r.heading = "诊断片 · 证据有限"
    elif a.action == "render" and quality["level"] == "pending":
        r.heading = "诊断片 · 待补证"
    print(
        f"{len(p['shots'])} 拍，已绑定 {total} 个事件。自动检查不判断动作或测量准确性。"
    )
    if a.action == "check":
        for i, shot in enumerate(p["shots"], 1):
            if "stroke" in shot:
                print(f"第{i}拍 {stroke_label(shot)}　{shot['stroke']['basis']}")
        if quality["level"] == "pending":
            raise ValueError("待补证。核实标定及缺项后重新 check。")
        if not any(k in report["counts"] for k in ("estimate", "interval")):
            raise ValueError("全片无可量化项，仅提供诊断及补拍建议")
        return
    out = a.output
    out.mkdir(parents=True, exist_ok=False)
    write(out / "evidence.json", p)
    write(out / "layout.json", dict(L, typography=typography()))
    write(out / "coverage.json", report)
    if "run" in p:
        write(out / "run.json", p["run"])
        if prior:
            (out / "baseline.json").write_bytes(
                (a.plan.parent / "baseline.json").read_bytes()
            )
    write(out / "origins.json", origins)
    write_table(p, out / "shots.md", origins, findings)
    if findings:
        write(out / "review.json", findings)
    if a.action in ("preview", "deliver"):
        cap = cv2.VideoCapture(str(src))
        try:
            frames = getattr(a, "frames", None) or sorted(
                {
                    0,
                    n - 1,
                    *[
                        min(
                            n - 1,
                            max(
                                s["note"]["from"] + r.fade,
                                *(m.get("from", 0) for m in s["metrics"].values()),
                            ),
                        )
                        for s in p["shots"]
                    ],
                }
            )
            for f in frames:
                require(0 <= f < n, "预览帧越界")
                r.frame(read_frame(cap, f), f).save(out / f"f{f:06d}.png")
        finally:
            cap.release()
        if a.action == "preview":
            review_sheets(src, r, findings, out, encoded=False)
            print("预览已生成，尚无成片。检查并补证后继续 deliver。")
    if a.action in ("render", "deliver"):
        result = movie(src, r, out / "review.mp4")
        result.update(
            {
                "source": meta["sha256"],
                "plan": digest(out / "evidence.json"),
                "layout": digest(out / "layout.json"),
                "events": total,
                "origins": origins,
                "coverage": report,
            }
        )
        result["mode"] = a.action
        write(out / "audit.json", result)
        player = PLAYER
        if quality["level"] != "paired" or a.action == "render":
            status = (
                "低层试片"
                if a.action == "render"
                else {
                    "diagnostic": "诊断片 · 证据有限，详见逐拍表",
                    "limited": "部分可测 · 缺项见逐拍表",
                }[quality["level"]]
            )
            player = PLAYER.replace("</style>", f"</style><div>{status}</div>")
        (out / "index.html").write_text(player, encoding="utf8")
        review_sheets(out / "review.mp4", r, findings, out, encoded=True)
        if a.action == "deliver":
            print("即将实播", out / "index.html", flush=True)
            verify(out)
    print(out.resolve())


if __name__ == "__main__":
    try:
        run()
    except (ValueError, KeyError, TypeError, OSError) as exc:
        sys.exit(f"无法继续：{exc}")
