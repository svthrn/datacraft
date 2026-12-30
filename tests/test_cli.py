import subprocess
import sys
from importlib.metadata import version


def test_version_matches_installed_package() -> None:
    result = subprocess.run(
        [sys.executable, "-m", "datacraft", "--version"],
        capture_output=True,
        text=True,
        check=True,
    )

    assert result.stdout.strip() == f"datacraft {version('datacraft')}"
    assert result.stderr == ""


def test_unknown_option_returns_usage_error() -> None:
    result = subprocess.run(
        [sys.executable, "-m", "datacraft", "--unknown-option"],
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 2
    assert "--unknown-option" in result.stderr
