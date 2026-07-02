from __future__ import annotations

from typing import Any, Dict

from pydantic import BaseModel, ConfigDict


class Artifacts(BaseModel):
    """Permissive schema for artifacts.json.

    The analyzer evolves quickly and the PDF renderer should not be fragile.
    We validate the handful of fields we require and allow everything else.
    """

    model_config = ConfigDict(extra="allow")

    title: str
    subtitle: str
    generated_at_iso: str
    source_name: str

    # Minimal required payload
    summary: Dict[str, Any]

    # Everything else is optional; renderer will safely .get()
    focus: Dict[str, Any] = {}