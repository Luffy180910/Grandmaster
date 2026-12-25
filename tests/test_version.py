"""版本号的写法。"""

import sys
from types import SimpleNamespace

import pytest

from grandmaster import version


@pytest.mark.parametrize("built, text, trial", [
    ("0.21.30", "v0.21.30", False),
    ("0.22.30-trial.131", "试用 131", True),
    (None, "源码运行", False),
])
def test_version_text(monkeypatch, built, text, trial):
    monkeypatch.setitem(sys.modules, "grandmaster._build", SimpleNamespace(BUILD_VERSION=built) if built else None)
    assert version.version_text() == text and version.is_trial() is trial


def test_not_a_version():
    with pytest.raises(ValueError):
        version.version_key(version.FROM_SOURCE)
