"""Start the API and dashboard without installing the package: python scripts/run_server.py"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from analyst.api.main import main  # noqa: E402

if __name__ == "__main__":
    main()