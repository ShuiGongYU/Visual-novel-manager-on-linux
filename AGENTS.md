# AGENTS.md

LVNM（linux-vn-manager）是面向 Linux 的视觉小说启动器，封装 Wine / Proton，提供 prefix 与 runner 管理、游玩时长统计、VNDB / SteamGridDB 元数据、Google Drive 存档同步等功能。

本仓库是长期独立维护的 fork，不再同步上游。当前正在把 Qt Widgets 界面整体重构为 Qt Quick / QML，本文件同时约束现状代码和重构工作。

## 1. 运行与环境

- Python 3.13，依赖见 `requirements.txt`（PySide6 6.11）
- 源码以 `lvnm/` 为根，模块之间按包导入（`from core import config`、`from core.game_manager import GameManager`、`from services.desktop_service import DesktopService`），必须在 `lvnm/` 目录内或把它加入 `sys.path` 后运行

```bash
python -m venv venv && venv/bin/pip install -r requirements.txt
cd lvnm && ../venv/bin/python launcher.py        # GUI
cd lvnm && ../venv/bin/python launcher.py -h     # CLI 选项
```

- 用户数据在 `~/.local/share/lvnm/`（`.games.json`、`.prefixes.json`、`.userconf.json`、`tracking/` 等），调试时不要改动真实数据，必要时先备份或另设 `HOME`
- 打包：AppImage 与 Flatpak 由 `.github/workflows/` 构建，本地 Flatpak 见 `flatpak/build-local.sh`

## 2. 目录结构（现状）

| 路径 | 内容 |
|---|---|
| `lvnm/launcher.py` | 入口：日志、翻译、GUI / CLI 分流，启动时向 core 注入 Qt 探测 |
| `lvnm/core/` | 纯 Python：`config`、各 `*_manager`、`model/`、`launchers/`、`timetracker/` 的平台适配、`events.Event` |
| `lvnm/services/` | Qt 边界：`workers/`、`ManagedThread`、同步服务、`DesktopService`、`timetracker/` 的 Qt / DBus 部分、启动前同步管线 |
| `lvnm/ui/` | 旧 Qt Widgets 界面，迁移期间逐页删除 |
| `lvnm/locale/` | Qt 翻译文件 `.ts` / `.qm` |
| `lvnm/vn_winestuff/` | 解码器安装脚本等 Wine 辅助资源 |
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
lvnm/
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

## 5. 设计规范（d3motion-pro）

视觉基准是 d3motion-pro 设计系统。本地原型 `design_demo/lvnm_demo.html`（未纳入版本控制，可能不存在）只作为参考；正式实现要在这个基础上做得更精细。

### 5.1 颜色

- 主题跟随系统亮 / 暗，设置中可手动覆盖
- 表面色为中性色，不带蓝调：
  - 暗色：`bgApp #09090B`、`bgWindow #0F0F12`、`bgCard #141417`、`bgElevated #1C1C20`、`bgInput #101014`
  - 亮色：`bgApp #F7F7F5`、`bgTray #EEEEEA`、`bgCard #FFFFFF`
- 文字色：
  - 暗色：`#F4F4F5` / `#9095A2` / `#5A6070`
  - 亮色：`#141416` / `#5C5C58` / `#8B8B87`
- 强调色只有一个，默认 Royal Signal Blue `#2563EB`（亮态 `#3B82F6`）。设置中可选 blue / indigo `#4F46E5` / teal `#0D9488` / emerald `#059669` / rose `#E11D48`
- 强调色只用在主操作（如「开始游戏」）、选中态和进度上。其余主要控件用 Ink 色（暗色 `#F4F4F5`，亮色 `#141416`）或中性填充

### 5.2 圆角

- 圆角令牌：`window 28`、`sheet 24`、`panel 18`、`tile 14`、`row 12`、`sm 8`、`xs 6`、`pill`
- 嵌套元素遵守同心圆角：内层圆角 = `max(4, 外层圆角 - 内边距)`，统一用 `Theme.inner(outer, padding)` 计算

### 5.3 字体

- 打包 Plus Jakarta Sans 和 JetBrains Mono 的可变字体（`qml/theme/fonts/`，附 OFL 许可证），用 `FontLoader` 加载；中日文回退到系统的 Noto Sans CJK
- 标题字重 700–800，字距 -0.025em 到 -0.035em
- 分组标签：10px、大写、字距 0.08em
- 所有会变化的数字（时长、计数、计时）必须开启 `tnum`，避免数字变化时宽度跳动

### 5.4 动效

- 参数放在 `Motion.qml` 单例，统一用自定义的 `SpringValue` 数值对象（`FrameAnimation` 驱动，半隐式欧拉积分，子步长 1/120 秒，静止后停止计算），写法为 `SpringValue { id: sx; target: …; preset: Motion.soft }` 再绑定 `x: sx.value`。不用 QML 自带的 `SpringAnimation`，也不用线性或通用缓动

| 预设 | 刚度, 阻尼 | 用途 |
|---|---|---|
| follow | 900, 50 | 跟随指针 |
| settle | 280, 22 | 落位，轻微回弹一次 |
| soft | 260, 24 | 面板、抽屉、布局变化 |
| lead / trail | 620, 36 / 190, 19 | 导航高亮胶囊的前沿 / 后沿 |
| pop | 520, 16 | 图标、徽标、开关 |
| fade | 420, 32 | 透明度与小位移 |

- 状态切换用 `CrossFade` 叠层交叉淡化，禁止硬切
- 只对 `x`、`y`、`scale`、`opacity` 做动画，不要用动画驱动布局尺寸；按钮形变这类小元素例外
- 列表只给可见项挂动画
- 必须支持设置里的「减少动效」：开启后弹簧动画退化为短淡入淡出

### 5.5 已定交互

- **游戏库**：顶部焦点横幅显示「继续游玩」，下方按 在玩 / 已完成 / 计划中 分组显示海报网格；点击封面，右侧滑出详情抽屉
- **侧栏**：高亮胶囊用前后两段弹簧（lead / trail），切换时有拉伸效果
- **开始游戏按钮**：空闲 → 收缩为转圈（启动中）→ 展开为「运行中 · 计时」，各状态之间交叉淡化
- **总时长**：数字逐位滚动显示；近 7 天柱状图依次弹起
- **删除**：按住 1 秒才执行；Ctrl+K 打开命令面板搜索游戏

## 6. 国际化

- 支持的语言：English（源语言）和简体中文 `zh_CN`；德语、日语已删除，不要恢复
- Python 侧用 `self.tr()` / `QCoreApplication.translate()`，QML 侧用 `qsTr()`；`config` 中给用户看的文案用 `QT_TRANSLATE_NOOP` 标记
- 语言必须支持运行时切换：通过 `LanguageManager` 替换翻译器后调用 `QQmlEngine.retranslate()`，不能要求重启
- 不要拼接翻译文本，带变量的文案用 `%1` 占位符 + `.arg()`
- 新增或修改文案后，用 `pyside6-lupdate` 更新 `.ts` 文件，并补全 `zh_CN` 翻译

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
