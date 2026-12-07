import pytest

from supercopypaste.config import (ConfigError, default_config_text, parse_combo, parse_config,
                                   parse_modifiers)


@pytest.mark.parametrize("platform", ["darwin", "win32", "linux"])
def test_default_configs_parse(platform, monkeypatch):
    monkeypatch.setattr("sys.platform", platform)
    cfg = parse_config(default_config_text(platform))
    assert cfg.store_mods != cfg.paste_mods
    assert cfg.show_previews is False  # privacy default
    assert cfg.persist_slots is True


def test_mac_defaults_match_spec(monkeypatch):
    monkeypatch.setattr("sys.platform", "darwin")
    cfg = parse_config(default_config_text("darwin"))
    assert cfg.store_mods == {"ctrl", "alt"}
    assert cfg.paste_mods == {"ctrl", "meta"}
    assert str(cfg.paste_keys) == "meta+v"


def test_modifier_aliases():
    assert parse_modifiers("Control+Option") == {"ctrl", "alt"}
    assert parse_modifiers("cmd+shift") == parse_modifiers("win+shift") == {"meta", "shift"}


def test_bad_modifier():
    with pytest.raises(ConfigError):
        parse_modifiers("ctrl+hyper")
    with pytest.raises(ConfigError):
        parse_modifiers("")


def test_combo():
    c = parse_combo("ctrl+shift+V")
    assert c.modifiers == {"ctrl", "shift"} and c.key == "v"
    with pytest.raises(ConfigError):
        parse_combo("ctrl+F5")


def test_same_store_and_paste_rejected():
    with pytest.raises(ConfigError):
        parse_config('[hotkeys]\nstore="ctrl+alt"\npaste="alt+ctrl"\n')


def test_app_overrides_case_insensitive():
    cfg = parse_config('[paste]\nrestore_delay_ms=100\n[apps."Code.exe"]\nrestore_delay_ms=900\nkeys="ctrl+shift+v"\n')
    s = cfg.for_app("code.exe")
    assert s.restore_delay_ms == 900 and str(s.paste_keys) == "ctrl+shift+v"
    assert cfg.for_app("other").restore_delay_ms == 100
    assert cfg.for_app(None).restore_delay_ms == 100


def test_invalid_values():
    with pytest.raises(ConfigError):
        parse_config("[paste]\nrestore_delay_ms = -5\n")
    with pytest.raises(ConfigError):
        parse_config("[privacy]\nshow_previews = 'yes'\n")
    with pytest.raises(ConfigError):
        parse_config("not = [valid")


@pytest.mark.parametrize("platform,copy", [("darwin", "meta+c"), ("win32", "ctrl+c"), ("linux", "ctrl+c")])
def test_store_defaults(platform, copy, monkeypatch):
    monkeypatch.setattr("sys.platform", platform)
    cfg = parse_config(default_config_text(platform))
    assert cfg.store_mode == "copy_selection"
    assert str(cfg.copy_keys) == copy


def test_terminal_overrides_avoid_plain_ctrl_c(monkeypatch):
    monkeypatch.setattr("sys.platform", "linux")
    cfg = parse_config(default_config_text("linux"))
    assert str(cfg.store_for_app("gnome-terminal-server").copy_keys) == "ctrl+shift+c"
    assert cfg.store_for_app("xterm").mode == "clipboard"
    monkeypatch.setattr("sys.platform", "win32")
    cfg = parse_config(default_config_text("win32"))
    assert cfg.store_for_app("conhost.exe").mode == "clipboard"
    assert str(cfg.store_for_app("WindowsTerminal.exe").copy_keys) == "ctrl+shift+c"


def test_bad_store_mode():
    with pytest.raises(ConfigError):
        parse_config('[store]\nmode="magic"\n')
