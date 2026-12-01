"""Bootstrap parsers and exit handling without network or runtime processes."""

import os
import platform
import subprocess
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]
BASH = ROOT / "scripts" / "install.sh"
POWERSHELL = ROOT / "scripts" / "install.ps1"


def _linux_env(tmp_path, arch):
    tools = tmp_path / "tools"
    tools.mkdir()
    uname = tools / "uname"
    uname.write_text("#!/bin/sh\nprintf 'Linux\\n'\n", encoding="utf-8")
    uname.chmod(0o755)
    return {**os.environ, "CHATARCH_HOME": str(arch), "HOME": str(tmp_path), "PATH": f"{tools}:{os.environ['PATH']}"}


@pytest.mark.skipif(platform.system() == "Windows", reason="Bash is covered on Linux")
def test_bash_dry_run_and_unknown_flag_are_read_only(tmp_path):
    arch = tmp_path / "arch"
    env = _linux_env(tmp_path, arch)
    for args, expected in [(["--dry-run"], 0), (["--bogus"], 2), (["--url-env"], 2)]:
        result = subprocess.run(["bash", str(BASH), *args], env=env, text=True, capture_output=True)
        assert result.returncode == expected, result.stdout + result.stderr
        assert not arch.exists()


@pytest.mark.skipif(platform.system() == "Windows", reason="Bash is covered on Linux")
def test_bash_propagates_native_uv_failure(tmp_path):
    arch = tmp_path / "arch"
    binary = arch / "bin" / "uv"
    binary.parent.mkdir(parents=True)
    binary.write_text("#!/bin/sh\nexit 47\n", encoding="utf-8")
    binary.chmod(0o755)
    env = _linux_env(tmp_path, arch)
    result = subprocess.run(["bash", str(BASH), "--no-start"], env=env, text=True, capture_output=True)
    assert result.returncode == 47, result.stdout + result.stderr


def test_powershell_script_has_safe_parser_and_pinned_package():
    text = POWERSHELL.read_text(encoding="utf-8")
    assert 'chatclash==0.1.11' in text
    assert '--dry-run' in text
    assert '--no-start' in text
    assert 'unknown option' in text
    assert 'UV_UNMANAGED_INSTALL' in text


@pytest.mark.skipif(platform.system() != "Windows", reason="Native PowerShell behavior runs on Windows CI")
def test_powershell_dry_run_and_unknown_flag_are_read_only(tmp_path):
    arch = tmp_path / "arch"
    env = {**os.environ, "CHATARCH_HOME": str(arch)}
    for args, expected in [(["--dry-run"], 0), (["--bogus"], 2), (["--url-env"], 2)]:
        result = subprocess.run(["pwsh", "-NoProfile", "-File", str(POWERSHELL), *args], env=env, text=True, capture_output=True)
        assert result.returncode == expected, result.stdout + result.stderr
        assert not arch.exists()
