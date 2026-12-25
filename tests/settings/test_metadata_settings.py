from core import config
from core.settings_manager import SettingsManager
from services.settings_service import SettingsService
from viewmodels.metadata_settings_vm import MetadataSettingsViewModel


def test_metadata_settings_read_write_and_vm(qapp, tmp_path):
    settings = SettingsManager()

    assert SettingsService.read(settings, "metadata.vndb_enabled") is True
    assert SettingsService.read(settings, "metadata.bangumi_enabled") is True
    assert SettingsService.read(settings, "metadata.ymgal_enabled") is True
    assert SettingsService.read(settings, "metadata.timeout_seconds") == 10
    assert SettingsService.read(settings, "metadata.bangumi_token") == ""

    SettingsService.write(settings, config.USER_CONF_NAME_AUTOCOMPLETE, "bangumi")
    assert SettingsService.read(settings, config.USER_CONF_NAME_AUTOCOMPLETE) == "bangumi"

    vm = MetadataSettingsViewModel(settings=settings)
    vm.set_bangumi_enabled(False)
    vm.set_timeout_seconds(25)
    vm.set_bangumi_token("  tok-123  ")

    assert vm.bangumiEnabled is False
    assert vm.timeoutSeconds == 25
    assert vm.bangumiToken == "tok-123"

    assert vm.blurSensitiveImages is True
    vm.set_blur_sensitive_images(False)
    assert SettingsService.read(settings, "metadata.blur_sensitive_images") is False

    # 移动字段优先级：将 bangumi 左移到第一位
    vm.moveSourcePriority("description", "bangumi", -1)
    desc_entry = next(item for item in vm.fieldPriorities if item["field"] == "description")
    assert desc_entry["order"][0] == "bangumi"

    vm.resetPriorities()
    desc_entry_reset = next(item for item in vm.fieldPriorities if item["field"] == "description")
    assert desc_entry_reset["order"] == ["vndb", "bangumi", "ymgal"]

    # 标题语言默认 follow_app，支持枚举校验与非法值忽略
    assert vm.titleLanguage == "follow_app"
    assert [opt["value"] for opt in vm.titleLanguageOptions] == ["follow_app", "zh", "ja", "en"]
    vm.titleLanguage = "ja"
    assert SettingsService.read(settings, "metadata.title_language") == "ja"
    vm.titleLanguage = "bogus"
    assert vm.titleLanguage == "ja"
