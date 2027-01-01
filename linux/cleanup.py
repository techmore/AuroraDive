"""Conservative formatting for final English prose, never command parsing."""
import re

# Prefer leaving a whole technical line alone to changing a literal or identifier.
_LITERAL = re.compile(
    r"[`{}\[\]<>@/\\_=|$#~*()]|(?:^|\s)--?\w|\w+::\w+|"
    r"\b\w+\.\w+|\b(?:git|nix|sudo|curl|ssh|python3?|npm|pip|bash|echo|printf)\s",
    re.I,
)
_COMMAND = re.compile(
    r"(?:circle|write|list apps|quit|exit|stop|goodbye|what(?:'s| is) open|"
    r"what (?:apps|applications) are (?:open|running)|which apps are open)\b",
    re.I,
)
# Require a separately punctuated cue, with prose on both sides. Never interpret
# "a new line of products", quoted phrases, or bare mentions as instructions.
_BREAK = re.compile(
    r"(?P<before>[.!?,]) +new +(?P<kind>line|paragraph) *[.,] +(?=[A-Za-z])",
    re.I,
)
_INITIAL = re.compile(r"(^|\n|[.!?] +)([a-z]+(?:'[a-z]+)?)\b(?![-’])")
_ABBREV = re.compile(r"\b(?:Mr|Mrs|Ms|Dr|Prof|St|vs|etc|e\.g|i\.e|[A-Z])\.$", re.I)


def _line(line: str) -> str:
    if (not line or line[0].isspace() or _COMMAND.match(line)
            or _LITERAL.search(line) or any(c in line for c in '"“”‘')):
        return line
    line = re.sub(r"(?<=\w) +([,!?;:.])(?= |$)", r"\1", line)
    line = re.sub(r"(?<=[a-zA-Z]) *([,;:!?]) *(?=[A-Za-z])", r"\1 ", line)
    line = re.sub(r"([.,;:!?]) {2,}(?=[A-Za-z])", r"\1 ", line)

    def initial(match):
        if match[1].startswith(".") and _ABBREV.search(line[:match.start() + 1]):
            return match[0]
        word = match[2]
        return match[1] + word[0].upper() + word[1:]

    def separate(match):
        mark = match["before"]
        separator = "\n\n" if match["kind"].lower() == "paragraph" else "\n"
        return ("" if mark == "," else mark) + separator

    line = _BREAK.sub(separate, line)
    return _INITIAL.sub(initial, line)


def polish(text: str) -> str:
    """Format prose without adding words or guessing terminal punctuation."""
    if "```" in text or "\r" in text:
        return text
    return "\n".join(_line(line) for line in text.split("\n"))
