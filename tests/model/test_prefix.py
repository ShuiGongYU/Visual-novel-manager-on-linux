from core.model.prefix import Prefix


def test_prefix_round_trip_preserves_fields():
    prefix = Prefix(
        name="vn-proton",
        path="/prefixes/vn-proton",
        runner="/runners/GE-Proton9-10",
        type="proton",
        codecs="wmp11 quartz2",
        winetricks="cjkfonts vcrun2022",
        fonts=True,
        update_date="2026-01-01 12:00:00",
        wayland=True,
        dpi=True,
        threetwop=False,
    )

    payload = prefix.to_dict()
    restored = Prefix.from_dict("vn-proton", payload)
    assert restored == prefix


def test_prefix_from_dict_ignores_embedded_name_and_uses_key_name():
    restored = Prefix.from_dict(
        "KeyName",
        {
            "name": "EmbeddedName",
            "path": "/prefixes/KeyName",
            "runner": "/runners/wine-10",
            "type": "wine",
        },
    )
    assert restored.name == "KeyName"
    assert restored.type == "wine"
    assert restored.fonts is False
