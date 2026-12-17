# 本地执行

先核对[素材和运行权限](privacy.md)。按[环境准备](setup.md)自检和修复。下面在技能根目录执行，`python` 均指通过预检的同一解释器。原片、运行环境和输出都放在技能目录外。若助手已带本片运行成功，直接从 inspect 继续。独立测试按下节加参数。

**字体**　完整版默认使用[随包简体粗体](../assets/FONT.md)。精简包或字库不可读时，依次尝试常见位置的 Noto Sans CJK SC、思源黑体及设备自带的中文字体，例如微软雅黑粗体、苹方或黑体。不会下载字库。doctor 预检中文与符号并报告字体来源、字形和字重，成片目录的 layout.json 保留实际选择。标题 42、判断 46、正文 41 px。拍号和球深优先使用本机 DIN Condensed Bold，没有时用同一中文字体。

找不到可用字体、缺生僻字或需统一外观时，用 `TENNIS_FONT` 指定有权使用的完整简体中文粗体文件，TTC 可加 `TENNIS_FONT_INDEX` 指定从 0 开始的字形索引。可选 `TENNIS_DIGITS` 设窄体数字字体。显式指定优先，路径或索引错误要修正后再运行。全部命令沿用相同环境。

**排版参考**　打开 doctor 给出的路径。没有有效样图时，程序按母版在 `--work-dir` 指向的目录下新建 `tennis-layout-*` 文件夹并生成 PNG，未指定时使用系统临时目录。JSON 中的 `layout_reference` 提供来源和路径。图中只有绘制的示意内容，未使用原片，验收完可清理该文件夹。无需把图片写回技能目录。

```sh
python scripts/shot.py inspect "$VIDEO" "$RUN"
python scripts/shot.py sheet "$VIDEO" "$RUN/detail.jpg" --frames 20 21 22
```

`VIDEO` 为绝对视频路径，`RUN` 为尚未使用的本地目录，父目录须存在且可写。Windows 使用虚拟环境中的 python.exe。示例帧号只说明语法。加 `--crop X Y W H` 可查看局部。inspect 保存原片摘要、24 格以内的总览和空白计划，不产生动作结论。已知拍数可用 `--shots N`，也可在识别后按拍数复制空白对象。以连续原片核实总览可能漏掉的挥拍。按原片恒定帧率、零起点帧号处理，变帧率或音视频起点不一致须先在独立代理片上核实映射与原声同步。

## 独立测试与复用

- **独立测试**。另开空白会话和干净工作目录，原片与技能可各在一个目录。不要读取旧项目和历史任务。在 setup_env.py 或 doctor 预检时加 `--independent`，接着执行 `python scripts/shot.py inspect "$VIDEO" "$RUN" --independent`。只看包内或预检在本地生成的示意图，忽略外部样图。后续 check、recover、preview、deliver 也附加 `--independent`，防止选错日常或历史计划。先完成本次评估，封存产物后再与旧答案比较。
- **日常制作**。只从原片开始就使用默认命令。若明确复用已有同片证据，改用 `inspect "$VIDEO" "$RUN" --reuse "$PRIOR/evidence.json"`。工具核对源身份，保留旧计划快照，清空有效拍原点评和高亮选择。逐拍重新核实关系，重算的项目在对应拍写 `recalculated`，如 `{"face":"重新标出框沿，复算相邻曝光"}`。不可把旧计划直接覆盖到新任务上。
- 新任务保留 `run.json` 和计划内的 `run`。交付中的 `origins.json`、逐拍表及审计记录区分运行方式。日常复用按同一触球帧对比事件、轨迹和各项记录。改过的记录仅说明本次有改动，复算由 Agent 声明方法。旧计划不带运行记录，按历史来源处理。这些检查能发现换错文件，不能证明 Agent 没看过其他资料。

## 预检结果怎么用

- `doctor` 可不带原片运行。可选 `--work-dir` 指向已有的任务父目录，默认检查系统临时目录。可选 `--json` 供程序读取。实测临时文件读写、报告可用空间、检查依赖、几何回算与常用中文字形，并在临时目录用 FFmpeg 试编带 AAC 的 H.264 短片，走实际播放器试播后清理。有原片时加查首中尾能否解码，保留原片不变。
- 必需项失败会返回非零。看返回的 python、checks 和 repair，对应[安装与复验](setup.md#出错时怎么继续)处理。实播使用本地文件，不依赖远程服务。
- `runtime_ready` 仅表示已测试的环境项。结合片长检查可用空间。工具列表区分技能内置计算和 Agent 待办，只查当前 Python 环境里是否能找到 MediaPipe 和 Ultralytics 的模块名。不会下载权重或推断它们能跟踪网球。可用的其他工具同样可以使用，须在本片确认效果。实际打开 `source.jpg` 和相邻帧局部，核对同一拍的帧序、目标与场线。有查看原图的能力但个别部位模糊时，只影响相应证据。试播也不能代替本片的最终验收。

## Agent 填写 plan.json

保留自动生成的 `source`。裁剪按 [母版](../assets/layout.json) 的主景宽高比进行。`camera` 是有序的 `[原帧,左,上,宽]`，坐标均来自解码原图。优先固定，必要时少量平滑移动。保留原片时钟。对照片头、中间、片尾多拍的触球原帧与现场击球声起点。只有本片存在一致偏移时，在计划顶层加 `audio_alignment`，`lag_seconds` 为原速下声音比画面晚的秒数（声音早则为负），`basis` 写出对应帧和测量依据。换片清除，禁止按最响的单个峰值一律平移。

### 给数值绑定场地尺度

`camera` 只控制取景。为要展示的物理量单独记录计划顶层 `camera_calibration`，按[场地标定](measurement.md)用 scripts/calibrate.py 计算，保留独立检验点。数值拍面、击球高、出球仰角、球高需要本机位的 `K`、`R`（各 3×3）和 `t`（三元素）。仅测球深或标出地面落区时，也可只提供 `ground_homography`（3×3，从图像到以米计的地面坐标）。记录观测来源，保留独立检验点和误差。工具检查矩阵形式和退化情形，不能证明参数正确。缺少标定先补。求不出可信尺度就撤下相关数字、依赖这些数字的文案和落区，保留确实可辨的方向及原帧。

首次处理原片，先用局部连续帧标记同一球和近端球员。轨迹优先用逐帧可辨的关节、拍框和球心，短窗可结合局部运动与颜色对照，检查前后背景排除散球。所有局部坐标要加回裁框偏移并还原缩放。临时脚本、标记与测量结果放在本次任务目录，无需作者的其他项目。

### 逐拍字段

以下为 `shots` 数组每项的字段。

- `stroke` 逐拍填写。例如 `{"kind":"backhand","hand":"right","grip":"two_handed","style":"drive","basis":"前挥至触球附近两手仍握柄，拍从本人左侧向前。补入本拍帧号"}`。根据[取证方法](evidence.md)用本拍证据替换示例。旧计划全部缺少该字段时保留原渲染方式，逐拍表注明未记录。
  - `kind` 选 `forehand`、`backhand`。确认是落地球但分不清正反手用 `groundstroke`。本人发球、截击、高压分别记 `serve`、`volley`、`overhead`，先在脚本中单列这些拍次。含此类动作的整段计划无法通过四事件复盘检查。
  - `hand` 为球员惯用持拍手 `left` 或 `right`，`grip` 为击球时 `one_handed` 或 `two_handed`，`style` 为 `drive` 或 `slice`。三项可独立填 `unknown`，在 `basis` 中写清帧号、可见依据或不确定原因。仅落地看不清时仍须补查事件。
- `events` 四个键为 opponent_contact、preparation、bounce、player_contact，每个值含 `frame`、`interval: [最早帧,最晚帧]`、`basis`。写清看到了什么，允许附本地证据路径。缺证据先补查。每拍文字事实放入 `observation`。按[准备与引拍的区别](evidence.md#四事件和五项读数分开核对)选择 preparation，标明最早针对本次来球的可见变化和后续依据，另记引拍的开始区间。
- `photo` 记录触球区间内的 `frame`、特写裁框的 `center: [x,y]` 和 `width`。同时容纳球和拍框。可辨框沿时附 `rim: [[上端x,y],[下端x,y],水平宽度]`。右侧角度图由独立的拍面数据驱动。
- `crossing` 用 `frame,ball,tape,basis` 绑定过网原帧、球心和同处网带顶的位置。回球首跳 `landing` 用 `frame,ball,from,court,basis`，其中 `from` 为确认后揭示帧，`court` 为横向距中线和纵向距网的米数。像素点均为 [x,y]。不能确认时使用 null，未标定位置可省 court。
- `metrics` 中 height、face、launch、clearance、depth 各自填 `{"value": 数值, "from": 能展示的首帧, "basis": "来源帧、参照和取值方法"}` 或 `{"missing": "补查后仍缺的依据"}`。单位依母版。数值拍面必须用 `sample_frame` 绑定同一拍的 `photo.frame`。近直无法分正负可用字符串 `near`。球深可用两端递增的米数数组。首跳与球深同帧揭示。读数来自估计，按[取证方法](measurement.md)核对。
- 数字拍面在 `metrics.face.window` 存 [face_window](measurement.md) 的原始标点数组，至少含触球中心 t−1、t、t+1 三帧和所选特写。邻帧被遮挡时可写 `{"frame":123,"missing":"具体遮挡"}`，至少两帧标点且所选帧必须可测。检查会重算框沿扰动，所选帧跨零不能填带符号数字。相邻帧方向不同或使用偏移帧会单列。仅能判近直或补证后仍不可测时，按下文记录 recheck，不造标点。
- `note` 填 `lines`、`from`、`uses`。第一行给判断，后面至多两行补充。第一行约 11 个汉字，后两行各约 12 字，以实测宽度为准。uses 列全部引用指标，from 是全文证据齐备的帧，不能提前。要早出首行，另填 `lead_from` 和 `lead_uses`，后者只含首行引用的指标并须在 uses 中，纯动作可用空数组。首行原位保留，结果出现后再补全。首行也要等动作可见，不可提前说出球路、落点。最后一次确为非评估收尾才设 `coda: true`、`coda_reason`，同样保留四事件及有依据的回看文字。
- `tracks` 的 arm、leg 各为 `[帧,近端x,y,远端x,y]` 数组，分别记录持拍前臂、支撑小腿。双手击球时可在 other_arm 独立记录另一前臂，不得复制主臂。COCO 左肩肘腕索引为 5、7、9，右侧为 6、8、10。单手时只连已确认的持拍侧，双手时按可见性分别连线，任一侧遮挡就断开该段。racket 和 ball 各为 `[帧,x,y]` 数组，分别是拍心和本人离拍后的目标球。没有观测就断开。按[肩髋取证](#肩髋取证)填写 `pose`，每行 `[帧,COCO顺序的17个关节点]`，不可见点填 null。身体数据默认每帧采样，实际降采样时用 `body_stride` 指明步长。只有连续可辨位置才有短弧。禁止用腕点填拍心或球心。

### 肩髋取证

每个有效拍在四事件之后、写点评之前执行。拍面或球路成为主重点时，肩髋仍属于主景。先用总览和连续局部选一个只覆盖目标球员、含全身且能容纳移动的原片裁框。先试本地工具。没有可用工具且允许安装依赖、联网时，由 Agent 在任务临时环境运行以下命令。已有通过验证的模型不用重复安装。首次使用的参考模型见 [Pose Landmarker](https://ai.google.dev/edge/mediapipe/solutions/vision/pose_landmarker/python)。只下载公开模型，源片和结果留在本地。

```sh
# 仅为还没有环境和模型的新任务执行，避免混装 OpenCV 或覆盖现有文件
python -m venv "$RUN/pose-env"
PY="$RUN/pose-env/bin/python"
"$PY" -m pip install mediapipe Pillow imageio-ffmpeg
MODEL="$RUN/pose.task"
curl -fLsS https://storage.googleapis.com/mediapipe-models/pose_landmarker/pose_landmarker_lite/float16/1/pose_landmarker_lite.task -o "$MODEL"
"$PY" -c 'from hashlib import sha256; import sys; sys.exit(sha256(open(sys.argv[1],"rb").read()).hexdigest()!="59929e1d1ee95287735ddd833b19cf4ac46d29bc7afddbbf6753c459690d574a")' "$MODEL" &&
"$PY" scripts/pose.py "$VIDEO" "$RUN/plan.json" "$RUN/body" --crop "$X" "$Y" "$W" "$H" --model "$MODEL"
```

独立测试在 pose 命令末尾也加 `--independent`。Windows PowerShell 对新目录执行 `python -m venv "$RUN/pose-env"`，用 `$PY = "$RUN/pose-env/Scripts/python.exe"` 后通过 `& $PY -m pip install mediapipe Pillow imageio-ffmpeg` 安装。先设 `$MODEL = "$RUN/pose.task"`，用 `curl.exe` 和上方相同地址下载到新的 `$MODEL` 路径，用 `(Get-FileHash $MODEL -Algorithm SHA256).Hash` 对照上方摘要，一致才运行 `& $PY scripts/pose.py` 和上方相同参数。X、Y、W、H 依次是本片裁框的左、上、宽、高像素。逐帧输出候选而不改计划。若同框多人、目标离开裁框或单侧遮挡，重新选框、局部取证或撤下对应点。分段复查同样只读本次原片。

1. 实看 `body/pose-XX.jpg` 并检查转回、最窄肩线、触球前后和异常跳变的原图。模型置信度不证明关节可见。将 `candidates.json` 的 source、run、shot 和 contact 与本次逐拍计划匹配后，把已核对的每拍 `pose` 和 `turn_xz` 写到同名字段，记录 `turn_basis` 的模型、帧段和核对方法。候选按原片每帧采样，使用 `body_stride: 1`。不可见点在两组数据里都填 null。严禁按其他人、上一拍或外部样例补点。
2. `pose` 使用 COCO 17 点。至少检查左肩、右肩、左髋、右髋的 5、6、11、12 号点。可用原帧直接取这四点，其余未知点填 null。`turn_xz` 仅供有空间估计的模型，每行 `[帧,左肩XZ,右肩XZ,左髋XZ,右髋XZ]`，每点为以米计的模型坐标 [向右,向远]。绝不能将二维图像的 y 当作 z。没有空间依据就省略 turn_xz，注明只能看到轴线。
3. `check` 在准备至触球的较早段和最后一段分别检查两轴。分段只用于抽检，不是技术阶段或动作标准。每轴每段在输出时钟上至少连续可见三帧才免补查。裁出画面、两端重叠、发生换侧或间断会影响可见性。遇缺口打开 `recover` 的 torso 图并用 `sheet --crop` 放大。确实不可恢复时在 `track_recheck.shoulders` 或 `track_recheck.hips` 写 frames 和 method，同一轴的记录须覆盖各缺口窗口，每段至少两帧，只有一帧时记录该帧。写明遮挡或工具限制，不能仅以未安装工具代替复查。
4. 轴线和转幅分开审。转幅在原片时钟选取，各部位的窗口终点需要相邻原片采样支持，同一阶段优先取两轴共有时窗的中间一个。两轴都可测却无公共区间时不并列。检查输出帧可见性只决定是否补查画面，不能改变读数。主景轴线取原图两端。短弧取最近至多 0.24 源秒连续姿态在 XZ 平面的方向变化，端点用短窗中位数，过小、突跳、缺帧、左右不符或重叠时不画。短时变化小于 11° 不作可报告转幅，不画弧，不能解释为没转。顶栏只在本拍触球后显示，肩髋只配对同一时间段。只有一个部位支持时，另一项显示短横线。查 `review.json` 的 axes.source_turn 和 turn 和逐拍表定位实际时间，axes 的 tilt_deg 只表示画面倾斜。出现反向跳动先回查，必要时清除对应空间估计。若只有轴线或缺少部分转幅，交付时单列说明。

### 对齐点评和画面

新计划每个有效拍都填 `focus`。例如以下片段只演示字段关系，所有帧号和判断须重新取证。

```json
{
  "focus":{"target":"right_foot","window":[140,174],"why":"右脚先提跟，球离拍后才整步上前。收拍的跟步不足以证明触球时失稳。"},
  "note":{"lines":["右脚先提起了脚跟","球走后才整步跟上，","跟步不等于没站稳。"],"lead_from":151,"lead_uses":[],"from":174,"uses":[]}
}
```

- `why` 指出画面能改变什么判断，记录同拍结果或排除的误解。首句要和实际强调的部位一致。身体类 `target` 选 `left_foot/right_foot/left_arm/right_arm/shoulders/hips`，window 是真实动作的起止原帧。首句须在窗口内出现，至少有两帧成片能看见对应高亮，尽量覆盖整个可见动作。按球员自身左右，从 pose 读取相应两点。没有 pose 时，手臂可用已确认持拍侧的 arm、双手的 other_arm，腿需将 `leg_side` 设为 left 或 right 并提供相应 leg。遮挡填 null，禁止换另一侧顶替。若点评涉及手还在后引，窗口须覆盖实际后引，不能只截最后前挥。
- 对照右下实帧选 `contact` 或 `face`，窗口包含特写帧，首句等到对应实帧或角度。讲出球轨迹选 `ball`，窗口包含同球连续点，讲首跳选 `landing` 并等落点确认。看不到身体证据时改选能核实的同拍判断。动作细节出现在图里不等于已经解释了问题。
- 查看 `review.json` 和每拍 `review-XX.jpg`。逐一对照重点动作、首句、触球、全文、下一拍交接。检查能否在手机宽度先看到判据，再看到结果。读不完就缩短文字或把数据交回表格。播放验收和技术判断独立。

### 检查与补证

- `check` 报待补证时会返回非零。根据提示继续补查。缺四事件时先用 `sheet` 查发生前后，缺标定就查场线和参照。数据缺口和仅定性项用 `recover` 查原帧。不要在同一目录覆盖先前结果。
- 每个缺测或仅定性指标的 `recheck` 要含实际查看的 `frames` 和说明方法及局限的 `method`。用至少两张不同的本拍原帧，窗口只剩一帧时保留该帧。拍面和击球高须涉及触球区间，出球仰角查离拍初段，球高查飞行至网带，球深查过网后至对方回击。飞行段有多帧时至少两帧在对应段。已有过网或落地帧时相应复查范围应覆盖该帧。
- 轨迹按持拍臂、腿、拍心、出球检查可连接的观测对。单点、跨缺口、超出渲染时间的点不能组成轨迹。姿态里的可见前臂和小腿也可提供部位证据。缺轨迹用 `recover` 取图并优先补实际观测。确实无法恢复时，在这一拍 `track_recheck` 下按 `arm`、`leg`、`racket`、`ball` 分别记录 `frames` 和 `method`，帧号取自 `coverage.json` 的 `quality.layers[].window`。至少两帧，仅一帧可用时记录该帧。不能用更大的采样步长掩盖不可见的间隔。
- `quality.paired` 按同一拍对照触球端（击球高、拍面数值或有依据的近直）与出球端（出球仰角、球高、球深中的数值或区间）。`pending` 继续补证。已补查、有可量化项时，`paired` 逐拍可对照，`limited` 部分可测仍继续交付。没有一拍可对照或所有轨迹均缺失时，`diagnostic` 只出带标识的诊断片。整片无可量化项只给诊断说明。播放成功和数据状态分别看 `audit.json` 的 `playback` 与 `coverage.quality`。不得用后者证明动作判断正确、标注明显或轨迹完整。

## 同一请求中完成的步骤

1. 执行 `python scripts/shot.py check "$VIDEO" "$RUN/plan.json"`。核对四事件、逐拍拍型和五项覆盖。先看每一列真正缺了什么。数值、区间、仅定性和缺测分开，二跳等收尾单列。检查原片、主体、标记和球的关联，补足能看清的 arm、leg、racket、ball 轨迹，别把空轨迹当作视觉验收通过。
2. 如有缺测、仅定性或缺轨迹，执行 `python scripts/shot.py recover "$VIDEO" "$RUN/plan.json" "$RUN/recovery"`。实际打开 `coverage.json` 对应的局部原帧。按[取证方法](measurement.md)查场线、测拍框和球点，必要时用 `sheet` 扩大或加密。补查后修改计划，重新 `check`。
3. 自行执行 `python scripts/shot.py preview "$VIDEO" "$RUN/plan.json" "$RUN/preview"`。可附 `--frames` 查看指定原帧。检查后直接继续下一步。缺项未复查时先补证，不能改用低层渲染绕过。
4. 默认执行 `python scripts/shot.py deliver "$VIDEO" "$RUN/plan.json" "$RUN/final"`。同一计划产出代表图、`review.mp4`、`index.html`、`shots.md`、`shots.csv`、证据计划和覆盖记录，自动验证最终本地播放器的首中尾、倍速、错误重试、离开返回和完整播放。每次导出使用新目录。成片按统一倍率处理现场声，末尾静音留读。个人原片与证据不随技能分享。
5. Agent 实看 `player-start.png`、`player-middle.png`、`player-end.png`，核对画面与动作时机、音画同步和阅读。检查 `audit.json` 中的成片身份、实播和丢帧。播放未通过时修复环境并执行 `python scripts/shot.py verify "$RUN/final"`，不要为浏览器错误重剪。低层 `render` 只编码，不做浏览器验收。预览、检查和 `pending` 均不能作为已验收成片。
