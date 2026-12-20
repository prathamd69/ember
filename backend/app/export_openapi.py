"""Write the OpenAPI schema as stable JSON.

Usage (from backend/):
    python -m app.export_openapi                      # -> <repo>/docs/openapi.json
    python -m app.export_openapi --output some.json   # -> any path

Works offline: building the schema never touches AWS.
"""

import argparse
import json
from pathlib import Path

from app.main import app

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_OUTPUT = REPO_ROOT / "docs" / "openapi.json"


def render_openapi() -> str:
    return (
        json.dumps(app.openapi(), indent=2, sort_keys=True, ensure_ascii=False) + "\n"
    )


def export_openapi(output: Path = DEFAULT_OUTPUT) -> Path:
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(render_openapi(), encoding="utf-8", newline="\n")
    return output


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Export Ember's OpenAPI schema.")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args(argv)
    print(f"Wrote {export_openapi(args.output)}")


if __name__ == "__main__":
    main()
