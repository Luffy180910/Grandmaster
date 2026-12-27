"""tools/get_feedback.py：把传上去的取回来。"""

import io
import runpy
import zipfile

from tests.conftest import ROOT

tool = runpy.run_path(str(ROOT / "tools" / "get_feedback.py"))


class FakeCloud:
    def __init__(self) -> None:
        self.asked, self.note = [], "旧的"

    def listing(self) -> list[dict]:
        return [{"tag_name": "20261226-1", "name": "卡认错了", "body": self.note}]

    def download(self, tag: str, name: str) -> bytes:
        self.asked.append((tag, name))
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w") as package:
            package.writestr("state.json", "{}")
        return out.getvalue()


def test_downloads_once_and_keeps_the_note_fresh(tmp_path):
    cloud = FakeCloud()
    folder = tmp_path / "20261226-1"
    assert tool["fetch"](cloud, tmp_path) == [folder] and (folder / "state.json").exists()
    cloud.note = "新的"
    assert tool["fetch"](cloud, tmp_path) == [] and cloud.asked == [("20261226-1", "20261226-1.zip")]
    assert "新的" in (folder / "说明.md").read_text(encoding="utf-8")


def test_never_into_this_public_repository(capsys):
    assert tool["main"]([str(ROOT / "feedback")]) == 1 and not (ROOT / "feedback").exists()
    assert "公开" in capsys.readouterr().err
