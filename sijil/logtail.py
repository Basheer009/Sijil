"""Reading on in a log that only grows (3.20.1).

Claude Code appends to a session's log for as long as the session runs, and a
live sync comes by every 30 seconds. Reading a 20 MB log from its first byte
each time was most of what Sijil read in a day. A `Tail` remembers how far it
got, and gives the lines written since.
"""

from __future__ import annotations

import json
import os
from typing import BinaryIO, Iterator

# Read in pieces of this size: Python's own 8 KB makes a million calls of a
# gigabyte.
BUFFER = 1 << 18
# How much of the end of what was read has to be there still.
_CHECK = 256


class Tail:
    """Where the reading of one file stopped."""

    def __init__(self) -> None:
        self.offset = 0
        self._file = 0                 # the file's own number: a replaced file has another
        self._last = b""

    def follows(self, handle: BinaryIO) -> bool:
        """Whether this file is still the one read before, only longer. One
        that was cut, replaced or written over is read from its start."""
        stat = os.fstat(handle.fileno())
        if stat.st_ino != self._file or stat.st_size < self.offset:
            return False
        handle.seek(self.offset - len(self._last))
        return handle.read(len(self._last)) == self._last

    def lines(self, handle: BinaryIO) -> Iterator[bytes]:
        """The lines since. One still being written waits for the next time -
        unless it is whole already and only its line's end is missing."""
        self._file = os.fstat(handle.fileno()).st_ino
        handle.seek(self.offset)
        for line in handle:
            if not line.endswith(b"\n") and not _whole(line):
                return
            self.offset += len(line)
            self._last = line[-_CHECK:]
            yield line


def _whole(line: bytes) -> bool:
    try:
        return isinstance(json.loads(line), dict)
    except ValueError:
        return False
