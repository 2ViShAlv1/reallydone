"""Compare texts word by word, in lower case. Everything that looks for words uses this."""

import re


def words(text: str) -> str:
    """Only the words, in lower case: spacing, bold marks and quote styles do not matter."""
    return " ".join(re.findall(r"\w+", text.lower()))


def was_said(part: str, text: str) -> bool:
    """True when the words stand in the text, complete and in the same order."""
    return bool(words(part)) and f" {words(part)} " in f" {words(text)} "
