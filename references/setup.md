# 首次运行与环境修复

从技能根目录执行。只问拍摄或机位时跳过本页。处理视频前先按[权限说明](privacy.md)说明原片、输出目录和安装范围。Agent 负责检测、在授权内补齐和复检。能自行完成的步骤不转给用户。

## 必须和可选

| 项目 | 交付要求 | 缺少时 |
|---|---|---|
| AI 助手 | 能在本地读写文件、执行命令、看多张真实原帧和局部图，能等待并检查成片 | 纯对话环境可给拍摄建议。缺看图能力时仅作技术诊断，不凭表格写动作结论 |
| Python | 制作支持 3.11、3.12，推荐 64 位 3.12。新建环境需 venv 与 pip | 先查已有解释器。3.9、3.10 可启动本页助手，不能直接出片 |
| 五个核心库 | NumPy、Pillow、OpenCV headless、imageio-ffmpeg、Playwright 的稳定版范围以 [requirements.txt](../requirements.txt) 为准 | 助手逐项检查版本和导入，获准后在独立环境安装 |
| 读写和视频 | 可读原片，可写任务与临时目录，简体中文字体，能编码 H.264 与 AAC 的 FFmpeg，能启动并解码的浏览器 | 以真实读写、字形、试编和试播为准。磁盘按片长和中间图预留，不能只看 MP4 大小 |
| 可选能力 | 已有姿态工具或 MediaPipe 和本地模型可辅助转幅取证。SciPy 可用于额外数值分析 | 不随核心库安装。缺空间依据时只画可信的二维轴线，不能编造转幅。无需专用显卡或额外模型 API |

**实测组合**　macOS 上使用 Python 3.12.16、NumPy 2.5.5、Pillow 13.0.0、opencv-python-headless 5.1.0.95、imageio-ffmpeg 0.8.2、FFmpeg 9.0、Playwright 1.66.0 和 Chrome 159。另一个姿态环境用过 MediaPipe 1.4.0，辅助计算用过 SciPy 1.18.1。这是复现记录。其他平台按清单解析与当前 Python 兼容的版本，并在本机试播。

## 没有合适的 Python

先找已安装的 3.12 或 3.11，能直接指定路径就不安装。助手查当前解释器和 PATH，Windows 也会尝试 py 启动器。若系统没有可用 Python，须先在允许的安装范围内任选一种方式，不能依赖 Python 脚本自行安装解释器。

- **macOS**　使用 [Python 官方安装器](https://www.python.org/downloads/macos/)选择可用的 3.12 或 3.11 安装程序。已有 Homebrew 可执行 [`brew install python@3.12`](https://formulae.brew.sh/formula/python@3.12)，再检查 `python3.12 --version`。不替换系统 Python。
- **Windows**　按 [Python Windows 指南](https://docs.python.org/3/using/windows.html)安装 Python Install Manager。新版管理器用 `py install 3.12`，再执行 `py -3.12 --version`。旧版 py 启动器不负责安装，可改用已安装解释器的完整路径。
- **Linux**　用发行版提供的匹配解释器和 venv 组件。例如软件源包含该版本的 Debian 或 Ubuntu 可选 `python3.12` 和 `python3.12-venv`，或两者都用 3.11。涉及管理员权限时交给环境管理者。
- 已有 [uv](https://docs.astral.sh/uv/guides/install-python/) 的设备也可在授权后用 `uv python install 3.12`，用 `uv python find 3.12` 获取路径。不要重复安装不同发行渠道的 Python。

## 检查与按需修复

下列命令在技能根目录执行。路径换成本次原片。可以省略视频先查环境。任务父目录必须已存在且可写。独立测试给助手也加 `--independent`。若环境和安装权限已确认，可直接执行含安装选项的一行，内部会先检查。

**macOS 和 Linux**

```sh
VIDEO="/path/to/rally.mp4"
python3.12 scripts/setup_env.py "$VIDEO" --work-dir "$HOME" --json
# 仅在允许安装运行库、使用相应软件源和下载浏览器时
python3.12 scripts/setup_env.py "$VIDEO" --work-dir "$HOME" --install --install-browser --json
```

**Windows PowerShell**

```powershell
$video = "D:\Tennis\rally.mp4"
py -3.12 scripts/setup_env.py $video --work-dir $HOME --json
# 同样按授权启用
py -3.12 scripts/setup_env.py $video --work-dir $HOME --install --install-browser --json
```

- 只有 3.11 时换成 `python3.11` 或 `py -3.11`。路径不在 PATH 时可用 `python3 scripts/setup_env.py --python "/path/to/python3.12"`。PowerShell 直接执行带空格的路径时在前面加 `&`。
- 不加安装选项时只做本地预检，创建试播临时文件，精简包另生成排版示意图。默认优先复用 `~/.venvs/tennis-metrics`，不存在时检查所选 Python。可用 `--env-dir` 指定其他专用目录。重复运行带同一个目录。
- `--install` 允许在缺依赖时新建专用环境，或修复助手自己创建的环境。不会覆盖未知目录、修改系统 Python 或向外部环境装包。已有环境能用就直接复用。运行库安装使用配置的软件源，离线时仅用已备齐的本地 wheel 源，例如设置 `PIP_NO_INDEX=1` 与 `PIP_FIND_LINKS` 指向本地目录。
- 只有额外允许浏览器下载时才加 `--install-browser`。已有 Chrome、Edge 或 Chromium 能试播就跳过。启动失败且缺 Chromium 时才按 [Playwright 说明](https://playwright.dev/python/docs/browsers)安装到浏览器缓存并重试。不会安装系统库或下载模型。
- 看退出码和 JSON。**只有退出码 0 且 runtime_ready 为 true 才继续**。后续运行说明中的 `python` 统一换成返回的 `python` 绝对路径，无需激活环境。打开 `layout_reference.path` 确认字形和排版。成功时已执行 doctor，不需额外再跑一遍。环境通过仍须实看原片。
- 若已有固定解释器，直接用其运行 `python scripts/shot.py doctor --json` 也可以。若需手动创建，按 [venv 文档](https://docs.python.org/3/library/venv.html)对新目录运行 `python -m venv 目录`，然后用新目录里的 `bin/python` 或 `Scripts\python.exe` 运行 `-m pip install -r requirements.txt` 和 doctor。不要混用其他环境的 pip。

## 出错时怎么继续

| 现场结果 | Agent 下一步 |
|---|---|
| 只收到 SKILL.md，缺脚本或母版 | 核对分发目录。恢复平台支持的完整文件后再运行。装 Python 库无法补齐技能源码 |
| 版本错误、旧环境不完整、目录被占用 | 保留原目录，用支持的解释器和新的 `--env-dir`，不要清空用户目录。输出路径选在技能目录外 |
| 缺 venv 或 pip | 安装匹配的 venv 组件。在授权的专用环境可用 [`python -m ensurepip --upgrade`](https://docs.python.org/3/library/ensurepip.html)。不支持时换有该组件的发行版 |
| 安装失败或导入仍异常 | 看第一个失败库、平台架构、磁盘、代理和软件源。不要关闭证书校验。检查同一环境是否混装多种 OpenCV，必要时另建隔离环境。不能联网时告知所缺包与离线准备方式 |
| 中文缺字或方框 | 按[字体说明](runtime.md)指定本地已获授权的中文粗体及 TTC 索引，复检字体和真实文案 |
| FFmpeg 失败 | 优先用 [imageio-ffmpeg](https://github.com/imageio/imageio-ffmpeg) 的可用程序。已有合适版本可将 `IMAGEIO_FFMPEG_EXE` 设为其绝对路径，再试编，不能只看版本号 |
| 播放器启动失败或黑屏 | 区分 Playwright 包、浏览器程序、系统动态库和解码能力。Chromium 已安装但无法解码时，改用本机支持 H.264/AAC 的 Chrome 或 Edge，再实播。Linux 缺系统库时列出具体缺项，不自行提权 |
| 原片不读、空间不足或无法看图 | 核对路径、权限、首中尾解码、可写目录和宿主视觉能力。安装浏览器或重装全部依赖无法解决这些问题 |

授权范围内先修复后复检。必要权限缺失时只说明当前受阻的操作、需要的权限和可选本地替代。可独立完成的取证继续做，未通过实播不得报告已完成交付。可选姿态工具的独立环境、来源和模型校验见[肩髋取证](runtime.md#肩髋取证)。
