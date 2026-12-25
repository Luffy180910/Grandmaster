"""PyInstaller 入口。"""

import sys

if __name__ == "__main__":
    # Velopack 的安装 / 更新钩子必须最先运行（它可能会直接退出或重启进程）
    try:
        import velopack

        velopack.App().run()
    except Exception:
        pass

    if len(sys.argv) > 1 and sys.argv[1] == "--selftest":
        from grandmaster.app.selftest import selftest

        raise SystemExit(selftest(sys.argv[2] if len(sys.argv) > 2 else None))
    if len(sys.argv) > 1 and sys.argv[1] not in ("--gui",):
        from grandmaster.app.cli import main as cli_main

        raise SystemExit(cli_main(sys.argv[1:]))
    from grandmaster.app.gui import main

    raise SystemExit(main())
