"""
Compatibility launcher for the TechHub admin desktop app.

The original file in this project was truncated and could not even be parsed.
This wrapper keeps the entry point stable by delegating startup to `main.py`.
"""

from pathlib import Path
import runpy


if __name__ == "__main__":
    runpy.run_path(str(Path(__file__).with_name("main.py")), run_name="__main__")
