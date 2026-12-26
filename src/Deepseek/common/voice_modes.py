"""Contraction settings per voice mode, shared by every route's context reader.

A fingerprint's ``contraction_rate`` describes ordinary speech only. A character
who narrates, types, or wears a persona can use another setting there, recorded
on the fingerprint's ``<mode>`` elements.
"""

from __future__ import annotations

from typing import Any, Dict
from xml.etree import ElementTree as ET

_MEANING = {
    "held": "full forms by default",
    "mixed": "common contractions, full forms elsewhere",
    "open": "contracts wherever natural English does",
}


def contraction_by_mode(fingerprint: ET.Element) -> Dict[str, str]:
    """``{mode id: held|mixed|open}``, or ``{}`` when one setting covers every mode.

    Empty is the common case, and it keeps those characters' guidance unchanged.
    """
    settings = {
        str(mode.get("id")): str(mode.get("contraction"))
        for mode in fingerprint.iterfind("mode")
        if mode.get("id") and mode.get("contraction") in _MEANING
    }
    return settings if len(set(settings.values())) > 1 else {}


def describe_contraction_by_mode(profile: Dict[str, Any]) -> str:
    """One line for a voice profile, e.g. ``speech: held (full forms by default); ...``."""
    settings = profile.get("contraction_by_mode") or {}
    return "; ".join(f"{mode}: {name} ({_MEANING[name]})" for mode, name in settings.items())
