"""设置「通用」里的「更新」：版本、检查和下载、自动更新，和平时不显示的试用版开关。"""

from __future__ import annotations

from PySide6.QtWidgets import QApplication

from grandmaster.ui.context import UiContext
from grandmaster.ui.pages.settings.group import SettingsGroup, in_row
from grandmaster.ui.widgets.basic import button, label
from grandmaster.version import app_version, is_trial, version_text

TRIAL_NOTE = "新功能先在这里试，好用再发正式版。关掉以后会装回正式版。"
TRIAL_TAPS = 5  # 连点几下「当前版本」显示试用版的开关


class UpdateSettings(SettingsGroup):
    def __init__(self, ctx: UiContext) -> None:
        super().__init__(ctx)
        form = self.form = self.section("更新")
        updates = self.c.updates
        name = version_text()
        self.version_label = label(name if app_version() in name else f"{name}（{app_version()}）")
        self.version_label.mousePressEvent = self._version_tapped
        form.row("当前版本", self.version_label)
        self.status = label("还没有检查", "muted", wrap=True)
        form.row("状态", self.status)
        self.btn_check = button("检查更新", updates.check)
        self.btn_download = button("下载更新", updates.download)
        self.btn_apply = button("立即重启更新", updates.apply, "primary")
        self.btn_log = button("复制更新日志", self._copy_log)
        form.row("", in_row(self.btn_check, self.btn_download, self.btn_apply, self.btn_log))
        self.btn_download.hide()
        self.btn_apply.hide()
        form.row("自动更新", self.toggle("每天检查一次新版本，在后台下载，新数据也在里面", "auto_update_app"))
        form.row("", self.toggle("数据一周没更新、又没有新版本时，单独联网查一次", "auto_update_data"))
        # 试用版是给作者用的，平时不显示，免得别人误开
        self.trial_toggle = self.toggle("提前收到还没发布的新版本", "trial_builds", updates.trial_changed)
        self.trial_note = label(TRIAL_NOTE, "faint", wrap=True)
        form.row("试用版", self.trial_toggle)
        form.row("", self.trial_note)
        self._taps = 0
        self._show_trial(self.s.trial_builds or is_trial())
        updates.changed.connect(self.show_state)

    def _show_trial(self, on: bool) -> None:
        for w in (self.trial_toggle, self.trial_note):
            self.form.setRowVisible(w, on)

    def _version_tapped(self, _event) -> None:
        self._taps += 1
        if self._taps >= TRIAL_TAPS:
            self._show_trial(True)

    def show_state(self, state: dict) -> None:
        st = state.get("state")
        self.status.setText(state.get("text", ""))
        self.btn_download.setVisible(st == "available" or (st == "error" and state.get("update") is not None))
        self.btn_download.setText("重试下载" if st == "error" else "下载更新")
        self.btn_apply.setVisible(st == "ready")
        for w in (self.btn_check, self.trial_toggle):
            w.setEnabled(st not in ("checking", "downloading"))

    def _copy_log(self) -> None:
        QApplication.clipboard().setText(self.c.updates.diagnostics())
        self.btn_log.setText("已复制")
