"""Title normalization shared by cleaning (duplicate detection) and matching."""

import re
import unicodedata


def normalize_title(title: object) -> str:
    """Return a comparable form of a movie title.

    Lowercase, accents removed, punctuation removed, spaces collapsed.
    Digits are kept: without them "1917" would become empty and
    "Toy Story 3" would equal "Toy Story 4".
    A title without any Latin letter or digit becomes "" and is never matched.
    """
    text = unicodedata.normalize("NFKD", str(title).lower())
    text = "".join(char for char in text if not unicodedata.combining(char))
    text = re.sub(r"[^a-z\s0-9]", "", text)
    return re.sub(r"\s+", " ", text).strip()
