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

    # 旧配置残留 field_priorities 应被忽略，不报错
    settings.set(
        config.USER_CONF_METADATA,
        {
            **(settings.get(config.USER_CONF_METADATA, {}) or {}),
            "field_priorities": {"description": ["ymgal", "vndb", "bangumi"]},
        },
    )
    assert SettingsService.has_rule("metadata.field_priorities") is False
    assert SettingsService.read(settings, "metadata.vndb_enabled") is True

    # 标题语言默认 follow_app，支持枚举校验与非法值忽略
    assert vm.titleLanguage == "follow_app"
    assert [opt["value"] for opt in vm.titleLanguageOptions] == ["follow_app", "zh", "ja", "en"]
    vm.titleLanguage = "ja"
    assert SettingsService.read(settings, "metadata.title_language") == "ja"
    vm.titleLanguage = "bogus"
    assert vm.titleLanguage == "ja"

    # 匹配精度默认值 85，范围 70-100，越界与非法值被拒绝
    assert vm.matchPrecision == 85
    assert SettingsService.read(settings, "metadata.match_precision") == 85
    vm.matchPrecision = 70
    assert SettingsService.read(settings, "metadata.match_precision") == 70
    vm.matchPrecision = 100
    assert SettingsService.read(settings, "metadata.match_precision") == 100
    vm.matchPrecision = 69
    assert vm.matchPrecision == 100
    vm.matchPrecision = 101
    assert vm.matchPrecision == 100
    vm.matchPrecision = "bad"
    assert vm.matchPrecision == 100
