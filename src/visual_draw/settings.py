"""Where the experiment finds the backend, and which models and project it uses. Every value can be set with a
``VD_*`` environment variable; the defaults are the backend's own (its worker's default model and key model, the GenEd
Vertex project), and the scene specs are written by the key model.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Settings:
    backend_dir: Path
    model: str
    key_model: str | None
    """Reads a page the first model cannot (its reply runs away), as production's key model does."""
    spec_model: str
    """Writes the scene specs: the stronger model, as a spec is a drawing decision, not a reading."""
    gcp_project: str
    gcp_location: str


def load_settings() -> Settings:
    env = os.environ.get
    return Settings(
        backend_dir=Path(env("VD_BACKEND_DIR") or Path.home() / "Desktop" / "backend"),
        model=env("VD_MODEL") or "google_vertex/gemini-3.1-flash-lite",
        key_model=env("VD_KEY_MODEL", "google_vertex/gemini-3.8-flash") or None,
        spec_model=env("VD_SPEC_MODEL") or "google_vertex/gemini-3.8-flash",
        gcp_project=env("VD_GCP_PROJECT") or "gen-lang-client-0778291278",
        gcp_location=env("VD_GCP_LOCATION") or "global",
    )
