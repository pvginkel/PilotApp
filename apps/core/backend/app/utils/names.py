"""What is made of a person's full name: what their avatar shows, and a handle to begin
with."""

import re
import unicodedata


def initials(name: str) -> str:
    """The first two capitals of a full name. One with fewer, such as a handle that stands
    in for a name, gives the first letters of its first two words, in capitals."""
    capitals = [character for character in name if character.isupper()]
    if len(capitals) >= 2:
        return capitals[0] + capitals[1]
    words = re.findall(r"[^\W_]+", name)
    return "".join(word[0] for word in words[:2]).upper() or name[:1].upper()


def handle_prefill(name: str | None) -> str:
    """The first word of a full name, made to fit a handle, and empty where there is no
    name or nothing of the word fits."""
    if name is None:
        return ""
    folded = unicodedata.normalize("NFKD", name.split()[0].casefold())
    return re.sub(r"[^a-z0-9-]", "", folded.encode("ascii", "ignore").decode())
