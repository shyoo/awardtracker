import hashlib
import os
import platform
import shutil
import subprocess
from pathlib import Path

import pytest


REPO_ROOT = Path(__file__).resolve().parent.parent
SKILL_FILE = REPO_ROOT / ".claude" / "skills" / "deploy" / "SKILL.md"
WIN_SCRIPT = REPO_ROOT / "scripts" / "deploy-win.ps1"
MAC_SCRIPT = REPO_ROOT / "scripts" / "deploy-macos.sh"


def test_deploy_skill_definition_and_references():
    assert SKILL_FILE.is_file(), "Expected .claude/skills/deploy/SKILL.md to exist"
    text = SKILL_FILE.read_text(encoding="utf-8")

    # Valid YAML frontmatter naming the skill "deploy"
    assert text.startswith("---\n") or text.startswith("---\r\n")
    assert "name: deploy" in text
    assert "description:" in text

    # References both platform scripts and auto-kill option
    assert "scripts/deploy-win.ps1" in text
    assert "scripts/deploy-macos.sh" in text
    assert "-AutoKill" in text
    assert "--auto-kill" in text
    assert "/Applications/AwardTracker.app" in text
    assert WIN_SCRIPT.is_file()
    assert MAC_SCRIPT.is_file()


def test_macos_deploy_script_uses_lf_line_endings():
    raw = MAC_SCRIPT.read_bytes()
    assert b"\r\n" not in raw, "scripts/deploy-macos.sh must use LF line endings for macOS bash"
    assert raw.startswith(b"#!/bin/bash\n")


@pytest.mark.skipif(platform.system() != "Windows", reason="Windows PowerShell test")
def test_windows_deploy_script_syntax():
    parse_cmd = (
        "$errors = $null; "
        f"[System.Management.Automation.Language.Parser]::ParseFile('{WIN_SCRIPT}', [ref]$null, [ref]$errors) | Out-Null; "
        "if ($errors -and $errors.Count -gt 0) { $errors | ForEach-Object { Write-Error $_.Message }; exit 1 }"
    )
    parse_res = subprocess.run(
        ["powershell", "-NoProfile", "-Command", parse_cmd],
        capture_output=True,
        text=True,
        check=False,
    )
    assert parse_res.returncode == 0, f"PowerShell parse error: {parse_res.stderr}"


@pytest.mark.skipif(platform.system() != "Windows", reason="Windows PowerShell test")
def test_windows_deploy_script_local_copy_or_running_guard(tmp_path: Path):
    fake_exe = tmp_path / "source" / "awardtracker.exe"
    fake_exe.parent.mkdir(parents=True)
    payload = b"MZ-fake-awardtracker-binary-for-deploy-test"
    fake_exe.write_bytes(payload)

    target_dir = tmp_path / "install" / "AwardTracker"

    running = subprocess.run(
        ["powershell", "-NoProfile", "-Command", "(Get-Process -Name awardtracker -ErrorAction SilentlyContinue).Count"],
        capture_output=True,
        text=True,
        check=False,
    )
    is_running = running.stdout.strip().isdigit() and int(running.stdout.strip()) > 0

    res = subprocess.run(
        [
            "powershell",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(WIN_SCRIPT),
            "-SkipBuild",
            "-NoElevate",
            "-SourceExe",
            str(fake_exe),
            "-InstallDir",
            str(target_dir),
        ],
        capture_output=True,
        text=True,
        check=False,
    )

    if is_running:
        # Without -AutoKill, script must refuse to proceed when Award Tracker is running.
        assert res.returncode != 0
        assert "currently running" in (res.stdout + res.stderr).lower()
        assert not (target_dir / "awardtracker.exe").exists()
        return

    assert res.returncode == 0, f"deploy-win.ps1 failed:\nSTDOUT:\n{res.stdout}\nSTDERR:\n{res.stderr}"
    installed_exe = target_dir / "awardtracker.exe"
    assert installed_exe.is_file()
    assert hashlib.sha256(installed_exe.read_bytes()).hexdigest() == hashlib.sha256(payload).hexdigest()
    assert (target_dir / "LICENSE").is_file()
    assert (target_dir / "NOTICE").is_file()


@pytest.mark.skipif(platform.system() == "Windows", reason="POSIX bash deploy script test")
def test_macos_deploy_script_syntax_and_local_copy(tmp_path: Path):
    bash = shutil.which("bash")
    if not bash:
        pytest.skip("bash not available")

    # 1. Bash syntax check
    syntax = subprocess.run([bash, "-n", str(MAC_SCRIPT)], capture_output=True, text=True, check=False)
    assert syntax.returncode == 0, f"bash -n failed: {syntax.stderr}"

    # 2. End-to-end bundle deploy into a temporary install directory using --skip-build.
    fake_app = tmp_path / "src" / "AwardTracker.app"
    bin_file = fake_app / "Contents" / "MacOS" / "awardtracker"
    bin_file.parent.mkdir(parents=True)
    payload = b"fake-macho-binary-for-deploy-test"
    bin_file.write_bytes(payload)
    os.chmod(bin_file, 0o755)

    target_apps = tmp_path / "Applications"
    res = subprocess.run(
        [
            bash,
            str(MAC_SCRIPT),
            "--skip-build",
            "--source-app",
            str(fake_app),
            "--install-dir",
            str(target_apps),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert res.returncode == 0, f"deploy-macos.sh failed:\nSTDOUT:\n{res.stdout}\nSTDERR:\n{res.stderr}"

    installed_bin = target_apps / "AwardTracker.app" / "Contents" / "MacOS" / "awardtracker"
    assert installed_bin.is_file()
    assert hashlib.sha256(installed_bin.read_bytes()).hexdigest() == hashlib.sha256(payload).hexdigest()
