import os
from pathlib import Path
import subprocess

from scripts.mt5_recovery_login import recovery_config


def test_recovery_startup_preserves_original_and_disables_automation(tmp_path):
    source = tmp_path / "common.ini"
    source.write_text(
        "[Charts]\nProfileLast=Saved\n[Experts]\nAllowLiveTrading=1\nWebRequest=1\n"
        "WebRequestUrl=http://127.0.0.1:8030\n[StartUp]\nScript=OldScript\n", encoding="utf-16",
    )
    before = source.read_bytes()
    config = recovery_config(source)
    assert config["Experts"]["AllowLiveTrading"] == "0"
    assert config["Experts"]["AllowDllImport"] == "0"
    assert config["Experts"]["Enabled"] == config["Experts"]["WebRequest"] == "1"
    assert config["Charts"]["ProfileLast"] == "Saved"
    assert not config.has_section("StartUp")
    assert source.read_bytes() == before


def test_autostart_installer_is_repeatable_and_preserves_a_different_entry(tmp_path):
    prefix = tmp_path / "existing prefix"
    terminal = prefix / "drive_c" / "terminal64.exe"
    terminal.parent.mkdir(parents=True)
    (terminal.parent / "Config").mkdir()
    (terminal.parent / "Config/common.ini").write_text("[Experts]\nEnabled=1\n")
    terminal.touch()
    (prefix / "dosdevices").mkdir()
    (prefix / "dosdevices/z:").symlink_to("/")
    config_root = tmp_path / "config"
    script = Path(__file__).resolve().parents[1] / "scripts/install-mt5-autostart.sh"
    env = {**os.environ, "XDG_CONFIG_HOME": str(config_root)}
    args = [str(script), str(prefix), str(terminal)]
    subprocess.run(args, env=env, check=True, capture_output=True)
    subprocess.run(args, env=env, check=True, capture_output=True)
    destination = config_root / "autostart/amir-metatrader5.desktop"
    assert f'"{terminal}"' in destination.read_text()
    destination.write_text("custom desktop entry")
    assert subprocess.run(args, env=env, capture_output=True).returncode == 1
    assert destination.read_text() == "custom desktop entry"


def test_login_restarts_abnormal_exit_and_honors_clean_close(monkeypatch):
    from types import SimpleNamespace
    from scripts import mt5_recovery_login as launcher

    statuses = iter([1, 2, 0])
    sleeps = []
    monkeypatch.setattr(launcher.subprocess, "run", lambda *args, **kwargs: SimpleNamespace(returncode=next(statuses)))
    monkeypatch.setattr(launcher.time, "sleep", sleeps.append)
    launcher.supervise(["wine", "terminal64.exe"], {})
    assert sleeps == [5, 10]
