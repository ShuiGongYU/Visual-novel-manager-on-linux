# AGENTS.md

VN Manager 是面向 Linux 的视觉小说启动器，封装 Wine / Proton，提供 prefix 与 runner 管理、游玩时长统计、VNDB / SteamGridDB 元数据、Google Drive 存档同步等功能。

本仓库是长期独立维护的 fork，不再同步上游。当前正在把 Qt Widgets 界面整体重构为 Qt Quick / QML，本文件同时约束现状代码和重构工作。

## 1. 运行与环境

- Python 3.13，依赖见 `requirements.txt`（PySide6 6.11）
- 源码以 `vnmanager/` 为根，模块之间按包导入（`from core import config`、`from core.game_manager import GameManager`、`from services.desktop_service import DesktopService`），必须在 `vnmanager/` 目录内或把它加入 `sys.path` 后运行

```bash
python -m venv venv && venv/bin/pip install -r requirements.txt
cd vnmanager && ../venv/bin/python launcher.py        # GUI
cd vnmanager && ../venv/bin/python launcher.py -h     # CLI 选项
```

- 用户数据在 `~/.local/share/vn-manager/`（`.games.json`、`.prefixes.json`、`.userconf.json`、`tracking/` 等），调试时不要改动真实数据，必要时先备份或另设 `HOME`
- 打包：AppImage 与 Flatpak 由 `.github/workflows/` 构建，本地 Flatpak 见 `flatpak/build-local.sh`

## 2. 目录结构（现状）

| 路径 | 内容 |
|---|---|
| `vnmanager/launcher.py` | 入口：日志、翻译、GUI / CLI 分流，启动时向 core 注入 Qt 探测 |
| `vnmanager/core/` | 纯 Python：`config`、各 `*_manager`、`model/`、`launchers/`、`timetracker/` 的平台适配、`events.Event` |
| `vnmanager/services/` | Qt 边界：`workers/`、`ManagedThread`、同步服务、`DesktopService`、`timetracker/` 的 Qt / DBus 部分、启动前同步管线 |
| `vnmanager/locale/` | Qt 翻译文件 `.ts` / `.qm` |
| `vnmanager/vn_winestuff/` | 解码器安装脚本等 Wine 辅助资源 |
| `game_import_jsons/` | 引擎 / 厂商的游戏导入模板 |
| `tools/` | 开发工具（QML 组件画廊等），不随程序打包 |
| `flatpak/`、`.github/workflows/` | 打包与 CI |

## 3. 通用编码约定

- 遵循现有风格：模块 `snake_case`，类 `PascalCase`，业务类以 `*Manager` 结尾，日志统一 `logger = logging.getLogger(__name__)`
- 配置与持久化统一走 `SettingsManager`、`config` 中的路径常量，不要新写散落的 JSON 读写
- 外部命令（wine、umu、winetricks、gamescope 等）调用前先检查可用性，失败要记录日志并向上返回明确结果，不得静默吞掉
- 平台能力通过 `platform_profile.Feature` 判断，不要直接写平台分支
- 不引入新的运行时依赖；开发依赖（如 pytest）只放在 `requirements-dev.txt`
- 不再支持 Windows，不要新增任何 Windows 代码路径

## 4. 重构目标架构

```
vnmanager/
├── core/        纯 Python，禁止 import PySide6：模型、存储、业务逻辑、启动器、时长统计的平台适配
├── services/    Qt 边界：QThread / 线程池任务、Signal、下载进度、登录流程
├── viewmodels/  暴露给 QML 的 QObject 与 QAbstractListModel，一页一个
├── qml/
│   ├── theme/       模块 theme：Theme.qml、Motion.qml、SpringValue.qml、fonts/、icons/
│   ├── components/  模块 components：复用组件，统一 L 前缀（LButton、LDrawer…）
│   ├── pages/       各页面
│   └── dialogs/
├── i18n/        翻译文件与 LanguageManager
├── legacy_ui/   由 ui/ 改名而来，未迁移的 Widgets 页面
└── app.py       组装 QApplication + QQmlApplicationEngine，注册 VM 与页面
```

依赖方向只能是 `qml → viewmodels → services → core`，不得反向依赖；`core/` 必须能在没有 Qt 的环境下被 pytest 导入。

### 4.1 新外壳过渡

- 程序一启动就是 QML 主窗口；导航由**页面注册表**生成，每项为 `{id, 标题, 图标, qml 页面 | legacy 工厂, vm 工厂}`
- 尚未迁移的页面标记为 legacy，点击后以旧 Widgets 窗口打开
- 一个页面迁移完成并验收后，立即删除对应的 `legacy_ui/` 文件和注册表中的 legacy 工厂
- 新增功能只能通过注册表和 VM 注入接入，不要修改主窗口代码

### 4.2 QML 约定

- 控件基座为 Qt Quick Controls **Basic** 样式，只覆盖 `background` / `contentItem`，保留自带的焦点、键盘和无障碍行为；不使用 Material 样式，不手写已有 Controls 能提供的控件
- 颜色、圆角、字体、间距一律引用 `Theme` 令牌，组件中禁止出现硬编码色值和尺寸魔数
- 列表数据用 `QAbstractListModel`，不要在 QML 里拼 JS 数组充当模型
- 业务逻辑不得写在 QML 中；QML 只做展示和把用户操作转发给 VM
- 统计图表使用 QtGraphs，不使用 QtCharts
- QML 以文件目录 + `qmldir` 形式加载（引擎 `addImportPath`），不编译 qrc；引擎统一由 `app.py` 的 `create_qml_engine()` 创建
- 图标使用 Lucide 子集（`qml/theme/icons/`），通过 `image://icon/<名称>?color=#RRGGBB` 按色渲染，用 `LIcon` 引用，不要直接加载 SVG 文件
- 离屏截图：`QT_QPA_PLATFORM=offscreen QT_QUICK_BACKEND=rhi QSG_RHI_BACKEND=opengl`，否则会退回软件渲染，特效不生效

## 5. 设计规范（Apple 原生风格）

目标是做得像 macOS 原生应用，参照 macOS 26 Liquid Glass。交互与动效原则以 apple-design skill 为准（https://github.com/emilkowalski/skills/blob/main/skills/apple-design/SKILL.md，本地副本 `docs/apple_design_skill.md`，未纳入版本控制）。不仿制 macOS 窗口装饰（红绿灯按钮、全局菜单栏），窗口装饰交给系统。

### 5.1 颜色

- 主题跟随系统亮 / 暗，设置中可手动覆盖；亮暗切换要淡入过渡，不能瞬间跳变
- 系统强调色 8 种，亮 / 暗两套取值，默认蓝色：

| 名称 | 亮色 | 暗色 |
|---|---|---|
| blue | `#007AFF` | `#0A84FF` |
| purple | `#AF52DE` | `#BF5AF2` |
| pink | `#FF2D55` | `#FF375F` |
| red | `#FF3B30` | `#FF453A` |
| orange | `#FF9500` | `#FF9F0A` |
| yellow | `#FFCC00` | `#FFD60A` |
| green | `#34C759` | `#30D158` |
| graphite | `#8E8E93` | `#98989D` |

- 文字用带透明度的 label 层级：亮色为黑色 85% / 50% / 25% / 10%（label / secondary / tertiary / quaternary），暗色为白色 85% / 55% / 25% / 10%
- 背景：窗口亮 `#ECECEC`、暗 `#1E1E1E`；内容区亮 `#FFFFFF`、暗 `#1E1E1E`；分隔线亮 `rgba(0,0,0,0.1)`、暗 `rgba(255,255,255,0.1)`
- 语义色直接用系统色：成功 green、警告 orange、危险 red
- 强调色用于选中态、焦点环、主操作按钮、开关开启、进度；其余控件用中性填充

### 5.2 材质（Liquid Glass 标准规范）

- **双阶段渲染管线**：所有玻璃层统一通过 `LGlass` 实现，采用 `ShaderEffectSource -> MultiEffect（高斯模糊） -> ShaderEffect（qml/components/shaders/liquid_glass.frag.qsb）` 双阶段管线：像素空间圆角矩形 SDF 定义形状与外法线、边缘平滑折射位移与微弱 RGB 色散、背景提饱和/微提亮、环绕镜面高光（Specular Rim）与细描边，外围用反向遮罩 `MultiEffect` 绘制柔和投影，禁止用无模糊纯色矩形冒充阴影
- **着色器烘焙与 Qt6 预乘色值约束**：修改 `qml/components/shaders/*.frag` 后必须运行 `tools/bake_shaders.sh` 重新烘焙 `.frag.qsb` 并随仓库提交（打包校验需检查 `.frag.qsb` 存在）；Qt6 传入 `ShaderEffect` 的 `color` uniform 与离屏纹理均为 premultiplied alpha，着色器内必须将透明背景区按预乘合成到 `fallbackBgColor`（`Theme.windowBackground`）并对 `tintColor` / `highlightColor` / `borderColor` 做 source-over 合成，禁止直接 `mix(bg, tintColor.rgb, tintColor.a)` 导致亮色模式发灰
- **三档玻璃令牌与空间穿透**：`thick`（侧栏、抽屉、弹窗）、`regular`（工具栏、常规面板）、`thin`（菜单、Tooltip、Toast）的所有模糊、折射宽度/强度、色散、高光与阴影参数一律定义在 `Theme.qml` 中；内容区滚动视图通过 `topContentInset` 从顶部浮动玻璃栏下方滚穿，不要把浅色玻璃叠在另一层浅色玻璃上
- **强制 `sourceItem` 与动态坐标同步**：所有玻璃浮层组件（`LComboBox`、`LAutocompleteField`、`LMenu`、`LToolTip`、`LToast`、`LDrawer`、`LSheet`、`LDialog`、`LPanel`）实例化时必须传入下层 `sourceItem`；宿主若用 `Translate` 等 `transform` 驱动位移动画，必须将驱动值绑定到 `LGlass.captureSyncValue`，确保动画期间截屏区域实时同步
- **动态氛围背景光与实时光学交互（可开关）**：
  - 窗口底层统一放置 `LAmbientBackdrop`（极低分辨率虚化光斑），游戏库页面选中带封面游戏时由 `LibraryViewModel.selectedCoverAccent`（16×16 缩略图取色缓存）驱动氛围色平滑过渡，其余页面回落到 `Theme.accent`
  - 「动态氛围背景光（`ambient_glow`）」与「实时光学交互（`liquid_optics`，含玻璃指针局部镜面高光追踪及 `LSwitch`/`LSegmented`/`LSlider` 的液态弹性反馈）」均通过 `ThemeController` 持久化并在「设置 → 通用 → 外观」暴露开关
- **控件液态视觉基线**：胶囊按钮（`LButton`）、导航选中块（`LNavRail`）、分段滑块（`LSegmented`）、输入框（`LTextField`）与卡片（`LCard`）统一保留顶边微光泽与细描边，所有液态形变必须受 `Theme.liquidOptics` 控制且不破坏 Basic 控件焦点与键盘行为
- **一体化窗口控制与原生拖动**：所有顶层窗口（主窗口、设置、存档管理、日志、CLI 同步）统一在顶部浮动玻璃栏内嵌 `LWindowDragArea`（空白处拖动调用 `Window.startSystemMove()`、双击最大化/还原）与最右侧中性极简 `LWindowControls`（最小化/最大化还原/关闭），适配 Hyprland 等无服务端标题栏的 Wayland 合成器
- **模态与无障碍降级**：模态弹窗（`LDialog` / `LSheet`）使用暗色 `scrim` 遮罩并轻微后推背景（`reduceMotion` 时关闭）；玻璃层出现/消失通过 `materializeSpring` 联动模糊、折射与缩放；「减少透明度」开启时所有 `LGlass` 卸载模糊与着色器降级为实色、`LAmbientBackdrop` 卸载零开销；只模糊窗口内部内容，窗口背后桌面模糊交给合成器

### 5.3 圆角与间距

- 嵌套元素必须同心：内层圆角 = `max(4, 外层圆角 - 内边距)`，统一用 `Theme.inner(outer, padding)`
- 圆角令牌：`window 26`、`sheet 22`、`panel 16`、`card 12`、`control 8`、`small 6`、`capsule`（完全圆角）；按钮、分段控件、搜索框用 capsule
- 浮动侧栏与检查器距窗口边缘 8px，内容区四周留白 20px；间距刻度 4 / 8 / 12 / 16 / 20 / 24 / 32

### 5.4 字体

- 正文与标题用 Inter 可变字体（OFL，`qml/theme/fonts/`），开启光学尺寸轴 `opsz` 随字号自动调整；等宽用 JetBrains Mono；中日文回退 Noto Sans CJK
- 字号层级按 macOS：largeTitle 26、title1 22、title2 17、title3 15、headline 13（semibold）、body 13、callout 12、subheadline 11、footnote 10
- 字距随字号变化，统一由 `Theme.tracking(size)` 计算：`-0.0223 + 0.185 × e^(-0.1745 × size)`（单位 em，Inter 官方动态字距）；禁止全局固定字距
- 行高随字号反向变化：大标题约 1.1，正文约 1.35；层级靠字重 + 字号 + 行高组合表达
- 会变化的数字（时长、计数、计时）开启 `tnum`

### 5.5 动效

- 统一用 `SpringValue`（`FrameAnimation` 驱动，半隐式欧拉积分，子步长 1/120 秒，静止后停止计算），写法为 `SpringValue { id: sx; target: …; preset: Motion.standard }` 再绑定 `x: sx.value`。不用 QML 自带的 `SpringAnimation`，也不用固定时长的缓动
- 预设用 Apple 的「阻尼比 + 响应时间」表示，`SpringValue` 内部换算为刚度和阻尼：`k = (2π / response)²`，`c = 4π × ζ / response`

| 预设 | 阻尼比, 响应（秒） | 用途 |
|---|---|---|
| standard | 1.0, 0.4 | 默认：移动、重新布局、选中指示 |
| quick | 1.0, 0.2 | 悬停、按下、开关等小元素反馈 |
| fade | 1.0, 0.25 | 透明度、模糊、材质出现 |
| sheet | 1.0, 0.35 | 抽屉、检查器、弹窗的展开收起 |
| momentum | 0.8, 0.3 | 只用于拖动或甩动松手之后 |

- 默认不回弹；只有带惯性的手势（拖拽松手、甩动）结束后才用 momentum
- 所有动画可随时打断：从当前值和当前速度继续，禁止等动画结束才响应输入；松手时把手势速度交给弹簧（`SpringValue.velocity`）
- 甩动按速度投影落点再吸附：`current + (v / 1000) × 0.998 / (1 - 0.998)`，由 `Motion.project(v)` 提供
- 拖过边界用橡皮筋阻尼：`Motion.rubberband(overshoot, dimension)`，常数 0.55
- 按下即反馈（scale 0.97），松开才执行；进入和退出走同一路径；弹出层从触发它的控件处展开
- **弹窗对称进出场与 `Popup.exit` 保活铁律**：所有 `Popup` / `Dialog` / `Menu` / `ToolTip` / `Drawer` / `Sheet` / 下拉弹窗（`LDialog`、`LSheet`、`LDrawer`、`LMenu`、`LToolTip`、`LComboBox`、`LAutocompleteField`）必须同时具备进场与对称退场动画：
  - 统一通过内部 `_active` 标志（`onAboutToShow` 置 `true`、`onAboutToHide` 与 `onClosed` 置 `false`）驱动 `SpringValue` 目标值与 `LGlass.active`；
  - 必须配置 `exit: Transition { PauseAnimation { duration: Motion.exitDuration* } }` 为退场弹簧保活，严禁省略 `exit` 导致关闭瞬间硬切消失，也严禁在 `exit` 中使用 `NumberAnimation` 覆盖 `SpringValue` 属性绑定；
  - `onAboutToShow` 仅在 `!visible` 时调用 `jump()` 归零，若退场中途被重新打开则保留当前值与速度反向平滑接管，确保全过程可打断；
  - 弹窗列表内容在退场保活期间应绑定 `visible`（而非 `opened`）避免淡出前内容先清空。
- **交互状态变换平滑过渡**：按钮（`LButton`/`LIconButton`）、输入框（`LTextField`）、开关（`LSwitch`）、复选框（`LCheckBox`）与列表行（`LListRow`）的悬停、按下、聚焦、勾选背景色与边框色必须使用 `Behavior on color { enabled: !Motion.reduceMotion; ColorAnimation { duration: Motion.colorDuration } }` 平滑过渡，勾选图标等离散态变化使用 `SpringValue` 缩放淡入淡出，禁止生硬跳变
- **时长与预设令牌**：所有退场保活与色彩过渡时长统一定义在 `Motion.qml`（`colorDuration`、`fadeDuration`、`exitDurationQuick`、`exitDurationFade`、`exitDurationSheet`），组件内禁止硬编码毫秒魔数
- 状态切换用 `CrossFade` 叠层交叉淡化，禁止硬切
- 只对 `x`、`y`、`scale`、`opacity`、颜色以及材质的模糊/折射参数做动画，不要用动画驱动布局尺寸
- 列表只给可见项挂动画
- 「减少动效」开启时：位移、缩放、弹簧改为短时交叉淡化，去掉所有回弹与色彩缓动，`exitDuration*` 自动回落到 `Motion.fadeDuration`

### 5.6 已定交互

- **整体布局**：左侧浮动玻璃侧栏（资料库分组：全部 / 在玩 / 已完成 / 计划中；管理分组：Prefix、Runner、统计、设置等），顶部工具栏（标题、搜索框、排序、视图切换），内容区为封面网格，右侧浮动玻璃检查器显示选中游戏的详情与「开始游戏」
- **游戏库**：「全部」顶部有一行「继续游玩」横向列表，下方为封面网格；单击选中并打开检查器，双击直接启动
- **开始游戏按钮**：空闲 → 启动中（转圈）→ 运行中 · 计时，各状态交叉淡化
- **总时长**：数字逐位滚动；近 7 天柱状图依次升起（不回弹）
- **删除**：用系统风格的确认对话框，危险按钮为红色；可撤销的操作优先提供撤销而不是确认
- **搜索**：Ctrl+F 聚焦工具栏搜索框

## 6. 国际化

- 支持的语言：English（源语言）和简体中文 `zh_CN`；德语、日语已删除，不要恢复
- Python 侧用 `self.tr()` / `QCoreApplication.translate()`，QML 侧用 `qsTr()`；`config` 中给用户看的文案用 `QT_TRANSLATE_NOOP` 标记
- 语言必须支持运行时切换：通过 `LanguageManager` 替换翻译器后调用 `QQmlEngine.retranslate()`，不能要求重启
- 不要拼接翻译文本，带变量的文案用 `%1` 占位符 + `.arg()`
- 新增或修改文案后，运行 `tools/update_translations.sh` 更新 `.ts` / `.qm` 文件，并补全 `zh_CN` 翻译

## 7. 测试与验收

- 测试框架为 pytest，测试放在仓库根目录的 `tests/` 下，并按模块分目录
- 测试不能读写真实用户数据目录，用 `tmp_path` 或 monkeypatch 把 `config` 里的路径改到临时目录
- 调用外部命令（wine、umu、网络请求）的地方一律 mock，测试中不能真的访问网络
- 改动 `core/` 或 `services/` 时，必须同时补上或更新对应的测试
- 一项改动完成的标准：`pytest` 全部通过，并且实际启动 GUI 走查过受影响的页面

## 8. 重构阶段

| 阶段 | 内容 |
|---|---|
| P0 | 建好 venv；删除 Windows 代码和构建、de / jp 翻译；截图作为回归基准 |
| P1 | 用 pytest 为 game / prefix / runner / savedata / launcher / timetracker 日志补测试 |
| P2 | 拆出 `core/` 和 `services/`，旧 UI 改为调用 services，行为保持不变 |
| P3 | 实现 `Theme.qml`、`Motion.qml` 和基础组件 |
| P4 | 搭建 QML 外壳并迁移页面，顺序：游戏库 + 详情 → Prefix → Runner → 统计 → 设置各子页 → 对话框 |
| P5 | 简中翻译和运行时切换语言 |
| P6 | 打包 QML 资源与字体，删除 `legacy_ui/`，清理 CI |

每次只做当前阶段的事，不要提前做后续阶段的改动。

## 9. 提交

- 直接提交到 `main`，按阶段或模块拆成小提交
- 提交信息写清改了什么、为什么改；详略看改动的风险大小
- 提交前确认没有混入临时文件、调试代码和 `docs/` 下的本地文档
