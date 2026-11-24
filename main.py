"""
datai - Unified Application Entry Point.
Runs the FastAPI analytical server with integrated React SPA.
"""

import sys
import uvicorn
from pathlib import Path

# Add project root to sys.path so engine and server resolve universally
PROJECT_ROOT = Path(__file__).resolve().parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


def main() -> None:
    """Launch the datai server."""
    print("🚀 Starting datai Autonomous BI & Analytical Engine...")
    print("📍 Dashboard URL: http://127.0.0.1:8000")
    print("⚡ DuckDB In-Memory: :memory: active")
    print("✨ Press Ctrl+C to terminate cleanly.\n")

    try:
        uvicorn.run(
            "server:app",
            host="127.0.0.1",
            port=8000,
            reload=False,
            log_level="info",
        )
    except KeyboardInterrupt:
        print("\n🛑 datai application stopped cleanly.")


if __name__ == "__main__":
    main()
