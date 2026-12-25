from pathlib import Path
import tempfile
from core.platform_profile import get_data_dir

def QT_TRANSLATE_NOOP(_context: str, text: str) -> str:
    """保持 core 纯 Python 的静态翻译标记。"""
    return text


VERSION = 'v0.6.2'

# Paths
BASE_DIR = Path(__file__).resolve().parent.parent
LOCALE_DIR = BASE_DIR / "locale"
DATA_DIR = get_data_dir()
WINE_RUNNERS_DIR = DATA_DIR / "runners" / "wine"
# PROTON_RUNNERS_DIR = DATA_DIR / "runners" / "proton"
PROTON_RUNNERS_DIR =  Path.home() / ".local" / "share" / "Steam" / "compatibilitytools.d"
DXVK_DIR = DATA_DIR / "runners" / "dxvk"
PREFIXES_DIR = DATA_DIR / "prefixes"
COVERS_DIR = DATA_DIR / "covers"
SCREENSHOTS_DIR = DATA_DIR / "screenshots"
DETAILS_DIR = DATA_DIR / "details"
DETAIL_ASSETS_DIR = DATA_DIR / "detail_cache"
REVIEWS_CACHE_DIR = DATA_DIR / "reviews_cache"
COLLECTION_COVERS_DIR = DATA_DIR / "collection_covers"
ACCOUNTS_AVATAR_DIR = DATA_DIR / "accounts" / "avatars"
LOG_DIR = DATA_DIR / "tracking"
APP_LOGS_DIR = DATA_DIR / "logs" / "app"
GAME_LOGS_DIR = DATA_DIR / "logs" / "games"
PC98_DIR = DATA_DIR / "emulation" / "pc98"
PC98_SYSTEM_DIR = PC98_DIR / "system"
APP_ID = "io.github.shuigongyu.vnmanager"
PC98_BUNDLED_RETROARCH = Path("/app/libexec/vnmanager-pc98/retroarch")
PC98_BUNDLED_CORE = Path("/app/lib/vnmanager/libretro/np2kai_libretro.so")
PC98_BUNDLED_FONT = Path("/app/share/vnmanager/pc98/font.bmp")

# Files
CODEC_SCRIPT = BASE_DIR / "vn_winestuff" / "codec.sh"
PREFIXES_DATA = DATA_DIR / ".prefixes.json"
GAMES_DATA = DATA_DIR / ".games.json"
UI_SETTINGS = DATA_DIR / ".ui.config"
USER_SETTINGS = DATA_DIR / ".userconf.json"
LAST_PLAYED_METADATA = LOG_DIR / ".last_played.json"
AFK_FILE = Path(tempfile.gettempdir()) / "vn-manager" / "afk_detection_file"
TEMP_COVERS = Path(tempfile.gettempdir()) / "vn-manager" / "search"
GSYNC_METADATA = DATA_DIR / ".gsync_metadata.json"
SOURCES_DATA = DATA_DIR / ".sources.json"
SCAN_RESULTS_DATA = DATA_DIR / ".scan_results.json"
IMPORT_TEMPLATES_DIR = BASE_DIR / "assets" / "game_import_jsons"

# Desktop scripts
GNOME_EXTENSION_UUID = "vnmanager-window-tracker@vnmanager"
LEGACY_GNOME_EXTENSION_UUID = "lvnm-window-tracker@linux-vn-manager-lvnm"
KWIN_SCRIPT_NAME = "timetracker-live-notifier"

# URLS
GIT_URL = 'https://github.com/ShuiGongYU/Visual-novel-manager-on-linux'
GIT_WIKI_URL = 'https://github.com/ShuiGongYU/Visual-novel-manager-on-linux/wiki'
APP_API_URL = "https://api.github.com/repos/ShuiGongYU/Visual-novel-manager-on-linux/releases"
KRON4EK_API_URL = "https://api.github.com/repos/Kron4ek/Wine-Builds/releases"
PROTONGE_API_URL = "https://api.github.com/repos/GloriousEggroll/proton-ge-custom/releases"
DXVK_API_URL = "https://api.github.com/repos/doitsujin/dxvk/releases/latest"
VNDB_API_URL = "https://api.vndb.org/kana"
VNDB_TOKENS_URL = "https://vndb.org/u/tokens"
BANGUMI_API_URL = "https://api.bgm.tv"
BANGUMI_NEXT_API_URL = "https://next.bgm.tv/p1"
BANGUMI_OAUTH_AUTHORIZE_URL = "https://bgm.tv/oauth/authorize"
BANGUMI_OAUTH_TOKEN_URL = "https://bgm.tv/oauth/access_token"
BANGUMI_OAUTH_CALLBACK_HOST = "127.0.0.1"
BANGUMI_OAUTH_CALLBACK_PORT = 18456
BANGUMI_OAUTH_CALLBACK_PATH = "/callback"
BANGUMI_OAUTH_REDIRECT_URI = (
    f"http://{BANGUMI_OAUTH_CALLBACK_HOST}:{BANGUMI_OAUTH_CALLBACK_PORT}{BANGUMI_OAUTH_CALLBACK_PATH}"
)
BANGUMI_USER_AGENT = "linux-vn-manager/1.0 (https://github.com/ShuiGongYU/Visual-novel-manager-on-linux)"
SGDB_API_URL = "https://www.steamgriddb.com/api/v2"
STEAM_STORE_API_URL = "https://store.steampowered.com/api/storesearch/"
STEAM_CDN = "https://cdn.akamai.steamstatic.com/steam/apps"
VNDB_SITE_URL = "https://vndb.org/{vndbid}"
SGDB_SITE_URL = "https://www.steamgriddb.com/game/{sgdbid}"
EGS_SITE_URL = "https://erogamescape.dyndns.org/~ap2/ero/toukei_kaiseki/kensaku.php?category=game&word_category=name&word={jpname}"
EGS_V2_SITE_URL = "https://erogamescape.tailb5951c.ts.net/v2/kensaku.php?category=game&q={jpname}"
GAMESCOPE_DOWNLOAD_URL = "https://github.com/ValveSoftware/gamescope#status-of-gamescope-packages"
RT_UPSCALER_DOWNLOAD_URL = "https://baronsmv.github.io/linux-rt-upscaler/user/installation/"
WINEPREFIX_URL = "https://www.vnwiki.xyz/linux/wineprefixes.html"
GDRIVE_DEVICE_CODE_URL = "https://oauth2.googleapis.com/device/code"
GDRIVE_TOKEN_URL = "https://oauth2.googleapis.com/token"
GDRIVE_REVOKE_URL = "https://oauth2.googleapis.com/revoke"
GDRIVE_SCOPES = "https://www.googleapis.com/auth/drive.file"
GDRIVE_SETUP_GUIDE = "https://github.com/ShuiGongYU/Visual-novel-manager-on-linux/wiki/Google-Drive-Cloud-Project-Setup"

# Codec List
CODEC_LIST = [
    {"id": "wmp11", "name": ""},
    {"id": "quartz2", "name": ""},
    {"id": "mf", "name": ""},
    {"id": "lavfilters", "name": ""},
    {"id": "quartz_dx", "name": ""},
    {"id": "mciqtz32", "name": ""},
    {"id": "xaudio29", "name": ""}
]

# Env Variable list
ENV_VARIABLES = [
    {
        "id": "jp_locale",
        "name": QT_TRANSLATE_NOOP("Config", "Japanese Locale"),
        "key": "LANG",
        "value": "ja_JP.UTF-8"
    },
    {
        "id": "jp_timezone",
        "name": QT_TRANSLATE_NOOP("Config", "Tokyo Timezone"),
        "key": "TZ",
        "value": "Asia/Tokyo"
    },
    {
        "id": "Enable DXVK",
        "key": "WINEDLLOVERRIDES",
        "value": "d3d11,d3d10,d3d9,dxgi=n,b",
        "req": "wine"
    },
    {
        "id": "proton_use_wined3d",
        "name": QT_TRANSLATE_NOOP("Config", "Proton Use WineD3D (Disable DXVK)"),
        "key": "PROTON_USE_WINED3D",
        "value": "1",
        "req": "proton"
    },
    {
        "id": "enable_proton_gst",
        "name": QT_TRANSLATE_NOOP("Config", "Old proton-ge Gstreamer implementation"),
        "key": "PROTON_MEDIA_USE_GST",
        "value": "1",
        "req": "proton"
    },
    {
        "id": "winepulse_fast_polling",
        "name": QT_TRANSLATE_NOOP("Config", "Winepulse Fast Polling (Reduce Crackling). Req proton-ge 10.30+"),
        "key": "WINEPULSE_FAST_POLLING",
        "value": "1",
        "req": "proton"
    },
    {
        "id": "pulse_latency_msec",
        "name": QT_TRANSLATE_NOOP("Config", "Winepulse Latency (Reduce Crackling)"),
        "key": "PULSE_LATENCY_MSEC",
        "value": "120"
    },
    {
        "id": "disable_umu_update",
        "name": QT_TRANSLATE_NOOP("Config", "Disable UMU runtime update"),
        "key": "UMU_RUNTIME_UPDATE",
        "value": "0",
        "req": "proton"
    },
    {
        "id": "enable_wayland",
        "name": QT_TRANSLATE_NOOP("Config", "Enables the Wayland driver"),
        "key": "PROTON_ENABLE_WAYLAND",
        "value": "1",
        "req": "proton"
    },
    {
        "id": "winedebug_level",
        "name": QT_TRANSLATE_NOOP("Config", "Winedebug Log level"),
        "key": "WINEDEBUG",
        "value": "-all,err+all,fixme+all",
    },
    {
        "id": "run_in_prefix",
        "name": QT_TRANSLATE_NOOP("Config", "Proton Verb Run in prefix (Two games same prefix)"),
        "key": "PROTON_VERB",
        "value": "runinprefix",
        "req": "proton"
    },
    {
        "id": "mangohud",
        "name": "Mangohud",
        "key": "MANGOHUD",
        "value": "1",
    },
    {
        "id": "dxvk_hud",
        "name": "DXVK HUD",
        "key": "DXVK_HUD",
        "value": "full",
    },
    {
        "id": "proton_log",
        "name": QT_TRANSLATE_NOOP("Config", "Proton Log"),
        "key": "PROTON_LOG",
        "value": "1",
        "req": "proton"
    },
    {
        "id": "sdl_video_x11",
        "name": "SDL_VIDEODRIVER X11",
        "key": "SDL_VIDEODRIVER",
        "value": "x11",
    },

]

# Winetricks
WINETRICKS_LIST = [
    {"id": "vcrun2012", "name": "Visual C++ 2012"},
    {"id": "vcrun2022", "name": "Visual C++ 2015-2022"},
    {"id": "cjkfonts", "name": "bunch of fonts"},
    {"id": "amstream", "name": "amstream"},
    {"id": "devenum", "name": "devenum"},
    {"id": "quartz", "name": "quartz"},
    {"id": "xact", "name": "xact"},
    {"id": "d3dx9", "name": "DirectX 9"},
    {"id": "wsh57", "name": "Windows scripting host (SRPG Studio)"},
]

# User config variable names
USER_CONF_ENV_VARIABLE_LIST = "env_variables_list"
USER_CONF_GLOBAL_VARIABLES = "global_env_var"
USER_CONF_FONT_FOLDER = "font_folder"
USER_CONF_GAMESCOPE_ENABLED = "gamescope_enabled"
USER_CONF_GAMESCOPE_PARAMS = "gamescope_params"
USER_CONF_AUTO_DPI_UTILITIES = "auto_dpi_utilities"
USER_CONF_RT_UPSCALER_ENABLED = "rt_upscaler_enabled"
USER_CONF_RT_UPSCALER_PARAMS = "rt_upscaler_params"
USER_CONF_SAVE_DATA_FOLDER = "save_folder"
USER_CONF_ONE_GAME_PREFIX = "one_game_one_prefix"
USER_CONF_LOG_LEVEL = "log_level"
USER_CONF_UI_ZOOM = "ui_zoom"
USER_CONF_SIDEBAR_AUTOSAVE = "sidebar_autosave"
USER_CONF_TIMETRACKER = "timetracker"
USER_CONF_SAVEDATA = "savedata_management"
USER_CONF_TEXTHOOKER = "texthooker"
USER_CONF_SORT_BY_LIST = "list_sort_by"
USER_CONF_TIMETRACKER_PERIODIC_SAVE = "log_periodic_save"
USER_CONF_TIMETRACKER_AFK_TIMER = "afk_timer"
USER_CONF_TIMETRACKER_AUTOSTART = "autostart"
USER_CONF_TIMETRACKER_GDRIVE_SYNC = "sync_tracking"
USER_CONF_SAVED_LABELS = "saved_labels"
USER_CONF_GAME_FOLDERS = "game_folders"
USER_CONF_COVERS_PATH = "covers_dir"
USER_CONF_SCREENSHOT_LOCATION = "screenshot_location"
USER_CONF_WINE_RUNNERS_PATH = "wine_runners_dir"
USER_CONF_PROTON_RUNNERS_PATH = "proton_runners_dir"
USER_CONF_PREFIXES_PATH = "prefixes_dir"
USER_CONF_LOGS_PATH = "logs_dir"
USER_CONF_SGDB_API_KEY = "sgdb_api_key"
USER_CONF_NAME_AUTOCOMPLETE = "name_autocomplete"
USER_CONF_METADATA = "metadata"
USER_CONF_METADATA_VNDB_ENABLED = "vndb_enabled"
USER_CONF_METADATA_BANGUMI_ENABLED = "bangumi_enabled"
USER_CONF_METADATA_YMGAL_ENABLED = "ymgal_enabled"
USER_CONF_METADATA_TIMEOUT = "timeout_seconds"
USER_CONF_METADATA_BANGUMI_TOKEN = "bangumi_token"
USER_CONF_METADATA_BANGUMI_AUTO_SYNC_STATE = "bangumi_auto_sync_state"
USER_CONF_METADATA_BLUR_SENSITIVE = "blur_sensitive_images"
USER_CONF_METADATA_TITLE_LANGUAGE = "title_language"
TITLE_LANGUAGES = ("follow_app", "zh", "ja", "en")
DEFAULT_TITLE_LANGUAGE = "follow_app"
USER_CONF_METADATA_MATCH_PRECISION = "match_precision"
DEFAULT_MATCH_PRECISION = 85
MIN_MATCH_PRECISION = 70
MAX_MATCH_PRECISION = 100
USER_CONF_ACCOUNTS = "accounts"
USER_CONF_ACCOUNTS_VNDB_TOKEN = "vndb_token"
USER_CONF_ACCOUNTS_VNDB_USER_ID = "vndb_user_id"
USER_CONF_ACCOUNTS_VNDB_USERNAME = "vndb_username"
USER_CONF_ACCOUNTS_VNDB_AVATAR_PATH = "vndb_avatar_path"
USER_CONF_ACCOUNTS_BANGUMI_ACCESS_TOKEN = "bangumi_access_token"
USER_CONF_ACCOUNTS_BANGUMI_REFRESH_TOKEN = "bangumi_refresh_token"
USER_CONF_ACCOUNTS_BANGUMI_EXPIRES_AT = "bangumi_expires_at"
USER_CONF_ACCOUNTS_BANGUMI_USER_ID = "bangumi_user_id"
USER_CONF_ACCOUNTS_BANGUMI_USERNAME = "bangumi_username"
USER_CONF_ACCOUNTS_BANGUMI_NICKNAME = "bangumi_nickname"
USER_CONF_ACCOUNTS_BANGUMI_AVATAR_PATH = "bangumi_avatar_path"
USER_CONF_ACCOUNTS_BANGUMI_REAUTH_REQUIRED = "bangumi_reauth_required"
USER_CONF_SAVEDATA_AUTO_DETECT = "auto_detect_save"
USER_CONF_SAVEDATA_ENABLED = "enabled"
USER_CONF_SAVEDATA_GDRIVE_CLIENT_ID = "gdrive_client_id"
USER_CONF_SAVEDATA_GDRIVE_CLIENT_SECRET = "gdrive_client_secret"
USER_CONF_SAVEDATA_GDRIVE_REFRESH_TOKEN = "gdrive_refresh_token"
USER_CONF_SAVEDATA_GDRIVE_ALL_GAMES = "gdrive_all_games"
USER_CONF_LOG_TO_FILE = "log_to_file"
USER_CONF_LOGS_WINE = "log_wine"
USER_CONF_LANGUAGE = "language"
USER_CONF_LAST_IMPORT_PREFIX = "last_import_prefix"
USER_CONF_THEME_MODE = "theme_mode"
USER_CONF_ACCENT = "theme_accent"
USER_CONF_REDUCE_MOTION = "reduce_motion"
USER_CONF_REDUCE_TRANSPARENCY = "reduce_transparency"
USER_CONF_LIQUID_OPTICS = "liquid_optics"
USER_CONF_PERFORMANCE_MODE = "performance_mode"
USER_CONF_EMULATION = "emulation_management"
USER_CONF_EMULATION_PSX_PATH = "psx_path"
USER_CONF_EMULATION_PSX_CONFIG = "psx_config"
USER_CONF_EMULATION_PS2_PATH = "ps2_path"
USER_CONF_EMULATION_PS2_CONFIG = "ps2_config"
USER_CONF_EMULATION_PS3_PATH = "ps3_path"
USER_CONF_EMULATION_PS3_CONFIG = "ps3_config"
USER_CONF_EMULATION_PSP_PATH = "psp_path"
USER_CONF_EMULATION_PSP_CONFIG = "psp_config"
USER_CONF_EMULATION_SWITCH_PATH = "switch_path"
USER_CONF_EMULATION_SWITCH_CONFIG = "switch_config"
USER_CONF_EMULATION_PC98_USE_BUNDLED = "pc98_use_bundled"
USER_CONF_EMULATION_PC98_PATH = "pc98_path"
USER_CONF_EMULATION_PC98_CORE_PATH = "pc98_core_path"
USER_CONF_EMULATION_PC98_SYSTEM_PATH = "pc98_system_path"
USER_CONF_EMULATION_PC98_CONFIG = "pc98_config"

# Emulation
EMULATION_PSX = "emulation-psx"
EMULATION_PS2 = "emulation-ps2"
EMULATION_PS3 = "emulation-ps3"
EMULATION_PSP = "emulation-psp"
EMULATION_SWITCH = "emulation-switch"
EMULATION_PC98 = "emulation-pc98"

# Native games
NATIVE_PREFIX_NAME = "Native"
NATIVE = "native"

# Available UI languages ("" = follow system locale)
LANGUAGES = [
    {"code": "", "name": QT_TRANSLATE_NOOP("Config", "System")},
    {"code": "en", "name": "English"},
    {"code": "zh_CN", "name": "简体中文"},
]

# 主题与动效配置
THEME_MODES = ("system", "light", "dark")
THEME_ACCENTS = {
    "blue": {"light": "#007AFF", "dark": "#0A84FF"},
    "purple": {"light": "#AF52DE", "dark": "#BF5AF2"},
    "pink": {"light": "#FF2D55", "dark": "#FF375F"},
    "red": {"light": "#FF3B30", "dark": "#FF453A"},
    "orange": {"light": "#FF9500", "dark": "#FF9F0A"},
    "yellow": {"light": "#FFCC00", "dark": "#FFD60A"},
    "green": {"light": "#34C759", "dark": "#30D158"},
    "graphite": {"light": "#8E8E93", "dark": "#98989D"},
}
DEFAULT_THEME_MODE = "system"
DEFAULT_THEME_ACCENT = "blue"
DEFAULT_REDUCE_MOTION = False
DEFAULT_REDUCE_TRANSPARENCY = False
DEFAULT_LIQUID_OPTICS = True
DEFAULT_PERFORMANCE_MODE = False

# User config
GAMESCOPE_INSTALLED = False
VULKAN_INSTALLED = False
UMU_RUN_INSTALLED = False
WINETRICKS_INSTALLED = False
RT_UPSCALING_INSTALLED = False

# Ensure directories exist
DATA_DIR.mkdir(parents=True, exist_ok=True)
COVERS_DIR.mkdir(parents=True, exist_ok=True)
SCREENSHOTS_DIR.mkdir(parents=True, exist_ok=True)
DETAILS_DIR.mkdir(parents=True, exist_ok=True)
DETAIL_ASSETS_DIR.mkdir(parents=True, exist_ok=True)
COLLECTION_COVERS_DIR.mkdir(parents=True, exist_ok=True)
LOG_DIR.mkdir(parents=True, exist_ok=True)
WINE_RUNNERS_DIR.mkdir(parents=True, exist_ok=True)
# PROTON_RUNNERS_DIR.mkdir(parents=True, exist_ok=True) # Don't create in case steam not installed
PREFIXES_DIR.mkdir(parents=True, exist_ok=True)
DXVK_DIR.mkdir(parents=True, exist_ok=True)
