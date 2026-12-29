"""Experimental variable-lane matrix. Times are integer ticks or exact fractions.
Tempo segments use absolute milliseconds. Lane 0 is the most significant bit.
"""
from bisect import bisect_right
from fractions import Fraction
from typing import NamedTuple, Union


class Note(NamedTuple):
    ms: Fraction
    lane: int
    duration: Fraction
    section: int
    kind: int


class Tempo:
    """Right-continuous tempo map anchored at beat zero."""
    def __init__(self, changes):
        self.ms, self.bpm, self.beats = [], [], []
        for start, bpm in changes:
            start, bpm = Fraction(start), Fraction(bpm)
            if bpm <= 0 or (self.ms and start <= self.ms[-1]):
                raise ValueError("invalid tempo change")
            beat = self.beat(start) if self.ms else Fraction(0)
            self.ms.append(start)
            self.bpm.append(bpm)
            self.beats.append(beat)
        if not self.ms:
            raise ValueError("missing initial tempo")

    def segment(self, ms):
        return max(0, bisect_right(self.ms, ms) - 1)

    def beat(self, ms):
        i = self.segment(ms)
        return self.beats[i] + (Fraction(ms)-self.ms[i])*self.bpm[i]/60000

    def timestamp(self, beat):
        i = max(0, bisect_right(self.beats, beat)-1)
        return self.ms[i] + (Fraction(beat)-self.beats[i])*60000/self.bpm[i]


class Block(NamedTuple):
    segment: int
    timestamps: tuple
    masks: Union[bytes, tuple]
    durations: tuple
    sections: tuple
    kinds: tuple


def encode(notes, tempo, *, max_rows=4096, lanes=4):
    """Emit bounded columns in source order. Never sort or merge duplicate notes."""
    if type(lanes) is not int or not 1 <= lanes <= 2048:
        raise ValueError("invalid lane count")
    if type(max_rows) is not int or max_rows < 1:
        raise ValueError("invalid row limit")
    segment = previous = None
    times, masks, durations, sections, kinds = [], [], [], [], []

    def finish():
        return Block(segment, tuple(times), bytes(masks) if lanes <= 8 else tuple(masks), tuple(durations),
                     tuple(sections), tuple(kinds))

    for note in notes:
        if type(note.lane) is not int or not 0 <= note.lane < lanes or note.duration < 0:
            raise ValueError("invalid note")
        current = tempo.segment(note.ms)
        # Within a row bits are visited left to right. Restart the row when
        # that would change the original lane order or drop a duplicate.
        new_row = previous is None or note.ms != previous.ms or note.lane <= previous.lane
        if times and (current != segment or (new_row and len(times) == max_rows)):
            yield finish()
            times, masks, durations, sections, kinds = [], [], [], [], []
        segment = current
        if new_row:
            times.append(note.ms)
            masks.append(0)
        masks[-1] |= 1 << (lanes-1-note.lane)
        durations.append(note.duration)
        sections.append(note.section)
        kinds.append(note.kind)
        previous = note
    if times:
        yield finish()


def decode(blocks, tempo, *, lanes=4):
    if type(lanes) is not int or not 1 <= lanes <= 2048:
        raise ValueError("invalid lane count")
    for b in blocks:
        size = sum(mask.bit_count() for mask in b.masks)
        if (not size or len(b.timestamps) != len(b.masks) or
                any(len(c) != size for c in (b.durations, b.sections, b.kinds))):
            raise ValueError("inconsistent column lengths")
        i = 0
        for ms, mask in zip(b.timestamps, b.masks):
            if not 1 <= mask < 1 << lanes or tempo.segment(ms) != b.segment:
                raise ValueError("invalid tempo segment or mask")
            for lane in range(lanes):
                if mask & (1 << (lanes-1-lane)):
                    if b.durations[i] < 0:
                        raise ValueError("negative sustain")
                    yield Note(ms, lane, b.durations[i], b.sections[i], b.kinds[i])
                    i += 1
