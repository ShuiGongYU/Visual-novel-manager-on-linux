# Arch Linux Packaging (`vn-manager-git`)

## Prerequisites

Enable the `[multilib]` repository in `/etc/pacman.conf` so `umu-launcher` and 32-bit Wine dependencies can be resolved, then install `base-devel` and `git`:

```bash
sudo pacman -S --needed base-devel git
```

## Build and Install Locally

From this directory (`packaging/arch`):

```bash
makepkg -si
```

To build directly from a local repository checkout instead of cloning from GitHub:

```bash
VN_MANAGER_SOURCE="git+file:///path/to/Visual-novel-manager-on-linux" makepkg -f
```

To install a built `.pkg.tar.zst` package from GitHub Releases:

```bash
sudo pacman -U vn-manager-git-*.pkg.tar.zst
```

## Dependencies

- **Required (`core` / `extra` / `multilib`)**: `python`, `pyside6`, `qt6-declarative`, `qt6-graphs`, `qt6-svg`, `python-requests`, `python-setproctitle`, `python-xlib`, `python-google-api-python-client`, `python-google-auth`, `python-certifi`, `umu-launcher`, `winetricks`, `cabextract`
- **Build & Check**: `git`, `qt6-tools` (`lrelease6`), `python-pytest`
- **Optional**: `gamescope`, `mangohud`, `linux-rt-upscaler` (AUR), `xdg-desktop-portal`
