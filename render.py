"""Standalone preview CLI. The same renderer runs inside the HA app."""
from pathlib import Path
from app.renderer.render import main

if __name__ == "__main__":
    main(Path(__file__).resolve().parent / "output")
