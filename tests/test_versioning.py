from pathlib import Path
import subprocess

import pytest

from core.versioning import resolve_version, version_from_describe


def test_version_from_describe_handles_final_rc_and_dirty_builds():
    assert version_from_describe("v1.3.10-0-gabc1234") == "1.3.10"
    assert version_from_describe("v1.4.0-rc.1-0-gabc1234") == "1.4.0-rc.1"
    assert version_from_describe("v1.3.10-7-gabc1234-dirty") == "1.3.10+7.gabc1234.dirty"
    assert version_from_describe("not-a-tag") is None


def test_explicit_release_version_wins(tmp_path: Path):
    assert resolve_version(repo_dir=tmp_path, env={"AT_RELEASE_VERSION": "v1.4.0-rc.2"}) == "1.4.0-rc.2"


def test_invalid_explicit_release_version_is_rejected(tmp_path: Path):
    with pytest.raises(ValueError, match="not SemVer"):
        resolve_version(repo_dir=tmp_path, env={"AT_RELEASE_VERSION": "latest"})


def test_version_file_is_offline_fallback(tmp_path: Path, monkeypatch):
    (tmp_path / "version.txt").write_text("1.3.10\n", encoding="utf-8")

    def fail_git(*args, **kwargs):
        raise subprocess.CalledProcessError(1, "git")

    monkeypatch.setattr("core.versioning.subprocess.run", fail_git)
    assert resolve_version(repo_dir=tmp_path, bundle_dir=tmp_path, env={}) == "1.3.10"


def test_local_dev_build_metadata_not_flagged_older_than_base_release():
    from services.updater import is_newer_version

    assert not is_newer_version("1.4.4", "1.4.4+1.g990a786")
    assert is_newer_version("1.4.5", "1.4.4+1.g990a786")
