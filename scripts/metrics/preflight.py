"""Local runtime probes. A successful probe says nothing about visual judgement."""

import importlib
from importlib.util import find_spec
from importlib import metadata
import re
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

SUPPORTED = ((3, 12), (3, 11))
ROOT = Path(__file__).resolve().parents[2]
MODULES = {
    "numpy": "numpy",
    "Pillow": "PIL.Image",
    "opencv-python-headless": "cv2",
    "imageio-ffmpeg": "imageio_ffmpeg",
    "playwright": "playwright.sync_api",
}


def interpreter():
    detail = f"{sys.version.split()[0]} ({sys.executable})"
    if sys.version_info[:2] not in SUPPORTED:
        raise RuntimeError(
            f"{detail} 不在支持范围。请用 Python 3.12 或 3.11 运行，"
            "可用 scripts/setup_env.py 查找。见 references/setup.md。"
        )
    return detail


def parse_requirement(spec):
    # The manifest accepts only simple stable-release ranges, not arbitrary pip flags.
    fields = re.fullmatch(r"([\w-]+)>=(\d+(?:\.\d+)*),<(\d+)", spec)
    if not fields or fields[1] not in MODULES:
        raise ValueError("无法识别 requirements.txt 中的条目 " + spec)
    return fields.groups()


def check_release(spec, value):
    _, minimum, maximum = parse_requirement(spec)
    current = re.fullmatch(
        r"(\d+(?:\.\d+)*)(?:\.post\d+)?(?:\+[a-zA-Z0-9._-]+)?", value
    )

    def parts(v):
        return tuple(map(int, v.split(".")))

    if not current or not parts(minimum) <= parts(current[1]) < (int(maximum),):
        raise ValueError(f"{spec}，实际 {value}")


def requirements(root=ROOT):
    specs = (root / "requirements.txt").read_text(encoding="utf8").splitlines()
    specs = [s.strip() for s in specs if s.strip() and not s.startswith("#")]
    if sorted(parse_requirement(s)[0] for s in specs) != sorted(MODULES):
        raise ValueError("requirements.txt 与核心运行库不匹配，请恢复完整技能目录。")
    return specs


def libraries():
    results, failures = [], []
    for spec in requirements():
        name = parse_requirement(spec)[0]
        try:
            value = metadata.version(name)
            check_release(spec, value)
            importlib.import_module(MODULES[name])
            results.append(f"{name} {value}")
        except Exception as exc:
            failures.append(f"{name} ({exc})")
    if failures:
        raise RuntimeError(
            "请在专用环境按 requirements.txt 修复，再复检。见 references/setup.md。"
            + " / ".join(failures)
        )
    return "、".join(results)


def probe(video=None, work_dir=None, independent=False):
    results = []
    repair = []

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
            "scripts/setup_env.py",
            "references/setup.md",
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
        requirements(root)
        return "核心程序、母版、说明和许可存在。未校验签名"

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
        from imageio_ffmpeg import get_ffmpeg_version

        return f"{get_ffmpeg_version()}，已试编 H.264 yuv420p 与 AAC"

    def play():
        from playwright.sync_api import sync_playwright
        from metrics.playback import exercise, launch
        from shot import PLAYER

        (directory / "index.html").write_text(PLAYER, encoding="utf8")
        with sync_playwright() as pw:
            try:
                browser = launch(pw.chromium)
            except RuntimeError:
                if not Path(pw.chromium.executable_path).is_file():
                    repair.append("chromium")
                raise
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
    supported = test("Python", "必须", interpreter)
    complete = test("安装目录", "必须", package)
    storage = test("任务父目录", "必须", writable)
    if supported and not test("依赖", "必须", libraries):
        repair.append("requirements")
    elif supported:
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
    if "chromium" in repair and any(
        r["status"] == "error" and r["need"] == "必须" for r in results
    ):
        repair.remove("chromium")
    ready = not any(r["status"] != "ok" and r["need"] != "建议" for r in results)
    candidates = [k for k in ("mediapipe", "ultralytics") if find_spec(k)]
    return dict(
        runtime_ready=ready,
        python=sys.executable,
        repair=repair if storage and complete and supported else [],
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
