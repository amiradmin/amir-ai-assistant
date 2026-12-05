#!/usr/bin/env python3
"""Start the existing Wine terminal with a private, read-only recovery configuration."""
import argparse
import configparser
import fcntl
import os
from pathlib import Path
import subprocess
import tempfile
import time


def recovery_config(original):
    raw = original.read_bytes()
    text = raw.decode("utf-16" if raw.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig")
    config = configparser.ConfigParser(interpolation=None, strict=False, allow_no_value=True)
    config.optionxform = str
    config.read_string(text)
    experts_name = next((name for name in config.sections() if name.casefold() == "experts"), None)
    if experts_name is None:
        raise ValueError("The existing MT5 configuration has no Experts section")
    settings = list(config[experts_name].items())
    config.remove_section(experts_name)
    config.add_section("Experts")
    forced = {"allowlivetrading", "allowdllimport", "enabled"}
    for key, value in settings:
        if key.casefold() not in forced:
            config["Experts"][key] = value
    config["Experts"].update(AllowLiveTrading="0", AllowDllImport="0", Enabled="1")
    # Use the saved chart profile. Do not start a script or tester from copied settings.
    for section in config.sections():
        if section.casefold() in ("startup", "tester"):
            config.remove_section(section)
    return config


def supervise(command, env):
    delay = 5
    while True:
        started = time.monotonic()
        result = subprocess.run(command, env=env, check=False)
        if result.returncode == 0:
            return
        if time.monotonic() - started > 300:
            delay = 5
        time.sleep(delay)
        delay = min(delay * 2, 60)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("prefix", type=Path)
    parser.add_argument("terminal", type=Path)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    prefix, terminal = args.prefix.resolve(), args.terminal.resolve()
    if not terminal.is_file() or not terminal.is_relative_to(prefix):
        parser.error("Use a terminal executable from the existing Wine prefix")
    if (prefix / "dosdevices/z:").resolve() != Path("/"):
        parser.error("The existing Wine prefix does not map Z: to the Linux filesystem")
    original = next((terminal.parent / d / "common.ini" for d in ("Config", "config")
                     if (terminal.parent / d / "common.ini").is_file()), None)
    if original is None:
        parser.error("The existing terminal configuration is missing")
    config = recovery_config(original)
    if args.check:
        return
    runtime = os.environ.get("XDG_RUNTIME_DIR")
    if not runtime:
        parser.error("An active Ubuntu desktop session is required")
    with (Path(runtime) / "amir-mt5-recovery.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        with tempfile.TemporaryDirectory(prefix="amir-mt5-", dir=runtime) as temp:
            startup = Path(temp) / "recovery.ini"
            with startup.open("w", encoding="utf-16", newline="\r\n") as stream:
                config.write(stream, space_around_delimiters=False)
            startup.chmod(0o600)
            windows_path = "Z:" + str(startup).replace("/", "\\")
            supervise(["wine", str(terminal), f"/config:{windows_path}"],
                      env={**os.environ, "WINEPREFIX": str(prefix)})


if __name__ == "__main__":
    main()
