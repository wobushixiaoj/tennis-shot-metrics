"""Local agent tools. Use 'python scripts/shot.py --help'."""

import argparse, math, subprocess, sys
from pathlib import Path
import cv2
import numpy as np
from PIL import Image, ImageDraw
from imageio_ffmpeg import get_ffmpeg_exe
from metrics.plan import (
    LAYOUT as L,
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
from metrics.render import Renderer, read_frame, font, font_path

cv2.setNumThreads(2)


def layout_reference():
    """Select a viewing aid for the agent. No example is used by the compositor."""
    local = Path.home() / ".local/share/tennis-shot-metrics/layout-reference.png"
    packaged = ROOT / "assets/layout-reference.png"
    for candidate in (local, packaged):
        try:
            with Image.open(candidate) as image:
                if image.format == "PNG" and image.size == tuple(L["canvas"]):
                    image.verify()
                    return candidate
        except (OSError, SyntaxError):
            continue
    return None


def identify(src):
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


def write_table(p, dst):
    header = (
        ["拍次", "持拍手与拍型"]
        + [f"{label} ≈{unit}" for _, label, unit, _, _ in L["rows"]]
        + ["触球源帧", "过网源帧", "首跳源帧", "点评"]
    )
    rows = [header, ["---"] * len(header)]
    for i, s in enumerate(p["shots"]):
        rows.append(
            [
                "尾" if s.get("coda") else str(i + 1),
                stroke_label(s),
                *values(s, p["source"]["frames"]),
                str(contact(s)),
                str((s.get("crossing") or {}).get("frame", "")),
                str((s.get("landing") or {}).get("frame", "")),
                "".join(s["note"]["lines"]).replace("|", "/"),
            ]
        )
    table = "\n".join("|" + "|".join(r) + "|" for r in rows)
    missing = [
        f"- 第{i+1}拍 {label}　{s['metrics'][k]['missing']}"
        for i, s in enumerate(p["shots"])
        for k, label, *_ in L["rows"]
        if "missing" in s["metrics"][k]
    ]
    dst.write_text(
        "# "
        + p["title"]
        + "\n\n拍面以垂直为零，开正盖负。击球高从地面量，球高从穿网位置的网带量，球深从网到回球首跳。读数为估计，不判线。\n\n"
        + table
        + "\n\n"
        + "\n".join(missing)
        + "\n",
        encoding="utf8",
    )


PLAYER = """<!doctype html><html lang="zh"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>逐拍复盘</title><style>
body{margin:0;background:#102825;color:#f6f6ed;font:16px system-ui;text-align:center}video{display:block;width:min(100%,59vh);aspect-ratio:3/4;margin:auto;cursor:pointer}input{width:min(60vw,36vh);accent-color:#adf1d8}
button,a{font:inherit;background:#21403b;color:#adf1d8;border:0;border-radius:7px;padding:8px 12px;margin:4px;text-decoration:none}
</style><video playsinline preload="auto"></video>
<div><button id="play">播放</button><input type="range" id="seek" min="0" step="0.01" value="0" aria-label="进度"><span id="time"></span></div><p hidden>视频读取失败。请检查同目录的 review.mp4。<button id="retry">重试</button></p>
<button data-rate="0.5">半速</button><button data-rate="1">原速</button><a href="review.mp4" download>下载成片</a><a href="shots.md" download>逐拍表</a>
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
        f"atempo={rate},atrim=duration={count/fps},apad",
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
    return {"frames": count + tail, "sha256": digest(dst), "playback": "pending"}


def run():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("doctor")
    for key in ("inspect", "sheet", "check", "preview", "render"):
        arg = sub.add_parser(key)
        arg.add_argument("video", type=Path)
        if key in ("check", "preview", "render"):
            arg.add_argument("plan", type=Path)
        if key != "check":
            arg.add_argument("output", type=Path)
        if key == "inspect":
            arg.add_argument("--shots", type=int, default=1)
        if key == "sheet":
            arg.add_argument("--crop", type=int, nargs=4, metavar=("X", "Y", "W", "H"))
            arg.add_argument("--frames", type=int, nargs="+", required=True)
        if key == "preview":
            arg.add_argument("--frames", type=int, nargs="+")
    a = parser.parse_args()
    if a.action == "doctor":
        print("排版参考", layout_reference() or "缺少可用截图，按母版执行并说明限制")
        print("中文字体", font_path())
        font(32)
        font(32, True)
        subprocess.run(
            [get_ffmpeg_exe(), "-version"], check=True, stdout=subprocess.DEVNULL
        )
        print("FFmpeg 与字体可用")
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
        a.output.mkdir(parents=True, exist_ok=False)
        width = min(meta["width"], int(meta["height"] * L["main"][2] / L["main"][3]))
        y = (meta["height"] - round(width * L["main"][3] / L["main"][2])) // 2
        plan = {
            "schema": "tennis-shot-metrics/1",
            "source": meta,
            "title": "回合复盘",
            "camera": [[0, (meta["width"] - width) // 2, y, width]],
            "shots": [blank() for _ in range(a.shots)],
        }
        write(a.output / "plan.json", plan)
        sheet(
            src,
            a.output / "source.jpg",
            np.linspace(0, n - 1, min(n, 24), dtype=int).tolist(),
        )
        print(meta)
        return
    p = read(a.plan)
    total = validate(p, meta)
    r = Renderer(src, p)
    print(
        f"{len(p['shots'])} 拍，已绑定 {total} 个事件。自动检查不判断动作或测量准确性。"
    )
    if a.action == "check":
        for i, shot in enumerate(p["shots"], 1):
            if "stroke" in shot:
                print(f"第{i}拍 {stroke_label(shot)}　{shot['stroke']['basis']}")
        return
    out = a.output
    out.mkdir(parents=True, exist_ok=False)
    write(out / "evidence.json", p)
    write(out / "layout.json", L)
    write_table(p, out / "shots.md")
    if a.action == "preview":
        cap = cv2.VideoCapture(str(src))
        try:
            frames = a.frames or sorted(
                {
                    0,
                    n - 1,
                    *[min(n - 1, s["note"]["from"] + r.fade) for s in p["shots"]],
                }
            )
            for f in frames:
                require(0 <= f < n, "预览帧越界")
                r.frame(read_frame(cap, f), f).save(out / f"f{f:06d}.png")
        finally:
            cap.release()
    else:
        result = movie(src, r, out / "review.mp4")
        result.update(
            {
                "source": meta["sha256"],
                "plan": digest(out / "evidence.json"),
                "layout": digest(out / "layout.json"),
                "events": total,
            }
        )
        write(out / "audit.json", result)
        (out / "index.html").write_text(PLAYER, encoding="utf8")
    print(out.resolve())


if __name__ == "__main__":
    try:
        run()
    except (ValueError, KeyError, TypeError, OSError) as exc:
        sys.exit(f"无法继续：{exc}")
