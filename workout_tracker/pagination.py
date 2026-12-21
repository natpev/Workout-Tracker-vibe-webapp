# SHAMELESSLY VIBE-CODED — AI-generated with minimal human supervision. Review before trusting.
"""Shared, bounded page input for person-specific history views."""
import re

from .catalog import ValidationError

PAGE_SIZE = 25


def page_number(value):
    """Reject malformed or excessive offsets before conversion or SQL binding."""
    if value is None:
        return 1
    if not re.fullmatch(r"[1-9][0-9]{0,7}", value):
        raise ValidationError("Choose a valid page number.")
    return int(value)
