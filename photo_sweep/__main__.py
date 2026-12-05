"""Allow ``python -m photo_sweep``."""

from .cli import main

if __name__ == "__main__":
    raise SystemExit(main())
