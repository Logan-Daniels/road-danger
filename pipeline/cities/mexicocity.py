"""Mexico City, now built by pipeline.cities.mexico (kept so the old command still works).

    .venv/bin/python -m pipeline.cities.mexicocity
"""
from .mexico import build

if __name__ == "__main__":
    build("mexicocity")
