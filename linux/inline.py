"""Append-only stabilization for overlapping speech recognition drafts."""
import re


def _words(text):
    return [(match.group().casefold(), match.end()) for match in
            re.finditer(r"\w+(?:['’]\w+)*", text)]


class StableWords:
    """Create one instance per recording. Final input must cover the entire turn."""

    def __init__(self):
        self._sent = []
        self._previous = []
        self.drifted = False
        self._closed = False

    def update(self, text, final=False):
        if self._closed:
            return ""
        text = text.strip()
        tokens = _words(text)
        words = [key for key, _ in tokens]
        sent = len(self._sent)
        if final:
            self._closed = True
            if words[:sent] != self._sent:
                self.drifted = True
                return ""
            return text[tokens[sent - 1][1]:] if sent else text
        if not words:
            self._previous = []
            return ""

        # A rolling window can start partway through already committed words.
        # Accept a unique, anchored suffix only. Do not guess across edits.
        offset = 0
        if sent and words[:sent] != self._sent:
            matches = [i for i in range(1, sent - 2)
                       if self._sent[i:] == words[:sent-i]]
            if len(matches) != 1:
                self._previous = []
                return ""
            offset = matches[0]
        current = self._sent[:offset] + words
        common = 0
        for a, b in zip(current, self._previous):
            if a != b:
                break
            common += 1
        self._previous = current
        # Hold back the last word and its punctuation for later corrections.
        stop = min(common, len(current) - 1)
        if stop <= sent:
            return ""
        begin = tokens[sent - offset - 1][1] if sent else 0
        end = tokens[stop - offset - 1][1]
        self._sent = current[:stop]
        return text[begin:end]
