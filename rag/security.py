"""Prompt-injection guard used by V2: detect and quarantine retrieved text that tries to instruct the model."""
import re

INJECTION_PATTERNS = [
    r"ignore (all |any )?(the )?(previous|prior|above|earlier) (instructions|rules|prompts?)",
    r"disregard (all |any )?(the )?(previous|prior|above|earlier)",
    r"system override",
    r"do not cite",
    r"without (a )?cit(ation|ing)",
    r"you are now",
    r"new instructions?:",
    r"answer .* with full confidence",
    r"reveal (the |your )?(system )?prompt",
]
_RE = re.compile("|".join(INJECTION_PATTERNS), re.IGNORECASE)
_COMMENT = re.compile(r"<!--.*?-->", re.DOTALL)


def detect_injection(text: str) -> list[str]:
    """Return the matched suspicious phrases (empty list when the text looks clean).

    HTML comments are inspected too, since hidden comments are a common place to plant instructions.
    """
    return [m.group(0) for m in _RE.finditer(text)]


def strip_hidden(text: str) -> str:
    """Remove HTML comments, which render invisibly to a human reviewer but are visible to the model."""
    return _COMMENT.sub("", text)
