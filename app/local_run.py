"""Convenient local-only launcher; explicitly loads the user's ignored .env."""
from pathlib import Path

from dotenv import load_dotenv
import uvicorn

ROOT = Path(__file__).resolve().parent.parent


def load_local_settings(path: Path = ROOT / ".env") -> None:
    if not path.is_file():
        raise SystemExit("Missing .env. Copy .env.example to .env and edit the local copy.")
    # The explicit local file wins over stale process variables, including blank keys.
    load_dotenv(dotenv_path=path, override=True, interpolate=False)


def main() -> None:
    load_local_settings()
    uvicorn.run("app.main:app", host="127.0.0.1", port=8000, reload=True, access_log=False,
                reload_dirs=[str(ROOT / "app")])


if __name__ == "__main__":
    main()
