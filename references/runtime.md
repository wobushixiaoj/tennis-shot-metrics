# 本地执行

使用 Python 3.11 或 3.12，在技能根目录执行。先复用可用环境。需要新环境时，建在技能目录外的可写位置，确保原片与任务输出也在目录外。依赖含 FFmpeg 二进制查找器。缺中文字体时设 `TENNIS_FONT` 指向本机已获授权的简体中文字体，例如 Noto Sans CJK SC Bold。TTC 用 `TENNIS_FONT_INDEX` 指定字形索引，可选 `TENNIS_DIGITS` 设窄体数字字体。字体、模型和样本不从作者电脑读取。

```sh
VENV="$HOME/.venvs/tennis-shot-metrics"
python3 -m venv "$VENV"
. "$VENV/bin/activate"
python -m pip install -r requirements.txt
python scripts/shot.py doctor "$VIDEO" --work-dir "$(dirname "$RUN")"
python scripts/shot.py inspect "$VIDEO" "$RUN"
python scripts/shot.py sheet "$VIDEO" "$RUN/detail.jpg" --frames 20 21 22
```

`VIDEO` 为绝对视频路径，`RUN` 为尚未使用的本地目录，父目录须存在且可写。Windows 使用虚拟环境中的 python.exe。示例帧号只说明语法。加 `--crop X Y W H` 可查看局部。inspect 保存原片摘要、24 格以内的总览和空白计划，不产生动作结论。已知拍数可用 `--shots N`，也可在识别后按拍数复制空白对象。以连续原片核实总览可能漏掉的挥拍。按原片恒定帧率、零起点帧号处理，变帧率或音视频起点不一致须先在独立代理片上核实映射与原声同步。

## 预检结果怎么用

- `doctor` 可不带原片运行。可选 `--work-dir` 指向已有的任务父目录，默认检查系统临时目录。可选 `--json` 供程序读取。实测临时文件读写、报告可用空间、检查依赖与常用中文字形，并在临时目录用 FFmpeg 试编带 AAC 的 H.264 短片，走实际播放器试播后清理。有原片时加查首中尾能否解码，保留原片不变。
- 必需项失败会返回非零。缺运行库先安装本目录的依赖。浏览器依次尝试 Chrome、Edge、Playwright Chromium。缺少浏览器时运行 `python -m playwright install chromium` 并复查。若浏览器缺编解码支持，换用能播放测试片的浏览器。实播使用本地文件，不依赖远程服务。
- `runtime_ready` 仅表示已测试的环境项。结合片长检查可用空间。工具列表区分技能内置计算和 Agent 待办，不探测或保证任意第三方模型可用。实际打开 `source.jpg` 和相邻帧局部，核对同一拍的帧序、目标与场线。有查看原图的能力但个别部位模糊时，只影响相应证据。试播也不能代替本片的最终验收。

## 排版参考的来源

`doctor` 优先返回 `~/.local/share/tennis-shot-metrics/layout-reference.png` 的本地成片截图。没有该图、格式不符或尺寸与母版不一致时，返回[目录内的示意图](../assets/layout-reference.png)。两张图都只供 Agent 看，程序不会把它们合入视频。上传技能目录时只包含合成示意图。调整母版后也要复核参考图是否仍适用。

## Agent 填写 plan.json

保留自动生成的 `source`。裁剪按 [母版](../assets/layout.json) 的主景宽高比进行。`camera` 是有序的 `[原帧,左,上,宽]`，坐标均来自解码原图。优先固定，必要时少量平滑移动。保留原片时钟。对照片头、中间、片尾多拍的触球原帧与现场击球声起点。只有本片存在一致偏移时，在计划顶层加 `audio_alignment`，`lag_seconds` 为原速下声音比画面晚的秒数（声音早则为负），`basis` 写出对应帧和测量依据。换片清除，禁止按最响的单个峰值一律平移。

以下为 `shots` 数组每项的字段。

- `stroke` 逐拍填写。例如 `{"kind":"backhand","hand":"right","grip":"two_handed","style":"drive","basis":"前挥至触球附近两手仍握柄，拍从本人左侧向前。补入本拍帧号"}`。根据[取证方法](shot-evidence.md)用本拍证据替换示例。旧计划全部缺少该字段时保留原渲染方式，逐拍表注明未记录。
  - `kind` 选 `forehand`、`backhand`。确认是落地球但分不清正反手用 `groundstroke`。本人发球、截击、高压分别记 `serve`、`volley`、`overhead`，先在脚本中单列这些拍次。含此类动作的整段计划无法通过四事件复盘检查。
  - `hand` 为球员惯用持拍手 `left` 或 `right`，`grip` 为击球时 `one_handed` 或 `two_handed`，`style` 为 `drive` 或 `slice`。三项可独立填 `unknown`，在 `basis` 中写清帧号、可见依据或不确定原因。仅落地看不清时仍须补查事件。
- `events` 四个键为 opponent_contact、preparation、bounce、player_contact，每个值含 `frame`、`interval: [最早帧,最晚帧]`、`basis`。写清看到了什么，允许附本地证据路径。缺证据先补查。每拍文字事实放入 `observation`。
- `photo` 记录触球区间内的 `frame`、特写裁框的 `center: [x,y]` 和 `width`。同时容纳球和拍框。可辨框沿时附 `rim: [[上端x,y],[下端x,y],水平宽度]`。右侧角度图由独立的拍面数据驱动。
- `crossing` 用 `frame,ball,tape,basis` 绑定过网原帧、球心和同处网带顶的位置。回球首跳 `landing` 用 `frame,ball,from,court,basis`，其中 `from` 为确认后揭示帧，`court` 为横向距中线和纵向距网的米数。像素点均为 [x,y]。不能确认时使用 null，未标定位置可省 court。
- `metrics` 中 height、face、launch、clearance、depth 各自填 `{"value": 数值, "from": 能展示的首帧, "basis": "来源帧、参照和取值方法"}` 或 `{"missing": "补查后仍缺的依据"}`。单位依母版。近直无法分正负可用字符串 `near`。球深可用两端递增的米数数组。首跳与球深同帧揭示。读数来自估计，按[取证方法](shot-evidence.md)核对。
- `note` 填 `lines`、`from`、`uses`。第一行作判断，后面至多两行补充，字太宽时改写。uses 填判断引用的指标键列表，from 不能早于它们。只依动作时列表可空。可选 `take` 延缓特写和拍次切换，保证上一拍有完整阅读时间。最后一次确为非评估收尾才设 `coda: true`、`coda_reason`，同样保留四事件及有依据的回看文字。
- `tracks` 的 arm、leg 各为 `[帧,近端x,y,远端x,y]` 数组，分别记录持拍前臂、支撑小腿。双手击球时可在 other_arm 独立记录另一前臂，不得复制主臂。COCO 左肩肘腕索引为 5、7、9，右侧为 6、8、10。单手时只连已确认的持拍侧，双手时按可见性分别连线，任一侧遮挡就断开该段。racket 和 ball 各为 `[帧,x,y]` 数组，分别是拍心和本人离拍后的目标球。没有观测就断开。可加 `pose`，每行 `[帧,COCO顺序的17个关节点]`，不可见点填 null。身体数据默认每帧采样，实际降采样时用 `body_stride` 指明步长。只有连续可辨位置才有短弧。禁止用腕点填拍心或球心。

## 同一请求中完成的步骤

1. 执行 `python scripts/shot.py check "$VIDEO" "$RUN/plan.json"`。核对四事件、逐拍拍型和五项覆盖。先看每一列真正缺了什么。数值、区间、仅定性和缺测分开，二跳等收尾单列。检查原片、主体、标记和球的关联，补足能看清的 arm、leg、racket、ball 轨迹，别把空轨迹当作视觉验收通过。
2. 如有缺测或仅定性，执行 `python scripts/shot.py recover "$VIDEO" "$RUN/plan.json" "$RUN/recovery"`。实际打开 `coverage.json` 对应的局部原帧。按[取证方法](shot-evidence.md)查场线、测拍框和球点，必要时用 `sheet` 扩大或加密。补查后修改原计划。保留缺测或仅定性时，在该指标对象附 `recheck`，其中 `frames` 为本拍复查的原帧号数组，`method` 写做过的检查与仍缺的证据。若查到触球前帧，记录应包含触球区间内的核对帧。计数通过不表示测量准确。
3. 自行执行 `python scripts/shot.py preview "$VIDEO" "$RUN/plan.json" "$RUN/preview"`。可附 `--frames` 查看指定原帧。检查后直接继续下一步。缺项未复查时先补证，不能改用低层渲染绕过。
4. 默认执行 `python scripts/shot.py deliver "$VIDEO" "$RUN/plan.json" "$RUN/final"`。同一计划产出代表图、`review.mp4`、`index.html`、`shots.md`、`shots.csv`、证据计划和覆盖记录，自动验证最终本地播放器的首中尾、倍速、错误重试、离开返回和完整播放。每次导出使用新目录。成片按统一倍率处理现场声，末尾静音留读。个人原片与证据不随技能分享。
5. Agent 实看 `player-start.png`、`player-middle.png`、`player-end.png`，核对画面与动作时机、音画同步和阅读。检查 `audit.json` 中的成片身份、实播和丢帧。播放未通过时修复环境并执行 `python scripts/shot.py verify "$RUN/final"`，不要为浏览器错误重剪。低层 `render` 只编码，不做浏览器验收。预览、检查和 `pending` 均不能作为已验收成片。
