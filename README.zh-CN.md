<div align="center">

<img src="packaging/icons/128.png" width="112" alt="VN Manager 图标">

# VN Manager

**在 Linux 上，把视觉小说都收进一个地方。**

导入文件夹，自动补全封面和资料，用 Wine 或 Proton 直接开玩。

[![Release](https://img.shields.io/github/v/release/ShuiGongYU/Visual-novel-manager-on-linux?label=release)](https://github.com/ShuiGongYU/Visual-novel-manager-on-linux/releases/latest)

[English](README.md) · 简体中文

**[下载](https://github.com/ShuiGongYU/Visual-novel-manager-on-linux/releases/latest)** · [安装](#安装) · [添加第一个游戏](#添加第一个游戏) · [更新日志](CHANGELOG.md)

<img src=".github/images/library.jpg" alt="游戏库：继续游玩与封面网格">

</div>

## 每个游戏都有自己的主页

<img src=".github/images/game-page.jpg" alt="游戏详情页：横幅、封面与启动按钮">

封面、简介、角色、制作人员、标签和评分来自 **VNDB**、**Bangumi** 和**月幕**。匹配错了可以重新选，自己改过的字段可以锁定，之后更新资料也不会被覆盖。

登录 VNDB 或 Bangumi 后，可以同步游玩状态、评分和短评。

## 收藏夹，按你的方式整理

<img src=".github/images/collections.jpg" alt="收藏夹页面">

给收藏夹设置封面和简介，拖动调整顺序。同一个游戏可以放进多个收藏夹。

## 游玩统计与个人画像

<img src=".github/images/statistics.jpg" alt="统计页：近 7 天游玩柱状图与游戏时长排行">

<img src=".github/images/profile.jpg" alt="画像视图：题材偏好、评分对比、常玩会社与声优">

只统计游戏窗口处于焦点的时间。可以查看各周期时长趋势、单游戏历史记录，以及根据资料库生成的个人画像——涵盖题材偏好（敏感标签默认模糊）、打分习惯、游玩日历与待玩进度，每个条目都能直接点进对应游戏列表。

## 游玩需要的，也都在这里

| | |
| --- | --- |
| **Wine 与 Proton** | 下载运行器，按引擎预设创建容器，安装解码器和字体，管理 DXVK，备份和克隆容器 |
| **游玩时长** | 只统计游戏窗口处于焦点的时间，可查看单个游戏和整体统计 |
| **存档同步** | 自动查找存档目录，通过你自己的 Google Drive 在多台设备间同步 |
| **阅读辅助** | 支持文本提取工具，可截取游戏画面、记录短评 |
| **画面** | Gamescope 与 linux-rt-upscaler |
| **多种启动方式** | Steam 快捷方式、桌面快捷方式或命令行 |
| **模拟器** | PSX、PS2、PS3、PSP、Switch 和 PC-98 游戏也能放进同一个库 |

界面支持简体中文和英文，提供浅色与深色主题。

## 安装

从 [Releases](https://github.com/ShuiGongYU/Visual-novel-manager-on-linux/releases/latest) 下载安装包，然后：

**AppImage**，适合大多数桌面系统

```bash
chmod +x VN-Manager-x86_64.AppImage
./VN-Manager-x86_64.AppImage
```

**Flatpak**，适合 Steam Deck 等只读系统

```bash
flatpak install --user VN-Manager-x86_64.flatpak
```

**Arch Linux**，需先在 `/etc/pacman.conf` 中启用 `[multilib]`

```bash
sudo pacman -U vn-manager-git-*.pkg.tar.zst
```

AppImage 使用系统自带的库，Flatpak 自带全部依赖。无论用哪种，游戏库数据都保存在 `~/.local/share/vn-manager`。

## 添加第一个游戏

1. **下载运行器**：在**运行环境 → 运行器**中下载 Proton 或 Wine。
2. **创建容器**：在**运行环境 → 容器**中创建，常见引擎有现成预设。
3. **添加游戏**：选择**添加游戏 → 添加游戏库…** 扫描整个文件夹，也可以把游戏直接拖进窗口。
4. **开始游玩**：为游戏选好容器，然后启动。

## 常见问题

<details>
<summary><b>哪些桌面环境支持时长统计？</b></summary>
<br>

在**设置 → 时长统计**中开启。

| 桌面环境 | 支持情况 |
| --- | --- |
| KDE Plasma 6 | X11 和 Wayland |
| GNOME 45+ | X11 和 Wayland，需在同一设置页安装扩展 |
| Hyprland | Wayland 和 XWayland |
| 其他桌面 | 通过 X11 或 XWayland 运行的游戏 |
| Gamescope 会话 | 统计游戏打开的全部时间，不区分焦点 |

离开检测需要 [swayidle](https://github.com/swaywm/swayidle)，在 Steam Deck 的游戏模式下不可用。

</details>

<details>
<summary><b>怎样安全地同步存档？</b></summary>
<br>

按照[配置指南](https://github.com/uunniiblog/linux-vn-manager-lvnm/wiki/Google-Drive-Cloud-Project-Setup)（英文）创建 Google Cloud 客户端，填入**设置 → 存档**并登录，再为每个游戏启用 Google Drive。游戏启动前和退出后会自动同步。

- 每台设备上的游戏名要一致，Drive 目录由名称决定。
- 在第二台设备上，先启用同步再首次启动，避免新生成的空存档与云端冲突。
- 在 Steam Deck 上，请从游戏自己的菜单退出。从 Steam 关闭可能会让程序来不及同步。
- 不要手动往 Drive 上传存档，程序只能看到自己上传的文件。

</details>

<details>
<summary><b>能从命令行或 Steam 启动游戏吗？</b></summary>
<br>

```bash
# 不打开主窗口，直接运行库中的游戏
./VN-Manager-x86_64.AppImage -r "游戏名"

# 在指定容器中运行任意程序
./VN-Manager-x86_64.AppImage -p 容器名 -r "/path/to/game.exe"
```

要统计由 Steam 启动的游戏，先把它添加到 VN Manager，再将下面这行设为 Steam 启动选项：

```bash
/path/to/VN-Manager-x86_64.AppImage -t "游戏名" & %command%
```

使用 `-h` 查看全部选项。

</details>

<details>
<summary><b>游戏打不开或闪退，该提供什么？</b></summary>
<br>

右键游戏打开日志。这里保留最近 5 次运行的记录和退出码，可以只看警告和错误，也可以搜索内容。

反馈问题时，在日志页的**更多**菜单中选择**导出诊断包**，把生成的 zip 附到 [Issue](https://github.com/ShuiGongYU/Visual-novel-manager-on-linux/issues) 里。其中有系统信息、最近的应用日志，以及这个游戏的日志和配置。与具体游戏无关的问题，从**设置 → 通用**导出即可。

令牌、密码、主目录和用户名会自动隐藏，但仍可能出现游戏名，发送前请先自行检查。

</details>

<details>
<summary><b>怎样添加模拟器游戏？</b></summary>
<br>

在**设置 → 模拟器**中配置模拟器，然后在游戏的容器选项中选择对应平台。详见[上游 Wiki](https://github.com/uunniiblog/linux-vn-manager-lvnm/wiki/Emulation)（英文）。

</details>

<details>
<summary><b>怎样从源码运行？</b></summary>
<br>

```bash
python -m venv venv
source venv/bin/activate
pip install -r requirements-dev.txt
python vnmanager/launcher.py
```

用 `python -m pytest` 运行测试。打包方式见 [packaging/arch](packaging/arch) 和 [flatpak](flatpak)。

</details>

## 致谢

VN Manager 是 uunniiblog 的 [linux-vn-manager-lvnm](https://github.com/uunniiblog/linux-vn-manager-lvnm) 的分支项目。

项目基于 [umu-launcher](https://github.com/Open-Wine-Components/umu-launcher)、[Proton-GE](https://github.com/GloriousEggroll/proton-ge-custom)、[Wine](https://www.winehq.org/)、[Kron4ek 的 Wine 构建](https://github.com/Kron4ek/Wine-Builds)、[Winetricks](https://github.com/Winetricks/winetricks)、[vn_winestuff](https://github.com/b-fission/vn_winestuff)、[Gamescope](https://github.com/ValveSoftware/gamescope)、[linux-rt-upscaler](https://github.com/baronsmv/linux-rt-upscaler)、[swayidle](https://github.com/swaywm/swayidle)、[python-xlib](https://github.com/python-xlib/python-xlib) 和 [Google API 客户端](https://github.com/googleapis/google-api-python-client)，并受到 [kdotool](https://github.com/jinliu/kdotool) 与 [Lutris](https://github.com/lutris/lutris) 的启发。
