import sys

if len(sys.argv) > 1:
    from hexaram.cli import main
else:
    from hexaram.app import main

raise SystemExit(main())
