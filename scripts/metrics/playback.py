"""Local player acceptance at the actual delivery address. No upload or server required."""

import time
from pathlib import Path
from .plan import LAYOUT, digest, read, require, write


def launch(browser):
    errors = []
    for channel in ("chrome", "msedge", "chromium"):
        try:
            return browser.launch(channel=channel, headless=True)
        except Exception as exc:
            errors.append(str(exc).splitlines()[0])
    raise RuntimeError(
        "请安装 Chrome、Edge 或运行 python -m playwright install chromium。"
        + " / ".join(errors)
    )


def exercise(browser, directory, audit):
    url = (directory / "index.html").as_uri()
    page = browser.new_page(viewport={"width": 390, "height": 700}, offline=True)
    page.route(
        "**/*",
        lambda route: (
            route.continue_()
            if route.request.url.startswith("file:")
            else route.abort()
        ),
    )
    page.set_default_timeout(12000)
    video = page.locator("video")
    ready = "() => {const v=document.querySelector('video'); return v.readyState>=2 && !v.seeking}"

    def open_player():
        page.goto(url)
        page.wait_for_function(ready)

    open_player()
    duration = video.evaluate("v=>v.duration")
    require(
        abs(duration - audit["frames"] / audit.get("fps", LAYOUT["fps"])) < 0.15,
        "播放器时长与导出不符",
    )
    for name, fraction in (("start", 0.01), ("middle", 0.5), ("end", 0.99)):
        video.evaluate("(v,t)=>{v.currentTime=t}", duration * fraction)
        page.wait_for_function(ready)
        video.screenshot(path=str(directory / f"player-{name}.png"))
    page.locator('[data-rate="0.5"]').click()
    video.evaluate("v=>{v.currentTime=0}")
    page.wait_for_function(ready)
    page.locator("#play").click()
    page.wait_for_function(
        "() => {const v=document.querySelector('video');return v.playbackRate===0.5 && v.currentTime>0.2}"
    )
    page.locator('[data-rate="1"]').click()
    require(video.evaluate("v=>v.playbackRate") == 1, "恢复原速失败")
    video.evaluate("v=>{v.pause(); v.src='__missing_for_retry__.mp4'; v.load()}")
    page.locator("#retry").wait_for(state="visible")
    page.locator("#retry").click()
    page.wait_for_function(ready)
    page.locator("#retry").wait_for(state="hidden")
    page.goto("about:blank")
    open_player()
    page.locator("#play").click()
    page.wait_for_function(
        "() => document.querySelector('video').ended",
        timeout=round(1000 * (duration * 2 + 20)),
    )
    stats = video.evaluate("""v=>({frames:v.getVideoPlaybackQuality().totalVideoFrames,
        dropped:v.getVideoPlaybackQuality().droppedVideoFrames, audio:v.webkitAudioDecodedByteCount>0,
        error:v.error?.code || null, source:v.currentSrc})""")
    require(
        not stats["error"]
        and stats["frames"] > 1
        and stats["frames"] > stats["dropped"],
        "实播未解码有效画面",
    )
    require(
        Path(directory / "review.mp4").as_uri() == stats["source"],
        "播放器未使用本次成片",
    )
    require(
        not audit.get("source_audio") or stats["audio"],
        "原片有音轨，但播放器未解码声音",
    )
    return dict(url=url, browser=browser.version, duration=duration, **stats)


def verify(directory):
    # Chromium resolves ".." in file URLs. Compare canonical paths even when
    # deliver was invoked from the skill folder with a relative output path.
    directory = Path(directory).resolve()
    audit_path = directory / "audit.json"
    audit = read(audit_path)
    try:
        require(
            audit["sha256"] == digest(directory / "review.mp4"),
            "成片身份已改变，请重新核对导出记录",
        )
        from playwright.sync_api import sync_playwright

        with sync_playwright() as pw:
            browser = launch(pw.chromium)
            try:
                result = exercise(browser, directory, audit)
            finally:
                browser.close()
        result.update(
            sha256=audit["sha256"], player_sha256=digest(directory / "index.html")
        )
        audit.update(playback="passed", player=result)
    except Exception as exc:
        audit.pop("player", None)
        audit["playback"] = "pending"
        audit.setdefault("playback_errors", []).append(
            {"at": time.time(), "error": str(exc)}
        )
        write(audit_path, audit)
        raise ValueError(
            f"已保留导出，播放未验收。修复环境后只运行 verify，不重复导出。{exc}"
        ) from exc
    write(audit_path, audit)
    print(
        f'浏览器实播完成 {result["frames"]} 帧，丢帧 {result["dropped"]}，请复核首中尾画面与音画。'
    )
