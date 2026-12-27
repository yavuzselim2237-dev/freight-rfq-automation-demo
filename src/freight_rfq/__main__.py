"""Allow invoking the CLI via `python -m freight_rfq`."""
from freight_rfq.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
