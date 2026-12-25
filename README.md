<div align="center">

<img src="packaging/icons/128.png" width="112" alt="VN Manager icon">

# VN Manager

**Your visual novels, on Linux, in one place.**

Import a folder, get covers and details automatically, and play through Wine or Proton.

[![Release](https://img.shields.io/github/v/release/ShuiGongYU/Visual-novel-manager-on-linux?label=release)](https://github.com/ShuiGongYU/Visual-novel-manager-on-linux/releases/latest)

English · [简体中文](README.zh-CN.md)

**[Download](https://github.com/ShuiGongYU/Visual-novel-manager-on-linux/releases/latest)** · [Install](#install) · [First game](#first-game) · [Changelog](CHANGELOG.md)

<img src=".github/images/library.jpg" alt="Game library with a Continue Playing row and a cover grid">

</div>

## A page for every game

<img src=".github/images/game-page.jpg" alt="Game page with banner, cover and start button">

Covers, descriptions, characters, staff, tags and ratings come from **VNDB**, **Bangumi** and **Ymgal**. If a match is wrong, pick another one. If you edit a field yourself, lock it and later updates leave it alone.

Sign in to VNDB or Bangumi to sync your status, ratings and short comments.

## Collections, arranged your way

<img src=".github/images/collections.jpg" alt="Collections page">

Group games into collections with their own cover and description, and drag them into order. A game can be in more than one.

## Playtime and your profile

<img src=".github/images/statistics.jpg" alt="Statistics page showing 7-day playtime chart and ranked games">

<img src=".github/images/profile.jpg" alt="Profile view with theme preferences, ratings comparison, top developers and voice actors">

Only focused game time is counted. Switch between playtime charts, per-game history, and a profile built from your library—covering themes (with sensitive tags blurred by default), rating habits, play calendar, and backlog estimates. Every entry opens the matching games.

## And everything around playing

| | |
| --- | --- |
| **Wine and Proton** | Download runners, create prefixes from engine presets, install codecs and fonts, manage DXVK, back up and clone prefixes |
| **Playtime** | Counts only the time the game window is focused, with statistics per game and overall |
| **Save sync** | Finds save folders and keeps them in sync between devices through your own Google Drive |
| **Reading tools** | Texthooker support, in-game screenshots and short comments |
| **Display** | Gamescope and linux-rt-upscaler |
| **Launch anywhere** | Steam and desktop shortcuts, or the command line |
| **Emulators** | PSX, PS2, PS3, PSP, Switch and PC-98 games in the same library |

The interface comes in English and Simplified Chinese, with light and dark themes.

## Install

Download a package from [Releases](https://github.com/ShuiGongYU/Visual-novel-manager-on-linux/releases/latest), then:

**AppImage**, for most desktops

```bash
chmod +x VN-Manager-x86_64.AppImage
./VN-Manager-x86_64.AppImage
```

**Flatpak**, for Steam Deck and other read-only systems

```bash
flatpak install --user VN-Manager-x86_64.flatpak
```

**Arch Linux**, with `[multilib]` enabled in `/etc/pacman.conf`

```bash
sudo pacman -U vn-manager-git-*.pkg.tar.zst
```

The AppImage uses your system's libraries, while the Flatpak bundles its own. Your library is stored in `~/.local/share/vn-manager` whichever one you use.

## First game

1. **Get a runner.** Download Proton or Wine in **Environment → Runners**.
2. **Create a prefix.** Do it in **Environment → Prefixes**. Presets cover common engines.
3. **Add your games.** Choose **Add Game → Add Game Library…** to scan a whole folder, or drag a game onto the window.
4. **Play.** Pick the prefix for the game and press **Start Game**.

## Good to know

<details>
<summary><b>Which desktops support playtime tracking?</b></summary>
<br>

Turn it on in **Settings → Timetracker**.

| Desktop | Support |
| --- | --- |
| KDE Plasma 6 | X11 and Wayland |
| GNOME 45+ | X11 and Wayland, after installing the extension from the same settings page |
| Hyprland | Wayland and XWayland |
| Other desktops | Games running through X11 or XWayland |
| Gamescope session | Counts all the time the game is open, focused or not |

AFK detection needs [swayidle](https://github.com/swaywm/swayidle) and does not work in the Steam Deck's Gaming Mode.

</details>

<details>
<summary><b>How do I sync saves safely?</b></summary>
<br>

Create a Google Cloud client with the [setup guide](https://github.com/uunniiblog/linux-vn-manager-lvnm/wiki/Google-Drive-Cloud-Project-Setup), enter it in **Settings → Savedata**, sign in, then enable Google Drive for each game. Saves sync before the game starts and after it closes.

- Use the same game name on every device. The name decides the Drive folder.
- On a second device, enable sync before the first launch, so new empty saves do not conflict with the cloud.
- On Steam Deck, quit from the game's own menu. Closing it from Steam can stop the app before it syncs.
- Do not upload saves to Drive by hand. The app only sees files it uploaded itself.

</details>

<details>
<summary><b>Can I launch games from the command line or Steam?</b></summary>
<br>

```bash
# Run a game from the library without opening the window
./VN-Manager-x86_64.AppImage -r "Game name"

# Run any executable in a prefix
./VN-Manager-x86_64.AppImage -p prefix_name -r "/path/to/game.exe"
```

To track a game that Steam starts, add it to VN Manager first, then set this as its Steam launch option:

```bash
/path/to/VN-Manager-x86_64.AppImage -t "Game name" & %command%
```

Use `-h` to see every option.

</details>

<details>
<summary><b>A game won't start or crashes. What should I send?</b></summary>
<br>

Right-click the game and open its log. The last 5 runs are kept with their exit codes, and you can filter by warnings and errors or search the text.

To report the problem, choose **Export Diagnostics Package** from the log page's **More** menu and attach the zip to your [issue](https://github.com/ShuiGongYU/Visual-novel-manager-on-linux/issues). It holds system information, recent app logs, and this game's logs and settings. For problems not tied to a game, export it from **Settings → General** instead.

Tokens, passwords, your home folder and user name are removed automatically, but game names can still appear. Look through the files before you share them.

</details>

<details>
<summary><b>How do I set up emulated games?</b></summary>
<br>

Set the emulator in **Settings → Emulation**, then choose the platform in the game's prefix field. The upstream wiki has [more details](https://github.com/uunniiblog/linux-vn-manager-lvnm/wiki/Emulation).

</details>

<details>
<summary><b>How do I run it from source?</b></summary>
<br>

```bash
python -m venv venv
source venv/bin/activate
pip install -r requirements-dev.txt
python vnmanager/launcher.py
```

Run the tests with `python -m pytest`. To build packages, see [packaging/arch](packaging/arch) and [flatpak](flatpak).

</details>

## Credits

VN Manager is a fork of [linux-vn-manager-lvnm](https://github.com/uunniiblog/linux-vn-manager-lvnm) by uunniiblog.

It is built on [umu-launcher](https://github.com/Open-Wine-Components/umu-launcher), [Proton-GE](https://github.com/GloriousEggroll/proton-ge-custom), [Wine](https://www.winehq.org/), [Kron4ek's Wine builds](https://github.com/Kron4ek/Wine-Builds), [Winetricks](https://github.com/Winetricks/winetricks), [vn_winestuff](https://github.com/b-fission/vn_winestuff), [Gamescope](https://github.com/ValveSoftware/gamescope), [linux-rt-upscaler](https://github.com/baronsmv/linux-rt-upscaler), [swayidle](https://github.com/swaywm/swayidle), [python-xlib](https://github.com/python-xlib/python-xlib) and the [Google API client](https://github.com/googleapis/google-api-python-client), and inspired by [kdotool](https://github.com/jinliu/kdotool) and [Lutris](https://github.com/lutris/lutris).
