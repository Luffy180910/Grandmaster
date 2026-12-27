"""设置页。一组设置一个文件，都继承 ``group.SettingsGroup``；只有某个模式用的放在 ``pages/aram/settings.py``、``pages/tft/settings.py``。

加一项：在 ``config.Settings`` 里加上默认值，再在对应的那一组里写一行 ``form.row(…)``。
"""
