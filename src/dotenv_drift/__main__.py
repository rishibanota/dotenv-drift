"""Allow running via `python -m dotenv_drift`."""

from dotenv_drift.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
