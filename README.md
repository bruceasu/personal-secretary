# 个人秘书 / Personal Secretary

“暂停自动处理”只暂停后续自动启动，不中断当前处理，仍可聊天、明确继续本次运行或处理确认，也会继续查询已委派任务的实际状态。“暂停本次运行／取消”仍由该次运行的独立控制处理。关闭或隐藏界面不会停止服务或 Plane 中已受理的工作。

秘书优先使用本地对话、需求澄清 Skill 和已授权工具完成工作。“实现／修复”等关键词不会强制启动 Worker。需要团队时，只提交选定任务和完成条件，进入 Plane 的统一单步骤工作流，不要求旧 Plan、仓库或 Git 基线。首期团队委派文字任务，不因此授予文件或命令权限；本地文件仍由现有工具按需确认处理。已受理不等于已完成，未知回执只查询原请求。

秘书是用户自己运行的进程和 SQLite 私库。平台不运行此代码、不打开私库，也不接收私人对话、策略原文、模板、草稿或模型推理。专业执行/评审 Worker 保持原协议。

旧平台秘书实现和双模式已移除。旧 API 不兼容；V8/V9 历史迁移和数据保留封存。数据库存在旧私人数据时，平台的新委托启用会拒绝；本次不执行实际迁移、切换或数据清理。

## 代码结构

从 [启动入口](main.py) 读取参数、加载程序目录的 `.env` 并装配本地服务。[HTTP 服务](secretary/web.py) 处理浏览器会话、静态界面和请求路由，[应用运行时](secretary/runtime.py) 负责协调不同模块。

| 目录 | 职责 |
| --- | --- |
| [secretary/assistant](secretary/assistant) | 日常助手、技能加载、工具、执行记录和文件操作 |
| [secretary/models](secretary/models) | 模型目录、模型运行时、凭据与登录 |
| [secretary/platform](secretary/platform) | 控制平面连接、授权请求和通知 |
| [secretary/work](secretary/work) | 会话、讨论、目标、计划和专业任务 |
| [secretary/storage](secretary/storage) | 本地 SQLite、私有文件和进程锁 |
| [knowledge](knowledge) | 可选知识库连接与工具 |
| [pet](pet) 和 [ui](ui) | 桌面入口和网页界面 |

## 日常使用（默认）

委派回执受阻后，`POST /api/professional/recheck` 按原记录 `id` 与 `revision` 只读查询，不新建或重发提交，也不继续已取消或移除的工作。只有统一执行结束且有正式结果报告才显示完成；失败和中断保留原记录，是否重做由用户决定。“查看平台执行”直接打开同一个任务执行。

个人秘书按需读取自己的 `skills/` 目录。目录中的 Skill 面向日常助手职责，包括日常偏好梳理、个人任务规划和资料研究；不加载专业 Worker 的 Skills。模型先查看名称与简介，再读取当前请求相关的 `SKILL.md`，不会预先加载整个目录。Skill 只提供指导文本，不会增加秘书的工具、文件授权或执行权限；脚本不会执行。筛选依据和来源见 [`skills/README.md`](skills/README.md)。

### 是否需要安装 Qt？

**不需要单独安装 Qt Desktop、Qt Creator 或 Qt SDK。** 通过 uv 安装的 PySide6 预编译包已包含 Qt 运行库，详见 [Qt 官方安装说明](https://doc.qt.io/qtforpython-6/gettingstarted.html)。

| 使用方式 | Qt 依赖 | HUD / RPG 双主题 |
| --- | --- | --- |
| 浏览器中的 Web 控制台与秘书 | 不需要 Qt | 支持 |
| 新版桌面秘书 | 安装 `pet/requirements-desktop.txt` | 支持 |

本目录提供 uv 初始化脚本。先安装 [uv](https://docs.astral.sh/uv/)，再按使用方式初始化虚拟环境。浏览器服务与日常助手只需基础依赖；新版桌面需额外同步 Qt 依赖：

```powershell
# Browser/service only
./scripts/setup-uv.ps1
# Or include Qt dependencies for the desktop UI
./scripts/setup-uv.ps1 -Desktop
.\scripts\start-desktop.ps1
```

Linux / WSL 可运行 `./scripts/setup-uv.sh`；需要桌面依赖时运行 `./scripts/setup-uv.sh --desktop`。启动脚本会优先使用本目录 `.venv` 中的 Python。编辑 `requirements.txt` 或 `pet/requirements-desktop.txt` 后重跑初始化脚本，可同步虚拟环境。

秘书服务启动时会读取秘书程序目录的 `.env`，即本仓库根目录的 `.env`；部署在其他设备时使用该设备的秘书程序目录。已在启动进程中设置的同名环境变量优先于 `.env`，即使该变量为空也不会被 `.env` 覆盖；命令行参数又优先于环境变量。文件使用 `KEY=value` 格式，可写 `export KEY=value`、单/双引号和行尾注释；文件只解析为配置，不会作为脚本执行。修改模型密钥后需要重启秘书服务；单独重启桌面界面可能继续使用已运行的旧服务。例如设置 `TZ=Asia/Tokyo` 后，重新启动桌面即可按东京本地时间切换主题。`.env` 已由仓库忽略规则排除，不要提交凭据。

桌面人物尺寸可在托盘或人物右键菜单的“人物大小”滑块中调整，也可在桌面工作台网页的“外观设置”中使用 25%–125% 滑块调整；选择会保存在本机，重启后继续生效。

暂时不安装 PySide6 时，可以运行 `.\scripts\start.ps1` 使用浏览器界面。缺少 PySide6 只影响新版桌面启动，不影响浏览器使用。Linux 的图形运行库要求与当前验证范围见 [双主题说明](docs/APPEARANCE.md)。

### 界面与工作方式

Qt 工作台默认仅保留轻微透明感：完整工作区底色约 94% 不透明，卡片和侧栏叠加后更实，空白区域也遮挡桌面内容；文字和按钮保持清晰。`-Opaque` 为工作台和人物提供不透明回退；浏览器页面保持原背景。托盘与人物右键菜单共用中英日翻译，启动时先恢复上次保存的语言，再同步网页语言。更新后须重新打开 Qt 桌面；这些行为尚未实际运行验收。

Web 和 Qt 内嵌工作台不再显示悬浮人物或大幅人物插画。秘书改用圆形 Q 版头像：左上角品牌区显示约 40px 头像，秘书回复旁显示 32px 头像；HUD 使用银蓝发智能助理，RPG 使用棕发卡通伙伴，切换主题时同步替换。头像使用独立透明素材，不播放全身人物动作。独立桌面 PET 仍由托盘入口控制，其主题和透明背景沿用原实现。重要状态保留在页面状态栏与工作计数中。主题与素材详见 [双主题说明](docs/APPEARANCE.md)。这些是源码实现说明，实际桌面显示效果尚未运行验收。

秘书 Web 的“设置 → 外观与语言”中可切换 HUD / RPG / 自动，以及简体中文和 English；右上角不再放置这些偏好控件。Qt 桌面菜单跟随页面语言。日期与排序也使用所选语言。用户输入、模型回复和原始记录保留原文。首次使用按浏览器语言选择，之后使用已保存的偏好；不同服务地址分别保存。

Qt PET 托盘菜单提供“启动本地服务”和“停止本地服务”：启动会连接已有服务，服务未运行时才启动；停止需要本机有效会话和 CSRF 校验，并提示会中断当前请求。服务正常取消处理、清理资源并释放监听端口，保留私库和设置；桌面仍继续运行，可再次启动服务。停止确认最多等待 30 秒；超时会报告尚未确认，不会强制结束进程。旧服务不支持停止 API 时会明确提示，首次升级仍需手动关闭旧服务一次。

停止未确认时，桌面显示非模态警告并通过托盘通知，人物和工作台仍可操作；请核对服务状态后再决定是否重试。

“退出桌面界面（服务继续运行）”只退出 Qt，服务保持运行；退出会停止 UI 刷新、收起托盘，并允许窗口真正关闭，无需再次点击。关闭工作台的 × 仍只隐藏窗口。若要全部关闭，先选“停止本地服务”，再退出桌面。当前仅进行了编译和静态检查，未运行托盘或服务启停验收。

升级后若国际化没有效果，需要重启**个人服务和 Qt 桌面**，不能只刷新页面或只重启桌面。旧 Python 服务可能读取新版页面，却无法提供新增的 `/i18n.js` 资源。页面会明确提示语言组件加载或初始化失败；详情见 [升级排查说明](docs/APPEARANCE.md#升级后语言没有变化)。

Web 与新的 Qt 桌面工作台提供 **HUD / RPG / 自动** 双主题，页面顶部可随时切换。自动默认白天 08:00 使用 HUD、夜间 19:00 使用 RPG，“时间设置”可以调整。Windows 运行 `./scripts/setup-uv.ps1 -Desktop` 后再运行 `./scripts/start-desktop.ps1`；Linux 使用 `./scripts/setup-uv.sh --desktop` 后运行 `bash ./scripts/start-desktop.sh`。Qt 人物悬浮窗与工作台复用 Web 功能、提供托盘和真实工作计数。透明效果异常可使用 `-Opaque` / `--opaque`。安装和平台限制见 [双主题说明](docs/APPEARANCE.md)。

Web 与桌面聊天会将模型回复中的常用 Markdown 显示为格式化文本：标题、加粗、斜体、列表、引用与代码块；Web 还提供表格和 HTTP/HTTPS 链接，桌面表格以等宽文本展示，链接显示来源地址。用户输入仍按原文展示。不会解释原始 HTML、执行代码或自动加载图片。支持常用语法子集，不保证完整 CommonMark 或复杂嵌套。内容不变时自动刷新不会重建聊天；阅读旧消息时新回复不会强制滚到底部。

私人对话的消息列表独立滚动，输入框、附件和发送按钮在底部。通过顶部的「历史会话」切换旧会话；摘要、记忆和运行记录在「会话详情」里打开。

工具请求使用 JSON 动作；最终回答可以是普通文字，在搜索或读取工具执行后也同样接受。普通回答仍需通过原有结果校验：要求保存文件时须有实际写入记录，天气、汇率和换汇等当前信息须有查询来源，未完成的专业任务不能仅凭文字标为完成。格式损坏的 JSON 工具指令不会执行；这类接入错误不再要求用户换模型或简化问题。换汇回答应给出查询日期、汇率来源、计算过程及手续费或点差的影响。

### 待办收件箱

Web 和桌面 Web 窗口中的「待办收件箱」汇总已提交愿望、已开始或已结束的私人工作，以及待确认的操作。可按状态、名称和编号检索并分页。选择记录可查看愿望或工作详情，或定位到原确认项。页面打开时分批刷新本页愿望，识别经理补问、待派工和员工交付。平台状态未读取或不可用时显示「待核对」，如有上次读取的状态则一并显示。状态更新提示只出现在收件箱。

可在聊天、工作指引、愿望、讨论和问题答复中粘贴截图或选择图片文件。发送前可查看和移除缩略图。每次对模型可发送最多四张 PNG、JPEG、GIF 或 WebP，合计 512 KiB。私人对话中的原图保存在个人资料区。秘书直接派工时，只会转交你勾选「允许把这张图片交给员工」的图片。整理成愿望时，请选择要交给经理和员工的图片，并核对提交预览。

在浏览器里，发送时的附件和派工勾选一起生效。等待回执时可以切换会话，刚添加的下一条消息图片会留在对应草稿里。如果秘书提示正忙，可在有空位后重发。已受理但状态未知的消息按原提交标识核对。

愿望仍可保存最多五个附件，合计 2 MiB。若超过模型的图片限额，可在愿望回执中选择经理本次评估的图片。员工任务等待固定命令时，选择「打开命令审批」，通过已有的 Plane 真人会话查看和确认本次命令。

个人服务保持运行并启用平台时，也会在后台逐项核对愿望。可处理的新状态在收件箱保留未读标记。打开原愿望即可读完；网络失败时保留已有记录。

### 私人会话、历史消息与记忆

Web 与 Qt 内嵌界面使用同一套会话入口。“新对话”在首次发送时建立独立本地会话，标题取首条消息的第一行；选择已有会话则继续原来的讨论。旧“日常对话”和工作关联消息按原 ID 读取，不自动搬移或删除。底层保留兼容旧桌面的 workId 作为存储锚点，新建的纯会话锚点不出现在 Web/Qt 工作列表中。模型通过 `create_work` 动作判断是否需要将当前会话关联为可追踪的工作；闲聊、简单问答和一次性查询无需用户预先创建工作。一个会话当前最多关联这一项工作；讨论另一项独立工作时可新建对话。

消息区默认只显示最近 **10 轮**，点击“显示更早消息”每次展开最多 **20 轮**，可随时收起。早期消息按需分页读取，展开历史不会扩大传给模型的原始对话条数。`/api/state` 的消息数组只返回全局最近 60 轮，另提供总数；完整原文保存在私库，可通过当前会话的分页接口读取。工作记录、执行详情和备份仍保留各自的数据，不是整个状态接口的分页改造。旧 Tk 客户端没有分页入口，建议使用 Web/Qt 查看完整历史。

当未摘要的成功对话超过 12 轮时，下一次请求会先整理早期消息，再附带摘要与最近 8 轮成功对话。每次摘要最多处理 12 轮，保留最近 8 轮上下文（每轮用户文字最多 600 字符、回复最多 1400 字符，并标明截断）；旧会话积压较多时会随后续请求逐步整理，也可在“会话摘要与记忆”中手动更新。摘要最长 2000 字符，每轮摘要输入最多取用户消息 1000 字符、回复 2000 字符，并标明截断；摘要不等于完整原文，也不证明执行成功。自动摘要失败会保留原文与已有摘要，并显示可重试提示，不阻止普通对话。摘要会额外调用一次当前 LLM，受相同的模型权限和超时约束。

摘要可提取稳定偏好和已确认的长期事实，单条最长 400 字符，总量最多 200 条。后续会话按文字相关性选取最多 4 条作为不可信背景数据，不默认附带全部历史。没有向量数据库或额外模型依赖；措辞差异可能使相关记忆未被选中。可在“查看长期记忆”中查看、修正和删除单条记忆。设置「会话项目」后，可将记忆限定在有相同项目名称的会话。项目变更保留已设置记忆的原范围；备份恢复将导入的项目与原项目隔离。也可继续选用仅来源会话或全局范围。模型被要求不保存凭证、临时查询和未经确认的推测，但自动提取仍可能不准确，应以用户更正为准。

删除对话需明确选择“保留记忆”或“同时删除派生记忆”，并确认。处理中、定时待执行或仍有待确认操作的会话不能删除。删除会清理该会话的消息、日常处理记录及其历史版本；纯会话锚点也会删除。已经建立的实际工作、工作结果和专业平台回执保留，工作记录中携带的会话摘要会清除。保留的记忆仍可被其他会话引用；同时删除记忆只影响以该会话为来源的条目。已有备份、SQLite WAL 或磁盘残留不属于本操作范围，这不是安全擦除。更新后需要重启本地个人服务并刷新页面。

### 保存工作与安排同步

“工作与安排”保存私人工作后，会根据服务端保存回执立即更新工作列表，并自动在“安排这项工作”中选中新工作、带入版本，无需等待五秒刷新或调整窗口大小。后台状态读取用请求版本过滤过期结果，避免保存前发出的读取覆盖新回执。下拉框按需更新原有 option，不在每次轮询时整批替换；工作内容相同的刷新不会重建选项。此修正经过静态及编译检查，尚未运行 Qt 原生下拉弹窗的重绘验收。

### 已删除工作：恢复与永久删除

Web 与 Qt 的“设置 → 已删除的工作”支持恢复，也支持永久删除。每项工作显示已有派生记忆条数，并提供“保留已保存的记忆”（默认）和“同时删除派生记忆”；确认对话框会再次说明删除范围。普通状态刷新不重建未变化的列表，也会在必要重建时恢复记忆选项，避免刷新把用户选择改回默认值。

永久删除只接受当前版本、状态为 `TRASHED` 的工作。入口 `/api/work-delete` 沿用个人服务会话和 CSRF 校验，同时检查本机忙碌状态、专业任务、待确认操作以及关联的待提交／待核对平台请求；不满足时拒绝，并提示恢复后核对。通过检查后，在同一个私库事务中删除工作、会话消息、日常处理与确认记录、关联提醒及这些记录的历史版本。选择删除记忆时，一并删除以该工作为来源的记忆和版本；选择保留时，已有记忆仍可供其他会话相关性检索。删除时不自动生成摘要或新记忆，也不调用模型。

结果文件、其它独立工作、专业平台任务／回执及已有备份保留；永久删除本地工作不会向平台发取消或删除请求，也不是磁盘安全擦除。本地工作不可从已删除列表恢复。此为源码实现说明，实际删除、恢复、并发保护和 UI 交互尚未运行验收；更新后需重启本地个人服务并刷新页面。

### 默认推理核心 · 本机 Corps

个人秘书通过 Corps 的 `src/secretary_host/bridge.py` 与独立 Python 子进程交换 JSON。个人服务启动时预热一个本机 worker，后续推理、能力目录和操作预览可复用已加载的模块。经批准的 Corps 工具和工作流步骤在单独的子进程中执行。关闭个人服务会清理 worker，无需开放端口。项目位置按以下顺序确定。

1. 如果设置了 `AIW_CORPS_HOME`，只使用这个绝对路径。请填写项目根目录。路径错误或缺少入口时会提示修正。
2. 未设置时先查找与 `aiw-de` 同级的 `corps`。
3. 上一位置没有入口时，再查找与 `personal-secretary` 同级的 `corps`，即 `aiw-de/corps`。

查找从秘书项目目录开始，打包版从应用程序目录开始，不依赖当前工作目录。两处都找不到时请在启动个人服务前设置环境变量，也可以写入程序目录的 `.env`。例如，在实际 Corps 根目录打开 PowerShell 后执行 `$env:AIW_CORPS_HOME = (Get-Location).Path`，再用同一个终端启动秘书。

如需指定 Python，请将 `AIW_CORPS_PYTHON` 设为解释器的绝对路径。未指定时先使用选中项目的 `.venv`。缺少虚拟环境时，源码版可使用已经安装 Corps 依赖的秘书 Python。打包版需要独立解释器。新工作按当前布局选择项目，已有运行会核对项目与解释器位置。若位置变化，请恢复原位置再继续，或在核对已完成的操作后新建请求。

更新后重启个人服务并刷新页面。“设置 → 模型连接”显示新任务的默认核心。“私人对话 → 运行过程与控制”显示实际运行的核心、阶段以及已记录的计划和完成条件。日常对话、立即工作和定时工作使用本机 Corps。接入 Corps 前的运行可查看记录，需要继续时请新建请求。未知核心、项目缺失、通信中断或连接变化时停止，不自动换账户、换模型或重放操作。

简单问题可以直接答复。复杂工作可用 `corps_plan` 列出可检查的结果和完成条件。Corps 根据工具回执决定下一步。在模型请求预算允许时，已规划、有多次工具结果（包括用同一工具读取两份报告）或完成多步工作流的任务会增加一次核对。核对时关闭工具，只发布最终答案。核对使用原模型，计入每次运行最多 12 次模型请求的上限，不保证模型一定能发现错误。

例如，发送“请检查这台电脑还有多少可用内存和系统盘空间”。在“待你确认”允许一次 `pc_status` 后，秘书读取系统版本、逻辑处理器数量、内存和系统盘容量，记录采集时间。结果保存在私人运行记录，并会发送给所选模型。拒绝会停止本次请求。无法取得的指标保留为空。这个工具不接受路径或命令，不采集进程、文件列表、机器名或用户名，也不更改系统设置。

Codex 是明确选择的备用通道，由 Corps 调用本机 app-server，秘书执行经授权的搜索与文件工具。模型回合确认完成后，Corps 优先读取最终回复，也接受仅包含单个 JSON 动作的 `commentary`，并兼容终态 `turn.items`；普通进度说明不会被当作完成结果，多个不同动作不会执行。备用通道每个模型步骤仍启动独立 app-server，因此存在启动开销；不会因其他连接失败而自动切换到此通道。

使用 Codex 或自定义程序时，可以在首句写“请用 ai-agent-brief 先列工作步骤，再分析以下材料”。秘书先通过 `list_skills` 和 `read_skill` 读取已登记的个人技能。这两次只读操作计入工具预算，恢复时沿用回执。技能只提供方法，不能授予权限。要求先列计划时，模型须先提交 `corps_plan`。核对阶段禁用工具，模型须明确报告是否完成。

请在资料前写明截稿时间、时区、回溯小时数和字数上限。各份材料可用 `##` 标题分隔。识别出这些要求后，Corps 计算含起点、不含终点的时段，转换材料中的时间戳。写“以最近一次已到的东京时间上午 9 点为截稿，核对之前 24 小时”时，以本次运行开始时间为准。核对稿的字数包含标点、换行和格式标记。时间标注只辅助判断，事件日期、转发、来源及算术仍需核实。

使用 `corps_catalog` 查看工具、技能、提示模板、MCP 和扩展。模型可以用 `corps_execute` 提出一项已登记的操作。超出原授权的每个工具、工作流步骤、子代理模型调用均需在“待你确认”中单独允许。先看清名称、参数、来源和工作目录。工具参数、来源或步骤不匹配时原批准失效。工作流按已保存回执接续。拒绝后续步骤会保留已完成的工作，不会自动撤销。执行结果未知时先人工核对。

例如可以要求“请先规划，读取我指定的两份报告，列出差异并按原文核对。不要修改文件。”也可要求“列出本机 Corps 当前可用的工具和技能”，查看本机实际登记的能力。

要验证推理效果，可用 [AI Agent 每日简报案例](examples/ai-agent-brief/README.md)。先对七张虚构资料卡做盲测，再改变截稿时间检验跨日去重。案例附公开资料试跑提示、参考答案和评分表。每次执行一期，不创建重复排程。

Corps 的 Python 工具、命令、MCP 和扩展可能以本机用户权限访问文件、程序和网络。一次批准只约束所展示的调用，无法限制被调用程序内部的全部行为。请勿批准来源不明的脚本或粘贴密钥。第三方程序、数据库连接、已配置的 MCP 服务及扩展仍需各自的依赖。列目录不会启动 MCP 或加载扩展代码。工具结果会记录在私库，按任务需要交给选定的模型。日常记忆只在秘书按工作范围选出的候选中排序，查询 Corps 自身记忆另需批准。

内部配置名 `openai-agents` 继续标识 ChatGPT 与 OpenAI 兼容模型连接。Corps 负责 ChatGPT 登录、账户刷新、模型目录和所有模型请求，也处理连接检查和会话摘要等单次文本请求。连接沿用现有私有数据目录中的受保护记录。秘书管理工具授权、预算和回执。Corps 在独立进程中启动 Codex 或自定义程序。自定义程序沿用原工作目录、UTF-8 输入及图片封装，并使用 Corps worker 的本机环境。环境变量来源的 API Key 仅随明确选用该来源的模型请求传入，不加入 worker 的环境。

需要 Python 3.11+；ChatGPT 和 API Key 模型连接使用所选 Corps 环境的依赖，Qt 桌面另需 `pet/requirements-desktop.txt`。Windows 用户在秘书目录运行 `./scripts/start-desktop.ps1`，GUI 会自动连接本机个人服务；尚未运行时会尝试在后台启动。Linux Qt 桌面使用 `bash ./scripts/start-desktop.sh`。Web 用户运行 `./scripts/start.ps1`，Linux/macOS 使用 `bash ./scripts/start.sh`。无参数即可使用日常模式，不需要 Owner ID、Worker ID、平台凭证或手工创建 Plan。现有用户首次升级可先使用新的 `scripts/start.ps1` 或 `bash scripts/start.sh` 命令启动一次，记住原私库身份，以后直接无参数启动；旧数据库不会被搬移、合并或删除。

单独启动个人服务不会启动桌面客户端；需要桌面时请运行上述桌面启动命令。旧脚本传入的 `--no-desktop-pet` 仍可接受。

首次使用需要明确选择认证来源和模型。已有配置保留原提供方，不自动切换账户。可在桌面端打开“设置模型”，或在 Web 端打开“设置”。

Web 设置先选择 ChatGPT、OpenAI API Key、DeepSeek、其他 OpenAI 兼容服务或备用 Codex，再填写对应信息。API Key 服务可独立选择 Responses／Chat Completions 协议，都由 Corps 管理工具回合；ChatGPT 登录使用 Responses。检查已保存配置、摘要等文本调用也沿用所选协议。旧 Chat 配置保留地址和已有凭据；原来没有凭据的配置需要明确选择来源，不会擅自发送环境变量中的密钥。服务地址填 API 根地址，不包含 `/responses` 或 `/chat/completions`。

模型目录成功后可选择，也可直接输入未来新模型；目录失败仍可手填。DeepSeek 提供模型级强度信息时，按返回值显示，另提供 `none` 关闭思考；留空不发送强度参数。没有强度元数据时，其他值标为手动覆盖，不能当作模型已支持的能力。协议、模型和强度保留在本次运行绑定中；不会因失败自动换模型、改账户或重试。Codex 与自定义程序仍须显式选择。

选择 API Key 认证后，可明确选择秘书进程的环境变量作为密钥来源：OpenAI 使用 `OPENAI_API_KEY`，DeepSeek 使用 `DEEPSEEK_API_KEY`。变量需在启动秘书的环境中设置；页面不会读取或回显变量内容，运行和模型目录查询均在秘书主机使用该变量。环境变量不会自动选中。设置页在选择连接或填写所需信息后查询对应服务的模型目录，成功后可从列表选择，也可手动刷新或直接输入任意模型名称；新模型不需要代码中预设。目录结果不保证模型支持工具调用。ChatGPT 连接的目录可用性取决于账户权限；Codex 和自定义程序目前需要手动填写模型。

- `codex-app-server`：使用 Corps 内的 Codex App Server 适配器。通过 PATH（或已有的 `AIW_CODEX_PATH`）找到已安装的 Codex，沿用本机 `CODEX_HOME`、配置和登录，无需专用目录或重复登录。模型、服务地址和密钥可以留空；程序路径仅为高级可选覆盖项。Windows npm 的 `codex.cmd` / `codex.ps1` 会解析到已安装的原生程序，不通过 cmd/PowerShell 执行 shim。
- `openai-agents`：在所选 Corps 的 Python 环境中安装 Corps 的 `requirements.txt`，然后在秘书设置中选择 ChatGPT 登录或 API Key、连接和模型。API Key 地址留空使用 `https://api.openai.com/v1`；ChatGPT 固定使用公开 Responses API。连接不要求 Plane 在线。先前明确选用的环境密钥来源保持有效；新连接需明确选择凭据来源。不会自动安装依赖。
- Chat Completions 在同一 API Key 设置中选择协议；自定义 argv 程序仍可显式选择。两者不会在失败时互相回退。

Corps 管理模型进程、RPC、期限和取消，并在同一段连续执行中复用 API 客户端。秘书在私库保存规范历史、工具调用/结果和来源，工具结果按需投影，原文不因裁剪删除。工具由秘书按当前授权执行。Codex 备用沿用本机配置，保持只读沙箱、不接受审批，并关闭原生 shell、网页搜索及多 Agent；其单次模型调用仍使用临时目录。旧 `codexHome` 不参与调用，也不会自动删除旧目录。此前若设置临时 `CODEX_HOME`，请从正常已登录 Codex 的终端重启秘书。

普通提问和查询直接在对话中回答；未能从当前请求或明确的输出位置确认创建文件意图时，文件创建不会执行。对待核对的运行，“查看拟创建的文件”只读取原工具回执，展示请求的路径、内容和回执状态，不访问目标文件或重试写入；内容来自当时的模型请求，并不证明文件已创建。

确实需要操作授权范围以外的文件时，秘书保留原工具请求，在对话中提示并在“待你确认”列出文件路径和拟写入或修改的内容。用户允许后只执行这一次具体操作，将真实结果写回原模型会话并继续；拒绝则停止。文件系统错误与缺少授权分开处理，未确认的写入先核对，不自动重试。

“私人对话 → 运行过程与控制 → 查看模型交互”按顺序展示本机保存的用户输入、模型输出和工具请求/结果，可逐项展开。长内容和条目数量有限制；该视图不是每次 API 请求的完整原文，也可能包含中断时补齐的工具结果。内容可能包括私人资料，原记录留在本机。

私人对话输入框支持 `Ctrl+Enter` 或 `⌘+Enter` 发送；单独按 `Enter` 换行。

### 独立登录、运行控制和可靠文件（FD-084）

ChatGPT 登录首期支持 Windows 当前账户 DPAPI 保护的本机凭据。浏览器需要位于秘书主机；远程浏览器的 localhost 不会被当作秘书回调。需要可选 `PyJWT[crypto]` 验签依赖；组织许可、套餐调用 scope、实际账户和模型资格由登录服务决定。秘书与 Plane 不共享加密密钥或刷新令牌；导入只核对注册元数据并引导独立授权。断开连接只声明本机停用，不声称远端撤销已完成。

“私人对话 → 运行过程与控制”默认收起，展开后显示推理核心、模型/工具次数、已知回合用量及事件，并提供暂停、继续、取消、中途调整和后续请求。控制在安全边界生效；在途操作不声称已经撤销。模型或知识库配置变化会阻止原运行换连接；稍后请求也固定排队时的连接选择。工具确认与模型登录不增加平台权限。完整响应失败时不派发工具，未知副作用先对账，不自动重放。一回合可返回多个工具调用，秘书依次执行并在中断后阻止剩余调用。

纯文本文件默认创建新文件或修订副本。原文件修改使用读取版本与精确、唯一的局部替换，保留 UTF-8 BOM/换行、备份与可查看差异；截断读取不能生成整篇替换。当前原件写回能力明确关闭，`apply_edit` 不会执行比较后覆盖；复杂格式或代码任务需要对应工具/专业 Worker。秘书修订副本的恢复也生成副本，并先核对当前版本。

知识库是独立可选服务。连接设置只填 HTTPS 站点地址。秘书自动添加 `/api/secretary/` 前缀，先读取 `capabilities`，核对服务身份和 API 版本 `1.0`。按请求持久化一次搜索、三次读取及上下文预算；暂停不清零。保存笔记要求用户明确意图，保留原连接、凭据指纹、正文和幂等键；pending/unknown 与已保存、已可搜索分开。对账及状态查询必须使用原凭据；换凭据、换服务或旧记录缺少身份信息时停止查询和重发。相同服务地址不能证明仍是同一主体。

聊天入口 `/api/chat` 要求客户端提供稳定的 `requestId`，旧客户端缺少此字段会得到刷新提示。服务端在创建对话或排队前保存原内容、目标和连接选择；相同 ID 的重发返回原消息，不再次运行，相同 ID 搭配不同内容或目标会被拒绝。Web 页面在响应不明时保留提交 ID（浏览器会话存储只保存 ID/摘要，不保存消息正文）；可重发原文核对。中断在接收与排队之间时显示未知，不自动重放。明确再次提出同样请求会产生新 ID。

Corps 的最终文本只用于结果校验，不执行其中的工具动作；工具执行限于注册接口。专业任务或平台正式回执会同步结束运行，成功后释放 follow-up；失败或取消时，排队请求明确标为未执行。永久删除会话也会在原事务中清除对应运行、工具/来源正文及控制和提交记录，后续备份不会重新导出这些正文；已有备份与结果文件仍按上述保留规则处理。

删除前必须明确结束运行并核对未决副作用；暂停、待对账或取消后仍有 UNKNOWN/STARTED、pending 保存时，不删除恢复回执。会话删除与永久删除工作共用检查，删除事务内再次核对。取消后的文件/笔记对账保留 CANCELLED 状态；笔记仅查询原创建状态，不因未找到而再次提交。不能验证的结果继续保留，取消不表示副作用已撤销。
已知未执行的本地拒绝即使重试后保存了 `result: null`，仍保持未执行状态；状态查询、取消与对账不会把缺少结果当作已受理保存。UNKNOWN/STARTED 回执及实际 pending 笔记仍须核对。


私库由 v1 前向升级到 v2；首次升级前在相同私密目录保存 `personal-v1-before-fd084-*.sqlite`，失败则不升级。旧程序会拒绝 v2，不能直接降级写入。`runtime` 记录保存检查点、不可变事件/来源和副作用回执；不在每个事件中向版本历史重复复制完整上下文，也不随界面轮询返回正文。原工作、消息、记忆和既有记录版本保留。降级须停服务并人工选择完整备份，不能自动丢弃升级后的数据。

编译、mock 测试和静态审查不代表真实 OAuth、DPAPI、跨机知识库或运行效率已经验证；见 FD-084 的实际证据与限制。

原生 Windows 使用不可 breakaway、kill-on-close 的 Job Object：bootstrap 纳入 Job 后才启动 Codex；正常完成、超时或取消均终止整个 Job 并检查活动进程归零，终止结果不明则暂停秘书。不能把父进程退出或 taskkill 的返回码当作进程树终止证据。此为源码实现说明，真实 Windows 取消竞争、CLI 协议、登录刷新与模型调用尚未运行验证。

桌面默认使用 `pythonw.exe`，但 Codex 的管道引导进程使用同目录的 `python.exe`，并以 `CREATE_NO_WINDOW` 隐藏启动，避免 GUI 解释器的标准句柄启动差异。此调整不切换 Python 环境，也不改变 Codex 路径、登录目录或 Job Object 管理。`initialize` 的 `CODEX_RPC_TIMEOUT` 表示未在期限内收到握手回执；不能据此判断登录或模型服务是否正常。2026-10-25 经授权进行了同机初始化对比：命令行引导 0.28 秒成功，旧 `pythonw` 引导在 7 秒诊断期限内超时，修正后的后台引导 0.19 秒成功；三次均确认进程树已清理。该检查未调用模型，完整对话仍未验证。更新后须退出并重新启动本地个人服务，让它加载修正后的 Runtime；只刷新网页或重开桌面窗口不会更新已有服务进程。

可选择常用资料目录，也可留空、在具体工作中指定文件位置。保存一次后自动恢复，无需重启 GUI。模型服务可能按用量计费；每轮处理最多 12 次模型请求和 12 次工具调用，Corps 为最终答复保留最后一次模型请求，达到长对话阈值时最多另加一次自动摘要请求，不自动购买、充值或增加额度。一次秘书模型调用最多 120 秒，不自动重试或切换提供方。可使用 `scripts/compile-secretary-runtime.ps1` 仅编译本次涉及的 Python 与浏览器 JS，不导入 SDK、不启动服务或访问网络。

在本目录执行 `python -B -m unittest discover -s tests` 可离线核对常驻 worker、模型连接、规划核对、批准与续接、暂停恢复和工具批次。单独运行秘书整合测试可执行 `python -B tests/test_corps_brain.py`。

直接在 GUI 或 Web 对话框说出需要帮助的事，不必先创建工作。保存工作时填写“做什么”和可选的结果文件位置，然后点击“现在处理”或安排时间。Web 的“安排这项工作”默认选择“马上执行”，无需填写时间；只有选择“定时执行”才要求填写未来时间，并按浏览器当前时区处理。两种方式都保留工作版本校验与原有重复任务保护；秘书暂停时需先继续工作，提交成功不等于已执行完成。秘书在本机自动建立日常计划并执行公开信息查询、资料整理、授权文件读取和文本保存；Web 每五秒、GUI 每三秒刷新状态，界面不必等待整个模型调用完成。无后台服务运行期间不能到点执行；定时任务仅在约定的执行分钟内启动，超过一分钟窗口即标记已错过，不自动补跑。马上执行任务在同一次服务运行中正常排队无需反复确认；若停机前尚未开始，服务恢复后需选择现在执行、改期或取消。运行中断的工作先核对已有结果，不自动重放。旧安排没有执行方式记录时也先等待确认，不推测原意。Web 的“待你确认”列出这些工作，桌面“安排执行与恢复确认”显示工作报告，并提供现在处理、取消或重新定时入口。

移除工作：桌面 GUI 在聊天窗口的工作选择框下点击“移除所选工作”，也可在“工作台 → 工作与安排 → 选择工作”下点击“移除工作”。聊天窗口和工作台均提供“恢复已移除的工作”。Web 在“工作与安排 → 我的工作”的对应卡片点击“移除工作”，在“设置 → 已删除的工作”恢复。更新 GUI 后需退出并重新启动桌面程序，已有窗口不会自动增加按钮。

秘书原有文件工具仍按原授权执行。超范围文件访问、代码文件写入或不可恢复文件删除需要在“待你确认”中核对完整目标及内容，允许仅适用于这一次。普通保存到指定位置不逐次确认。适用的原有备份保存在私库旁的 `file-backups` 中。普通“移除工作”可在“已移除/已删除的工作”恢复，无需额外确认。

日常读文件、写入新文件或修订副本、列目录和搜索文件内容，在秘书进程中调用选定 Corps 项目的 `corps_tools`。这些操作沿用秘书的路径授权和回执。`list_files` 可选择递归。`search_files` 在不超过 512 KB 的 UTF-8 文件中递归查找精确文字。两个目录工具均跳过链接和敏感路径，达到扫描或结果上限时标记结果已截断。网页读取和公开搜索使用 `read_url` 和 `search`，由本机 Corps worker 处理。公开搜索默认使用 DuckDuckGo。选择其他来源或限定站点时，先确认查询和目标服务。

秘书从 [tools](tools/) 登记 SQL、导入、字幕和格式转换工具。Corps 执行 `application_execute` 的已批准调用，`playwright-cli` 由 Corps 提供。Windows 和 Linux 打包脚本将 `tools/` 放入桌面包。

SQL 助手、导入、浏览器冒烟测试、字幕摘要与其他秘书技能共用 [skills](skills/) 目录，使用标准 Markdown 技能。模型通过 `list_skills` 或 `read_skill` 发现并读取指引，然后逐项请求已登记的工具。工具批准和回执沿用现有流程。

独立运行 Corps 时，可以自动发现相邻 personal-secretary 项目的 `tools/`，也可以将 `CORPS_APPLICATION_TOOLS_DIR` 直接指向工具目录。旧版 `CORPS_APPLICATIONS_DIR` 配置仍可以指向包含 `tools/` 的目录。

使用 Corps 原生 `write-file` 或 `edit-file` 时，必须有明确的文件请求或结果路径，并逐次确认。内置 `edit-file` 先在同目录保存原始字节的独立 `.bak` 文件，结果中会显示备份路径。支持的文本编辑可在运行记录中选择“还原原件”。Windows 在能够独占文件且版本匹配时才还原原件；文件已变、无法独占或使用其他系统时保存还原副本。旧备份仍可按回执路径手动恢复。`write-file` 可能直接覆盖原件，需先核对路径与写入内容。Corps 命令也需要逐次确认，不会因此获得平台的付款或发布权限。

“暂停秘书/继续工作”控制日常处理，不是平台权限开关。模型、工具失败及未保存目标文件都会报告原因和下一步，不能仅生成提醒后标为完成。公开网页工具只使用 HTTPS GET，阻止本机/内网地址及重定向到这些地址；没有浏览器登录会话或任意 Shell。付款、发布和代码命令不属于默认日常工具范围。

Windows 设置和连接凭据使用当前系统账号的 DPAPI 保护；其他系统使用仅当前用户可读写的文件。模型密钥、平台凭证和 UI 会话不进入私人 JSON 备份。本机通过 `localhost`、`127.0.0.0/8`（包括 `127.0.0.*`）或 `::1` 直连回环服务时，Web 和 GUI 自动建立会话，不需要输入临时 token 或配对码；会话过期后读取状态即可自动恢复。此策略信任本机其他进程，并同时核对实际连接来源、Host 和 Origin，保留内部 Cookie 与 CSRF 校验。公开 HTTPS 反向代理及其他设备仍须临时配对，不依据转发头授予本机信任。旧 GUI 的本机连接文件仍兼容。

日常助手及工具位于 `secretary/assistant/`，模型配置和调用位于 `secretary/models/`，私有配置读写位于 `secretary/storage/private.py`。业务记录、版本历史和确认记录仍在原 SQLite 私库，设置及会话文件单独保存。回退前应先暂停日常处理并核对在途工作和已保存文件，再恢复旧程序并保留私库及文件备份。

使用 `scripts/compile-secretary-desktop.ps1` 可进行本子目录 Python 内存编译、JavaScript 语法编译、PowerShell 解析及可用时的 Bash 语法编译，不调用模型、网页、服务、桌面窗口或测试。编译不能证明真实模型、网页访问、DPAPI、桌面自动连接或文件操作已在运行中验证。

独立桌面分发时，先在本项目的 Python 环境安装桌面依赖和 PyInstaller，再运行对应脚本。脚本生成包含服务和 Qt 桌面的单目录包，不会安装或下载依赖。

Windows：

```powershell
uv pip install --python .\.venv\Scripts\python.exe PyInstaller
if ($LASTEXITCODE -ne 0) { throw '安装 PyInstaller 失败' }
.\scripts\package-windows.ps1
```

Linux：

```sh
uv pip install --python ./.venv/bin/python PyInstaller
bash ./scripts/package-linux.sh
```

## 专业平台连接（高级，可选）

Agent 配对通过秘书设置中的 **Control Plane Agent 连接** 与 Control Plane 的 `/ui/agents` 完成。本机自动登记和默认管理权限、远程认证与正式授权仍沿用原连接规则。日常聊天、资料查询、需求澄清和已授权的本地文件处理无需连接 Plane。

团队委派需要已连接的当前秘书进程及有效的全局 A05 计划确认权限，复用原权限消费记录；不新增授权层。可指定已知成员和 Skills，其余由统一调度处理。没有合适成员时显示等待成员；缺少模型或 Worker 时查看 Plane 的原执行准备记录，不反复创建任务。此入口只创建文字任务；不能通过任务内容授予文件或命令权限。

秘书使用 `GET /api/r1/authority/task-delegations/options`、`POST /api/r1/authority/task-delegations` 和 `GET /api/r1/authority/task-delegations/{原请求ID}`。机器身份来自原 Agent 凭据与当前 boot；请求不能指定 Owner，回执按 Owner／秘书／原请求隔离。每次只发送明确选择的任务内容，不自动上传整段历史、私库或凭据。POST 结果不明时保存原请求并只查询 GET，不退回旧专业任务接口。

询问当前计划和任务状态时，秘书使用只读 `GET /api/r1/authority/plan-overview`，不创建动作申请或消耗次数。本机已启用秘书查看默认管理员 Owner 的计划；远程秘书只能查看当前授权范围内的计划。结果包含计划与任务各自状态，并明确标记截断。连接失效和权限拒绝分别提示；本机会话失效时，秘书可重新确认会话后重试一次只读查询。

提交前先在私库保存固定请求 ID。未确认的提交及重启后的在途任务只查询原准备记录，不自动重发或重复创建；缺 Worker、模型、授权或执行预算时报告具体缺项，不把任务创建标记成完成。收到 Worker 的 PASS 报告才标记完成，REPAIR_REQUIRED、失败、取消及等待输入均分别报告。平台等待输入的问题在“工作问题与人工控制”处理。移除工作或暂停秘书会停止本地跟踪和后续工具操作，已经提交的平台任务不会因此撤销；停止专业任务需要在平台操作。

升级需同时重启平台和秘书；Web 刷新，GUI 退出后重开。新增委派记录使用现有私库 decision/work/message 记录，不修改数据库表结构。回退前先核对并停止或等待已提交的平台任务，保留原请求记录；回退代码不会撤销已创建的专业任务。

需要 Python 3.11+，默认直连本机 Corps 核心，API 连接使用 Corps Python 环境中的依赖，Codex 是备用模型通道。本机 Plane 的 loopback 连接自动登记到配置的管理员 Owner，不做单独 Owner 登录；远程连接在 `/ui/agents` 创建专属配对邀请，核对身份后启用当前进程。普通 Worker 注册或 capability 不代表秘书的 Agent 身份。不同设备各自管理模型连接，不假定能够读取对方的凭据文件。分系统启动与连接步骤见 [快速开始](../aiw-de/docs/current-zh/QUICK-START.md)。

`AIW_PERSONAL_CREDENTIAL` 已退役；启动脚本会从秘书进程环境中移除它。正常配对凭据保存在本机专属设置中；高级预配置 Agent 可使用 `AIW_AGENT_CREDENTIAL`，REMOTE 证书使用 `AIW_AGENT_CLIENT_CERT`、`AIW_AGENT_CLIENT_KEY` 及可选的 `AIW_AGENT_SERVER_CA`。可选 `AIW_PERSONAL_MODEL_COMMAND` 是用户选择的模型程序 argv JSON 数组；程序从 stdin 读取私人上下文，将最多 16000 字符的答复写到 stdout。不会启用 shell，模型子进程不继承 Agent 凭据。未配置模型时仍能维护私人记录和提交已有固定能力，但不会伪称已调用模型。

在本仓库根目录可直接使用交互启动脚本：

```powershell
.\scripts\start.ps1
```

Linux、macOS 或 Git Bash 使用 Bash 脚本（需要 Bash 和 Python 3.11+）：

```bash
bash ./scripts/start.sh
```

Bash 版本使用相同的交互流程、默认值和 `AIW_PERSONAL_*` 配置变量，参数采用 `main.py` 的长选项名称，另有 `--python` 指定解释器（默认 `python3`）。运行 `bash ./scripts/start.sh --help` 查看完整选项。请作为独立脚本运行，不要用 `source` 加载。

```bash
bash ./scripts/start.sh --owner-id O-EXPLICIT-ID --worker-id agent-123 --platform https://platform.example --data-root "$HOME/private/aiw"
```

高级启动可传入已配对 Agent 所属的 owner ID、Agent ID（参数名仍为 `--worker-id`）和 Control Plane 地址；它们必须与配对设置一致。凭据从已保存 Agent 设置或 `AIW_AGENT_CREDENTIAL` 读取，启动脚本不再提示输入旧的个人凭证。对 loopback 使用明文 HTTP 时需显式允许；REMOTE 连接只允许 HTTPS/mTLS。私人数据目录默认 `$HOME/.aiw-personal`，UI 默认 `127.0.0.1:8766`。

可预设 `AIW_PERSONAL_OWNER_ID`、`AIW_PERSONAL_WORKER_ID` 和 `AIW_PERSONAL_PLATFORM`，用于高级预配置连接；这些身份值必须与 Agent 配对一致。脚本参数优先于对应环境变量；支持 `-OwnerId`、`-WorkerId`、`-Platform`、`-DataRoot`、`-HostAddress`、`-Port`、`-PublicOrigin`、`-AllowLoopbackHttp` 和 `-Python`。不要通过命令参数输入 Agent 凭据或私钥。

```powershell
.\scripts\start.ps1 -OwnerId O-EXPLICIT-ID -WorkerId agent-123 -Platform https://platform.example -DataRoot D:/private/aiw
```

原有 Python 命令行继续要求显式身份和平台参数：

```powershell
python main.py --owner-id O-EXPLICIT-ID --worker-id agent-123 --platform https://platform.example --data-root D:/private/aiw
```

默认个人 UI 监听 `127.0.0.1:8766`，监听成功后自动尝试在默认浏览器打开 UI 地址，本机访问直接进入工作空间。浏览器打开失败不影响服务，可手动访问控制台显示的地址。远程模式在终端打印五分钟有效、最多五次尝试、使用后失效的一次性配对码，码不放入 URL。无桌面或远程部署可通过 Python/Bash 的 `--no-browser` 或 PowerShell 的 `-NoBrowser` 关闭自动打开。每个服务有独立 HttpOnly/SameSite 会话与 CSRF token，严格验证 Host/Origin，不接收平台 cookie、不开放 CORS 或 iframe。远程监听必须明确配置 HTTPS 反向代理的 `--public-origin`。平台的明文 HTTP 仅在用户明确使用 `--allow-loopback-http` 且 URL 为回环地址时接受；禁止凭证随重定向转发。

每个 owner/Worker 使用独立目录与身份记录；复制他人的数据库会被拒绝。私人数据目录的操作系统访问权限由用户管理，尤其是 Windows ACL。平台启用、能力签发和个人 UI 本地启用相互独立。参考进程每次启动生成新 boot UUID，通过 `/sessions` 使旧许可失效并要求平台重新明确启用；平台重启同样失效。服务器能核验声明的 boot 与凭证，不能检测自定义实现隐瞒的物理进程重启；这不赋予其超出已授能力的权限。

自动打开会跳过检测到的 SSH 会话、Windows 服务会话，以及没有 `DISPLAY`/`WAYLAND_DISPLAY` 的 Linux 或其他 Unix 会话。桌面检测依据环境信息，不能保证浏览器一定可用；普通桌面终端仍会尝试打开。

## 自定义模型程序（高级兼容）

纯文字请求继续将提示原文以 UTF-8 写入 stdin。带图请求使用 `aiw.private-model.images.v1` JSON 协议，含 `format`、文字提示 `instruction` 和 `images`。每张图片含 `id`、`mime`、`sha256` 和原图 `base64`。自定义程序应将这些图片传给视觉模型，并将文字答复写入 stdout。秘书发送前校验每张图片的格式、大小及摘要。

日常模式优先使用界面中保存的模型连接。自定义程序可在 Web 设置中选择高级方式，或在启动前设置 `AIW_PERSONAL_MODEL_COMMAND` argv JSON 数组，首项为程序路径；程序从 stdin 读取 UTF-8 上下文，将答复写入 stdout。程序自身的权限由用户管理，不能将其视为受限日常工具沙箱。Web 和 GUI 会显示未配置模型、程序启动失败、调用失败、超时或回复格式错误等明确提示；错误响应只含固定诊断，不回传私人上下文、原始模型输出或子进程 stderr。

## Agent 配对与连接故障

LOCAL Control Plane 连接会从本机 loopback 自动登记到配置的管理员 Owner（默认用户名 `admin`）。Plane 必须预先配置管理员密码和 `ADMIN` 角色；秘书不会要求再次登录或保存该密码。连接不需要配对码，每次启动都会重新建立并确认本地 Agent 会话。REMOTE 连接仍使用专属 Agent 配对邀请，并由 Control Plane 人工批准和启用当前进程。收到 `/sessions` 的 401 时，检查 Control Plane 地址、Agent 身份、凭证状态和证书配置；已撤销身份不能恢复。REMOTE 必须使用 HTTPS/mTLS，并检查 Agent 客户端证书、私钥和服务端 CA。不要把配对邀请、证书私钥放进聊天、命令参数、URL 或日志。

## Windows 桌面秘书（高级及旧版兼容）

新版本桌面秘书可自动启动并连接本机个人服务，使用同一组私人记录和业务接口。它提供可拖动的透明女性角色、屏幕边缘吸附、可切换置顶、文字对话、模型设置、待确认操作和工作安排，以及 Windows 托盘菜单。Web 保留完整功能。桌面端只支持 Windows，要求 Python 3.11+ 含 Tk；无需安装第三方 Python 包，也不会自动下载安装依赖。以下手动配对方式仅用于旧服务、手动指定连接等兼容场景；正常使用不需要这些步骤。

更新后需要重新启动个人服务，让本机免配对策略生效；本机 Web 和 GUI 此后直接连接。专业平台的进程许可仍遵循原规则。日后单独启动或关闭桌面 UI，不会重新启动 Worker，也不会自动启用专业动作申请。下面步骤仅供旧服务兼容使用。

1. 在已经登录的 Web 页面进入“状态与备份 → 连接桌面秘书”，选择“生成桌面配对码”。
2. 在本仓库根目录的另一个 PowerShell 终端运行：

   ```powershell
   .\scripts\start-desktop.ps1
   ```

3. 在桌面连接窗口填写与服务启动终端一致的地址（默认 `http://127.0.0.1:8766`），粘贴新配对码。桌面端不填写平台凭证、Owner ID 或 Worker ID。
4. 点击人物打开聊天，选择工作或点击“日常对话”。复杂内容通过“工作台”弹窗填写。聊天使用秘书设置中保存的模型连接；`AIW_PERSONAL_MODEL_COMMAND` 只用于选定的自定义程序方式。未配置模型时，仍可保存工作和维护表单。

使用不同端口或解释器时：

```powershell
.\scripts\start-desktop.ps1 -Service http://127.0.0.1:8877 -Python C:/Python312/pythonw.exe
```

桌面端仅连接带显式端口的本机 HTTP/HTTPS 服务，不使用环境代理，不跟随重定向；HTTPS 使用系统默认的证书验证。首次也可先用尚未使用的服务启动配对码连接桌面，再在桌面“连接与设置”生成新码，供 Web 登录。每个界面有独立的内存会话；配对码五分钟有效、最多五次尝试且只能使用一次。生成新码会替换前一枚未使用码，现有登录会话保持有效。Cookie、CSRF token、配对码不会保存到桌面配置文件或放入启动参数/URL。

右键人物或托盘图标可打开对话/工作台、刷新状态、暂停动作申请、切换置顶、隐藏/显示人物、打开 Web 或退出桌面界面。托盘不可用时禁用隐藏人物，保留退出入口。关闭对话或表单窗口会隐藏该窗口并保留当前录入；退出桌面界面不会停止服务或回滚已发送操作，等待结果时退出会明确提示核对原回执。

两种 UI 的状态以最近一次读取为准，可手动刷新。版本冲突不会覆盖他人修改；刷新后重新载入相应记录再保存。目标提案须先本地预览并核对精确原文/摘要；编辑来源字段后原确认失效。提交尝试后只提供原 ID 回执查询，UNKNOWN/网络异常不会触发自动重发。平台问题、资料、取消和备份仍可通过菜单打开 Web 完成。

安排表单展示并固定载入时的私人正文、Plan 引用、状态及版本。普通刷新发现记录变化时会禁用安排确认，必须点击“重新载入所选工作”并核对内容。目标窗口的“原请求回执与历史”从已持久化的 SELECTED_GOAL 决策载入原请求；退出重开或重新配对后仍可选择原 SENDING/UNKNOWN/RECORDED 请求查询。历史查询与当前预览分别展示，历史入口不会启用重发。

Web 再次配对使用原有的 `ui/app.js` 和 `ui/console.css`，避免旧进程不认识新增静态资源路由而导致按钮未绑定。配对处理在其它页面初始化前绑定；仅在用户显式生成时读取当前会话 CSRF 并请求新码。点击后立即显示等待信息，十五秒未完成会报告超时，不自动重试。旧进程缺少 `/api/pairing` 时明确提示更新并重启；脚本未加载时保留“配对组件尚未就绪”的提示。更新后先强制刷新页面；若提示接口尚不支持，需重启个人服务并重新配对。独立的 `pairing.js`/`pairing.css` 保留兼容旧页面引用，按钮绑定标记防止重复请求。

桌面界面由 `pet/desktop_webview.py` 提供，通过 `pet/desktop_client.py` 连接私人服务。人物素材位于 `ui/assets/`。

`scripts/compile-secretary-desktop.ps1` 仅做 Python 内存编译、JavaScript 语法编译、PowerShell 解析和可用时的 Bash 语法编译；不导入 Tk/Win32 模块、不打开窗口或启动服务，不运行测试、模型、网络、下载或打包。编译通过不代表透明窗口、托盘、多显示器或多界面配对已在桌面验收。

在包含其他未提交工作的目录中，可用 `-Revision HEAD` 编译实际提交版本中的 Python 和独立配对脚本。启动脚本必须与该版本逐字节一致，才继续做 PowerShell 语法解析。临时 JavaScript 源文件编译后删除，不保留可分发产物。

## Web 使用与恢复

个人页面使用与 Web Console 一致的深色配色、卡片和表单样式。配对登录后，通过固定导航切换工作总览、工作与安排、私人对话、代理策略、平台协作、私人资料以及状态与备份；每次只显示当前分区，窄屏导航改为横向排列。

工作安排和私人对话按工作标题选择，安排与取消操作自动带入当前私人版本。策略和资料可从已有记录载入编辑；修改策略仍须重新勾选确认。总览数量、对话内容和待处理请求均来自私人状态快照，页面显示读取时间；登录后的可见页面每五秒读取一次私人状态，也可手动刷新。完整状态和单条记录的 JSON 放在可展开的详情中。

分区切换不会读取平台问题、调用模型或启用动作申请。平台协作仍须先显式生成本地预览，再核对原文与摘要并确认提交；修改预览来源字段后须重新预览。页面不自动重发未确认请求，也不改变平台授权、本地启用或配对会话的边界。

私人资料中的“删除草稿”只移除当前草稿，可在同一列表恢复；其他窗口已修改时拒绝删除。永久删除需要明确确认，清除内容及内容历史，只保留不含正文的编号／版本标记，防旧窗口操作重建后的资料。已下载或导入的备份副本不会随之修改。

私人对话中的“移除对话”会放入设置中的已删除工作，可恢复；不会同时删除记忆。长期记忆可以纠正、查看来源、移除和恢复；移除后不参与后续对话。永久删除必须明确确认；来源对话和备份副本仍然保留。

“状态与备份 → 恢复私人备份”接受不超过 15 MiB 的导出 JSON，确认后新增对话、记忆、被动草稿和模板，不覆盖当前资料。工作先放入设置中的已删除列表，恢复工作后才可由用户重新安排。旧运行、安排、平台绑定、授权、路径权限和待发送请求不会启用，完整原包只作为历史副本随后续备份导出。同一份原包重复导入不会再生成资料。模型连接和登录凭据不恢复；用户自行写入对话的敏感原文仍属于私人资料，备份需自行妥善保管。

草稿删除入口在 Web 的“私人资料 → 资料列表 → 草稿”，选中类型后在对应卡片点击“删除草稿”；桌面 GUI 目前不提供私人资料列表。工作列表里状态为 DRAFT 的私人工作是另一种记录，当前可在 Web“状态与备份 → 取消安排或撤销私人策略”选择“私人工作”取消，取消不等同于删除。

未关联专业 Plan 的新安排走本机日常助理执行器，使用私有日常计划，不需要平台 API 或专业 Worker。`POST /api/r1/authority/personal-plans` 和 `GET /api/r1/authority/personal-plans/{原工作ID}` 仍作为高级平台草稿创建和查询入口保留，但不参与默认日常安排。它们原有的身份、进程和权限契约不变。

新安排和“现在处理”均由秘书统一规划；显式关联的专业平台 Plan 会作为准备任务的目标。已存在的旧版高级安排仍保留原协调处理方式。托管、读取范围、执行权限及专业 Worker 链路继续有效；不会把“创建 Plan”或“发送启动请求”显示为任务执行完成。

私人工作也可关联一个已在平台明确确认托管的干净 Plan 草稿。安排时固定业务版本和内容摘要，只接受未来整分钟；错过时间或内容变化后要求重新确认，不追赶。未执行或受阻时，工作卡片显示原因及报告时间；启动待确认、等待处理、等待补充信息、任务失败和后台异常也有对应报告，报告保存在私人版本历史中。旧的无 Plan 安排到期后报告“未执行”，不会再仅生成提醒后标记为完成，也不会自动补发旧私人说明。每次专业完成只在平台记录真实事实；个人协调读取当前源 attempt 后请求有界推进。额外修复、技术重试、仅重评、模型、审批、发布、删除等仍各自受固定能力约束。

私人策略关联已经人工确认的精确平台能力，模型只能建议是否申请，不能扩展动作/参数/预算。DENY 原文留私库，仅发送最小禁止投影及私有版本摘要；先在平台收窄并暂停，再落私库，失败继续暂停。解除禁止或交回须在平台明确操作。

决定与 outbox 同一私库事务提交。请求 ID 和原信封保持不变；响应丢失先查原回执，仅在确认不存在时重发原信封。UNKNOWN 只查询，不重放、不退款、不换 ID。平台人工对账需固定 attempt 和明确证据；不会自动启动重试。私人数据库/平台实例标识不匹配时停止处理。备份包含私人记录、outbox 与回执副本，包含业务参数但不包含平台凭证或登录会话；恢复后仍须人工重新启用。

## Control Plane Agent 配对与计划授权

确认操作统一使用项目的 `workspace-confirm` 布局：秘书和 Control Plane 共用网页确认组件，显示说明、操作对象、取消和确认按钮，删除操作使用危险色；布局跟随 HUD/RPG 主题和当前语言。Qt 托盘停止服务的确认使用同样的分区和主题色，不使用系统原生确认框。默认聚焦取消，按 Esc 取消，不提交操作。尚未进行浏览器和 Qt 视觉运行检查。

从秘书 **设置 → Control Plane Agent 连接 → 打开 Agent 配对页面** 进入 Control Plane 的 `/ui/agents`，创建一次性邀请后连接秘书。秘书确认连接只会提交配对邀请，不会授予业务权限。返回 Control Plane 页面后点击“刷新待确认 Agent”，再确认秘书身份并启用当前进程；此时没有初始动作 Grant。之后可在 Control Plane 的 `/ui/authority` 按具体任务管理动作范围、期限和累计次数。浏览器窗口被拦截时，可复制一次性邀请到秘书表单；邀请应按凭证保密。

Qt 桌面通过系统浏览器完成 Control Plane 登录；浏览器中的秘书设置与桌面共用同一本地服务。跨窗口传递只接受对应窗口及来源的配对邀请，秘书侧点击连接仅确认配对目标，不启用 Agent 或批准 Grant。Control Plane 不回调秘书服务。凭证不放入 URL、浏览器 Storage 或模型提示；连接文件使用既有私有配置保护（Windows DPAPI）。连接过程不移动原 SQLite 私库，也不改动其物理目录身份；已绑定私库只能重新连接原 Agent 身份。备份仍不包含连接凭证。

秘书已有 Agent 身份或已保存配对凭据时，新的配对邀请会在发送给 Control Plane 前被拒绝；请使用“检查连接状态”继续原连接。需要同时连接另一台 Control Plane 时，应使用另一份 `--data-root` 启动独立秘书实例，分别保存各自的 Agent 身份和私人数据。

若本机 Plane 更换了数据库，即使管理员仍叫 `admin`，其 Owner ID 也可能变化。要继续跟进原有任务，请连接使用原数据库的 Plane。要使用当前本机 Plane，请在原秘书的「Control Plane 连接」中选择「重新配对本机 Plane」，核对已保存的本机地址后确认。秘书会用新 Agent 登记，保留原数据目录、端口、私人对话、图片和模型设置。

重新配对会封存旧平台的授权、待发请求和运行记录，原排程需要重新确认。在「状态与备份 → 已封存的运行记录」可查阅原运行和过程事件，也可下载私人备份核对原记录。从对话的处理过程可以查看该消息的封存记录。若登记回执中断，请用「继续重新配对本机 Plane」查询或重试同一个新 Agent。新版私库需用支持重新配对的秘书程序打开。

REMOTE 首次配对必须在 Control Plane 确认 Agent 身份并启用当前进程；LOCAL 自动登记并建立会话后会启用计划和任务的常规动作（A01–A10）及专业问题回答（A19_ANSWER）。这些默认权限覆盖当前 Owner 的计划和任务；审批、发布、删除等仍由 Control Plane 单独授权。LOCAL 每次启动都会建立新 boot 会话并在 loopback 身份确认后自动启用；REMOTE 重启后保持禁用，必须由用户在 Control Plane 明确启用。已有权限记录和累计用量保留，原有同动作限期授权保留为历史。远程证书轮换须由 Control Plane 人工核对并批准新指纹，之后仍需建立新会话并重新启用。已有托管计划的期限和暂停状态不会由配对流程自动更新。

秘书发现当前进程未启用或授权范围不足时，会保留原工作和回执供核对；需要增加 Grant 时，在 Control Plane 人工处理。Agent 收到的状态变化消息只包含资源类型、ID 和版本，随后通过已授权 API 拉取权威状态；通知本身不授予权限，也不执行工作。Control Plane 离线恢复或通知重投不会绕过人工确认。进程重启、证书轮换或撤销后均需遵循 Control Plane 显示的状态；新进程不会继承旧进程启用状态。已提交工作的回执仍按原请求 ID 核对，不会生成新标识自动重放。

跟进专业任务时，秘书可以使用有效范围内的 `A19_ANSWER` 回答原任务已经明确说明的问题；每个问题版本最多追加一次模型判断。原请求没有的信息、需要人类判断的问题或权限不足，会显示“工作需要你补充信息”，链接到平台的原问题。当前通知在秘书界面内显示，没有发送邮件或外部消息。

选择计划后，向导现在可以同时确认 **文件执行范围**：选择已登记项目，核对允许访问的文件或子目录，决定是否允许修改和本地 Git 操作。页面尝试匹配请求中的项目路径和唯一文件名；有歧义时必须选择项目。保存前从所选仓库解析当前 `HEAD` 为完整提交号，在项目统一确认框中展示仓库、文件范围、固定基线、工具和有效期。确认后在同一事务内保存托管、读取范围、代理动作及执行政策，不要求填写 JSON。有效的原计划代理权限默认保留，不重新发放或重置累计次数。已保存请求使用完整内容摘要核对，重试原申请不会重新授权。

保存按钮固定显示“确认代理与文件执行范围”，不再随勾选状态改名；旁边明确提示本次是否包含文件范围及不能保存的原因。标题旁“前往保存授权”定位到保存区域。授权数据未加载完成时不能保存，避免使用不完整的权限目录。

新建计划的版本号 `0` 是有效版本，保存时必须原样传递；缺少计划时才发送 `null`。前端不会将 `0` 按空值处理，避免平台以“请先读取并核对计划内容”拒绝并回滚整次授权。

日常连接和授权使用独立页面 `/ui/agents`；`/ui/authority` 保留身份、执行控制和审计等高级管理。原来带 `secretarySetup` 或 `planId` 参数的高级页面链接会转到新页面并保留参数。两个页面的桌面布局均由整个内容区域滚动，滚动条覆盖设置表单与高级面板，不再只滚动标签页内部。保存失败原因保留在保存按钮旁，不会被请求结束后的状态刷新覆盖；失败不代表已授权。

执行政策的规则增加可选 `baseRevision`，记录经人工确认的不可变 Git 提交（40 或 64 位）；缺省时沿用旧规则，序列化不输出该空字段。原计划业务说明和草稿内容摘要不变。专业准备目录从政策读取该基线，AgentFactory 和工具操作同时核对基线。仓库路径只用于匹配已登记的真实引用，不将任意本地路径当成有效仓库标识。授权通过后重新读取当前模型、方法和仓库选择，继续原工作，不沿用授权前缺少依据的模型选择。准备基线时检查所选路径是否存在于提交、是否有已跟踪文件的未提交修改；不自动提交。专业任务使用已提交内容，不包含未跟踪文件。

“已完成授权，检查并继续”分别显示缺少进程启用、计划托管/文件范围、Git 基线、模型、执行暂停/到期、原请求未核对或工作忙碌，不再统一显示“授权条件尚未满足或秘书正在忙碌”。自动检查也会更新申请卡片中的具体原因。

计划检查会一次列出当前进程启用、计划托管、计划读取范围、文件执行政策和模型的缺项；托管不存在、由其他 Agent 管理、暂停/到期分别提示。后台异常导致的本地停止与平台实际状态分开显示。LOCAL 在启动时自动登记或复用身份，并通过新 Agent boot 会话恢复其本机进程权限；REMOTE 仍需由 Control Plane 用户启用新进程。待批准 REMOTE 身份只能建立禁用会话并读取连接状态。私有 `GET /api/platform/diagnostics?planId=...` 经本地会话认证，只使用已有进程会话执行 GET，不启用、不创建会话、不授予权限、不提交任务；输出缺项及最近后台异常类型，不输出凭证。

**当前边界：**项目必须先在平台登记并有 Git 提交；向导不会初始化仓库、创建首次提交、解除暂停或撤销、启动专业 Worker、添加模型，也不会授权任意命令。既有执行预算及用量保留；强制预算模式缺少预算/定价时明确阻止保存并指向高级设置。更新文件范围会替换此计划的旧工具和命令范围，确认框会提示；高级命令配置仍在原入口。模型与专业 Worker 实际可用性继续由平台在准备任务时检查。创建草稿或完成代理授权不代表文件执行已经完成。

更新秘书或 Control Plane 代码后需分别重启对应服务并刷新秘书页面。该本地自动登记路径以及远程配对、证书签发/轮换和 mTLS 尚未在真实环境进行端到端验证。

## 私人知识库

秘书可选连接独立的 `knowledge-base` 服务。在该项目中按 `README.zh.md` 构建 JAR，并按 `deploy/personal/README.md` 准备个人模式、HTTPS 代理和凭据。与控制平面同机时，可将知识库后端设为 `8081`，避免占用控制平面的 `8080`，并同步调整代理上游。

示例 `config.toml`（域名、文件和工作区按实际环境填写）：

```toml
workspace_root = "D:/apps/knowledge/data"
http_bind_host = "127.0.0.1"
port = 8081
personal_knowledge_enabled = true
public_base_url = "https://knowledge.example.com"
secretary_credentials_file = "D:/private/knowledge/secretary.json"
trusted_proxy_secret_file = "D:/private/knowledge/proxy-secret"
```

在 `knowledge-base` 仓库根目录构建并启动后端，使用 JDK 17 或更高版本，并为知识库准备独立可写工作区。代理密钥和秘书令牌须分开保存。凭据文件保存令牌摘要、授权集合与 `knowledge:read` 范围；只有需要保存笔记时才授予 `knowledge:note:create`。

[秘书知识库客户端](knowledge/client.py) 与知识库服务端统一使用 `/api/secretary/`。连接设置只填写 HTTPS 站点地址，不附加 API 路径。确认 `GET /api/secretary/capabilities` 返回 HTTP 200 和版本为 `1.0` 的 JSON，再验证搜索、读取、笔记创建及按幂等键查询创建状态。秘书设置中的「私人知识库」填写站点地址和独立 Bearer 令牌，并启用连接。用一份已知资料核对搜索结果、正文和来源链接。

## English operations

The Control Plane manages the Secretary as a generic Agent. LOCAL connects directly over loopback and auto-enrolls to the configured administrator Owner (default username `admin`) without interactive Owner login or an invite. The Plane must already have an administrator password and `ADMIN` role configured; the Secretary never requests or stores that password. Each new process session is enabled with the existing Plan and Task defaults. REMOTE still uses a one-time pairing invite, human approval and explicit process enablement, with HTTPS and mutual TLS. Certificate rotation requires human approval. The Agent initiates requests and pulls state-change references; notifications do not grant authority or carry work instructions.

Web 的“查看工作详情”以独立窗口展示工作说明、最新结果或失败原因、安排、已保存文件及本地处理步骤；原始 JSON 收在“原始数据（排查时使用）”中。打开详情后后台仍读取最新状态，但不会替换正在阅读的内容；有变化时提示“有新记录”，点击“更新详情”后才切换。关闭详情后列表显示当前状态。失败原因在工作卡片中也会单独突出显示。

Run this Agent in the user's own environment. Use Python 3.11 or newer. In **Control Plane Agent connection**, enter the local loopback Control Plane origin for automatic local enrollment, or use a one-time invite for a remote connection. LOCAL binds to the configured administrator Owner without interactive login or invitation, and receives only the existing Plan and Task defaults. The Plane must already have an administrator password and `ADMIN` role configured. REMOTE requires HTTPS, mutual TLS, human approval and explicit process enablement. Configure additional action scopes in `/ui/authority`; certificate rotation needs human approval. See [remote mTLS deployment](../aiw-de/docs/current-zh/AGENT-MTLS-DEPLOYMENT.md) for server keystore/truststore settings and Agent certificate variables. Never place credentials or private keys in commands, URLs, logs or model prompts. `AIW_PERSONAL_CREDENTIAL` is retired; advanced preconfigured connections use `AIW_AGENT_CREDENTIAL` and the `AIW_AGENT_*` certificate settings.

Run `./scripts/start.ps1` for Windows or `bash ./scripts/start.sh` on Linux, macOS or Git Bash. Normal startup does not require Control Plane IDs or credentials; choose local loopback auto-enrollment or a remote invite in Secretary settings. For advanced preconfigured connections, the scripts accept `AIW_PERSONAL_OWNER_ID`, `AIW_PERSONAL_WORKER_ID` (historical name; value is the Agent ID), `AIW_PERSONAL_PLATFORM`, and `AIW_AGENT_CREDENTIAL`; REMOTE additionally uses the `AIW_AGENT_*` certificate settings. Parameters override matching identity/address values. A loopback HTTP Control Plane requires explicit consent. Do not use `AIW_PERSONAL_CREDENTIAL` or the removed `--prompt-credential` option.

The Worker attempts to open the private UI in the default browser after binding its listener. It skips this in detected SSH sessions, Windows service sessions, and Linux/other Unix sessions without DISPLAY or WAYLAND_DISPLAY. Desktop detection uses environment hints and cannot guarantee browser availability. If no browser opens, use the printed address. Use `--no-browser` with Python/Bash or `-NoBrowser` with PowerShell to disable this behavior. Direct loopback access from localhost, 127.0.0.0/8 or ::1 connects automatically without a pairing code. Remote access still requires the one-time pairing code from the terminal. Host, Origin, session cookies and CSRF checks remain enforced. The code is never included in the browser URL. Restart always leaves processing paused. Remote access needs an explicit HTTPS reverse proxy. The private UI has its own session and never imports the platform session database.

Check the original receipt after transport failure. Resend only the exact pending envelope when the server confirms that no receipt exists. Never replay UNKNOWN. Human takeover and revocation block new starts; truthful running results may still be recorded. A new credential, grant, Worker, process or private backup cannot reset platform consumption or deduplication.

Actual migration, imports, cutover and cleanup remain disabled. No old secretary mode or compatibility bridge is provided.

## 验证范围

### 手工停止 HttpServer（Windows）

在仓库根目录运行：

```powershell
.\scripts\stop.ps1
```

如运行的是尚不支持停止接口的旧服务，或正常停止无法完成，可显式强制停止：

```powershell
.\scripts\stop.ps1 -Force
```

自定义端口或 Python：`scripts/stop.ps1 -Port 8766 -Python 'C:\green\python312\python.exe'`。默认正常停止，控制会话不读取私人记录，也不会自动启动服务。`-Force` 只在正常停止未确认时，核对指定端口对应的本仓库 Python 秘书进程和当前 Windows 用户，然后终止它；不批量停止其他 Python 或 Qt，不删除私库和设置。强制停止会中断当前操作，重新启动后请核对已有结果，避免重复执行。

Qt 托盘的“退出秘书并停止本地服务”在监听端口关闭后退出桌面；“退出桌面界面（服务继续运行）”继续保留后台服务。正常停止先关闭 HTTP 监听，再做后台清理（可能约 25 秒），端口关闭不代表后台清理已经全部结束。已运行的旧代码须先停止，再启动才能加载修复。以上为静态实现，尚未实际运行退出验证。

`scripts/compile-personal-secretary.ps1` 仅运行离线生产 Java 编译、Python 内存编译和浏览器 JavaScript 语法编译，不运行服务、模型、测试、网络或迁移。编译通过不代表并发、会话、SQLite/PostgreSQL、故障窗口或浏览器流程已运行验证。

## Formal work questions (FD-028)

### Send selected requirements to the wish pool (FD-105)

After the local preview and explicit confirmation, the existing goal-proposals endpoint saves the selected requirement as an ordinary wish draft for the authenticated Owner's console account. It does not create or run a software plan. The receipt includes the wish ID and a link to the wish pool. Repeated submission returns the original receipt; older receipts without a wish ID stay unchanged. A receipt lookup never recreates or resubmits work. Continue clarification and workflow preparation from the wish pool.

The duplicate recommendation service and software-plan adoption endpoints have been removed. Historical task reports and the read-only software delivery report remain available; their records are not deleted.

### Conversation shortcuts and history (FD-119)

The conversation log searches local conversation titles and saved summaries. Earlier messages remain available through the existing paged history. Switching conversations keeps unsent text in this page; a page reload does not preserve these drafts. Shortcuts only fill the composer and never submit a request automatically.

Each reply has a processing-details button. It looks up the saved run and delegation receipts by that exact message, including runs outside the recent-run list. Events, model interactions, file requests and controls reuse the existing viewer. A platform execution link comes from the saved delegation receipt, not from a guessed current task. Viewing details does not call a model or restart work.

The private UI can read platform questions within the exact PLAN read scope. Select the goal, necessary context and original answer, preview the projection locally, then explicitly queue it with a current A19_ANSWER or A18_BUDGET grant. The platform verifies the original projection digest and exact envelope; private chats, policies, templates and credentials stay local. The private outbox retains the original wrapper and request ID for receipt reconciliation. See [the secretary specification](../aiw-de/openspec/specs/secretary/spec.md). Ordinary answers do not grant execution or extra budget.

## Agent mTLS deployment reference

For Control Plane certificate configuration and rotation procedures, see [remote mTLS deployment](../aiw-de/docs/current-zh/AGENT-MTLS-DEPLOYMENT.md). A revoked Agent identity cannot be reactivated; REMOTE requires a new pairing, while LOCAL requires a new private Agent identity.
