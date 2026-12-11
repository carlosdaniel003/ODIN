"""Presentation totals derived from completed F2 inspections, never the cycle latch."""
from __future__ import annotations

from datetime import datetime, timedelta


# 00:00 is an explicit provisional boundary, editable by the operator.
DEFAULT_SHIFT_STARTS = ("06:45", "16:33", "00:00")


def normalize_shift_starts(starts):
    if not isinstance(starts, (tuple, list)) or len(starts) != 3:
        raise ValueError("Informe os três horários de início dos turnos.")
    try:
        parsed = tuple(datetime.strptime(value, "%H:%M").strftime("%H:%M") for value in starts)
    except (ValueError, TypeError) as exc:
        raise ValueError("Horário de turno inválido.") from exc
    minutes = tuple(int(value[:2])*60 + int(value[3:]) for value in parsed)
    offsets = tuple((minute-minutes[0]) % 1440 for minute in minutes)
    if not 0 < offsets[1] < offsets[2] < 1440:
        raise ValueError("Os três turnos devem começar em horários distintos e na ordem 1, 2 e 3.")
    return parsed


class F2ShiftCounter:
    def __init__(self, starts=DEFAULT_SHIFT_STARTS):
        self.starts = normalize_shift_starts(starts)
        self._times = tuple(datetime.strptime(value, "%H:%M").time() for value in self.starts)
        self.key = None
        self.ok = self.ng = 0

    def shift_at(self, now):
        candidates = []
        for index, clock in enumerate(self._times, 1):
            start = datetime.combine(now.date(), clock)
            if start > now:
                start -= timedelta(days=1)
            candidates.append((start, index))
        return max(candidates)

    def advance(self, now):
        key = self.shift_at(now)
        if key != self.key:
            self.key = key
            self.ok = self.ng = 0

    def record(self, status, completed_at, now):
        self.advance(now)
        if self.shift_at(completed_at) != self.key:
            return
        if status == "OK":
            self.ok += 1
        elif status == "NG":
            self.ng += 1

    def restore(self, records, now):
        self.key = None
        self.advance(now)
        for record in records:
            try:
                moment = datetime.strptime(record["data"] + " " + record["hora"], "%d/%m/%Y %H:%M:%S")
            except (KeyError, ValueError, TypeError):
                continue
            if moment <= now:
                self.record(record.get("status"), moment, now)

    @property
    def totals(self):
        return self.ok + self.ng, self.ok, self.ng
