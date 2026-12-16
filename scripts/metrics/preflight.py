"""Local runtime probes. A successful probe says nothing about visual judgement."""

import importlib
from importlib.util import find_spec
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


def probe(video=None, work_dir=None, independent=False):
    results = []

    def test(key, need, action):
        try:
            detail = str(action())
            status = "ok"
        except Exception as exc:
            detail, status = str(exc) or type(exc).__name__, "error"
        results.append(dict(name=key, need=need, status=status, detail=detail))
        return status == "ok"

    def writable():
        with tempfile.TemporaryDirectory(dir=parent) as folder:
            f = Path(folder) / "读写"
            f.write_bytes(b"test")
            if f.read_bytes() != b"test":
                raise OSError("任务目录读写失败")
        return f"{parent}，可用 {shutil.disk_usage(parent).free / 2**30:.2f} GiB"

    def package():
        root = Path(__file__).resolve().parents[2]
        files = [
            "requirements.txt",
            "SKILL.md",
            "README.md",
            "assets/layout.json",
            "assets/FONT.md",
            "assets/OFL.txt",
            "scripts/shot.py",
            "scripts/calibrate.py",
            "scripts/measure.py",
            "scripts/pose.py",
            "references/coaching.md",
            "references/measurement.md",
            "references/runtime.md",
            "references/evidence.md",
            "references/presentation.md",
            "references/examples.md",
            "references/privacy.md",
        ]
        files.extend(
            "scripts/metrics/" + module + ".py"
            for module in (
                "__init__",
                "preflight",
                "coverage",
                "editorial",
                "plan",
                "playback",
                "quality",
                "render",
                "run",
                "torso",
                "face_dial",
                "landing_history",
                "motion_ribbon",
                "evidence_ink",
                "stroke_evidence_clock",
            )
        )
        missing = [f for f in files if not (root / f).is_file()]
        if missing:
            raise RuntimeError(
                "安装目录不完整，请核对分发时是否过滤了文件。缺少 " + "、".join(missing)
            )
        return "核心程序、母版、说明和许可存在。未校验签名"

    def dependencies():
        packages = ("numpy", "PIL.Image", "cv2", "imageio_ffmpeg")
        failures = []
        for name in packages:
            try:
                importlib.import_module(name)
            except (ImportError, OSError) as exc:
                failures.append(str(exc))
        if failures:
            raise RuntimeError(
                "执行 python -m pip install -r requirements.txt。"
                + " / ".join(failures)
            )
        return "NumPy、Pillow、OpenCV、imageio-ffmpeg 可加载"

    def geometry():
        from measure import Camera
        import numpy as np

        # Closed-form fixture with known floor position and camera height.
        cam = Camera(
            dict(
                K=[[200, 0, 100], [0, 200, 100], [0, 0, 1]],
                R=[[1, 0, 0], [0, 0, -1], [0, 1, 0]],
                t=[0, 2, 10],
            )
        )
        pos = cam.intersect([100, 140], 2, 0)
        if not np.allclose(pos, [0, 0, 0]):
            raise ValueError("测量工具的已知地面点回算不符")
        return "已标定样例可回算地面点，原片仍需另行标定"

    def glyphs():
        from metrics.render import check_glyphs, typography

        check_glyphs("击球拍面深高出仰角髋肩转≈°−–→")
        data = typography()

        def label(k):
            face = data[k]
            return f"{face['family']} {face['weight']} (#{face['index']})"

        origin = {"custom": "自定义", "bundled": "随包", "system": "系统替代"}[
            data["source"]
        ]
        return f"{origin} {label('chinese')}，拍号与球深 {label('numbers')}"

    def sample():
        import cv2
        from metrics.render import read_frame

        cap = cv2.VideoCapture(str(video.resolve()))
        try:
            n, fps = int(cap.get(7)), cap.get(5)
            if not cap.isOpened() or n <= 0 or fps <= 0:
                raise ValueError("原片不可读或时钟无效")
            for i in sorted({0, n // 2, n - 1}):
                h, w = read_frame(cap, i).shape[:2]
            return f"{w}×{h}，{fps:.3f} fps，{n} 帧，首中尾可解码"
        finally:
            cap.release()

    def encode():
        from imageio_ffmpeg import get_ffmpeg_exe

        proc = subprocess.run(
            [
                get_ffmpeg_exe(),
                "-nostdin",
                "-v",
                "error",
                "-f",
                "lavfi",
                "-i",
                "testsrc2=size=160x90:rate=30",
                "-f",
                "lavfi",
                "-i",
                "anullsrc=r=44100:cl=stereo",
                "-t",
                "0.8",
                "-c:v",
                "libx264",
                "-pix_fmt",
                "yuv420p",
                "-c:a",
                "aac",
                "-movflags",
                "+faststart",
                str(directory / "review.mp4"),
            ],
            capture_output=True,
            timeout=20,
        )
        if proc.returncode:
            raise RuntimeError(proc.stderr.decode(errors="replace")[-500:])
        return "已试编 H.264 yuv420p 与 AAC"

    def play():
        from playwright.sync_api import sync_playwright
        from metrics.playback import exercise, launch
        from shot import PLAYER

        (directory / "index.html").write_text(PLAYER, encoding="utf8")
        with sync_playwright() as pw:
            browser = launch(pw.chromium)
            try:
                info = exercise(
                    browser, directory, dict(frames=24, fps=30, source_audio=True)
                )
            finally:
                browser.close()
        return f"{info['browser']}，本地测试片实播 {info['frames']} 帧，含音轨"

    guide = {}

    def reference():
        from shot import layout_reference

        path = layout_reference(independent)
        if path is None:
            from metrics.render import layout_example

            image = layout_example()
            folder = Path(tempfile.mkdtemp(dir=parent, prefix="tennis-layout-"))
            path = folder / "layout-reference.png"
            image.save(path)
            guide["source"] = "generated"
        else:
            guide["source"] = (
                "bundled"
                if path
                == Path(__file__).resolve().parents[2] / "assets/layout-reference.png"
                else "custom"
            )
        guide["path"] = str(path.resolve())
        return path

    parent = Path(work_dir or tempfile.gettempdir()).resolve()
    test(
        "Python",
        "必须",
        lambda: sys.version.split()[0] + "，支持范围 3.11 / 3.12，其他版本未验证",
    )
    test("安装目录", "必须", package)
    storage = test("任务父目录", "必须", writable)
    if test("依赖", "必须", dependencies):
        test("几何计算", "必须", geometry)
        test("中文字体", "必须", glyphs)
        test("排版参考", "建议", reference)
        if video is not None:
            test("原片", "必须", sample)
        if storage:
            with tempfile.TemporaryDirectory(dir=parent) as folder:
                directory = Path(folder)
                if test("FFmpeg", "必须", encode):
                    test("播放器", "实播必须", play)
    ready = not any(r["status"] != "ok" and r["need"] != "建议" for r in results)
    candidates = [k for k in ("mediapipe", "ultralytics") if find_spec(k)]
    return dict(
        runtime_ready=ready,
        optional_modules=candidates,
        layout_reference=guide or None,
        checks=results,
        agent_checks=[
            "打开原片连续帧及局部裁图，分清主体、拍框和同一颗球。无法看图时不可作动作判断。",
            "优先用本地姿态工具或 scripts/pose.py 提取肩、髋，先核对同一人、左右和遮挡，再核对转动短弧。",
            "逐拍检查四事件和场地参照。球过网、远端首跳与身体遮挡由原帧确认。",
        ],
        tools=[
            "内置取帧、局部放大、已标定观测的几何计算、渲染和播放器验收。",
            "可选模块 "
            + (
                "、".join(candidates)
                if candidates
                else "未发现 MediaPipe 或 Ultralytics"
            )
            + "。只查模块名，不代表已有可用权重或能识别本片。",
            "相机标定、人体姿态与目标球识别需 Agent 取证或调用可用的本地工具。没有预装模型也可逐帧核对。",
        ],
    )


def run_doctor(args):
    result = probe(args.video, args.work_dir, args.independent)
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        for item in result["checks"]:
            mark = "通过" if item["status"] == "ok" else "待处理"
            print(f"[{item['need']}·{mark}] {item['name']} {item['detail']}")
        if (result["layout_reference"] or {}).get("source") == "generated":
            print("排版参考为本地生成的示意图，不含原片或实测数据。")
        print(*result["tools"], sep="\n")
        for item in result["agent_checks"]:
            print("[Agent 待核对]", item)
    if not result["runtime_ready"]:
        raise SystemExit(1)
