"""Fit one continuous flight of the bird carrying a carving on the upper deck."""
import math

import numpy as np

from module.base.lang import game_lang
from tasks.explore.minigames.data import minigame_spec

# PL10223 and PL10224. The same bird crosses x=649 twice every 3.9 seconds,
# in opposite directions. Its vertical displacement has twice that frequency.
_PERIOD = 3.9
_RATE = math.tau / _PERIOD
_PHASES = np.arange(720) * math.pi / 360.


def fit_arc(samples):
    """Fit the head positions at their observed times. Return seconds to the next crossing, side and RMS pixels."""
    if not 3 <= len(samples) <= 4 or any(len(sample) != 3 for sample in samples):
        return None
    t, x, y = np.asarray(samples, dtype=np.float64).T
    if (not np.isfinite((t, x, y)).all() or t[-1]-t[0] > 1.9 or np.any(np.diff(t) < .09)
            or np.any(np.diff(t) > .62) or not np.all((x >= 443) & (x <= 853) & (y >= 50) & (y <= 199))):
        return None
    angle = _PHASES[:, None] - _RATE * (t-t[-1])
    residual = (649. + 191.*np.cos(angle) - x)**2 + (123. - 58.*np.sin(2.*angle) - y)**2
    loss = residual.mean(axis=1)
    best = int(loss.argmin())
    if loss[best] > 13.**2 or residual[best].max() > 19.**2:
        return None
    phase = (_PHASES[best]+math.pi/2.) % math.tau
    return float((phase % math.pi) / _RATE), 'left' if phase >= math.pi else 'right', math.sqrt(loss[best])


class CarrierTrack:
    """One approach per visible throw counter. A pause, missing head or discontinuity discards the track."""

    def __init__(self):
        self.samples = []
        self.pending = None

    @classmethod
    def for_board(cls, spec):
        if game_lang() != 'cn' or spec.id != 10222 or spec != minigame_spec(10222):
            return None
        params = spec.parsed_params()
        if (params.get('TargetMaxCount') != '20' or params.get('JengaArchiveName') != 'TestDieDieLe_5'
                or params.get('SculptureCreateHeight') != '0.7' or params.get('CameraUpHeight') != '0.35'):
            return None
        return cls()

    def reset(self):
        self.samples.clear()
        self.pending = None

    def observe(self, point, now, interval):
        """Use four recent samples when available. A new point must belong to this uninterrupted flight."""
        self.pending = None
        if point is None or len(point) != 2 or not .1 <= interval <= .56 or not math.isfinite(now):
            self.reset()
            return None
        x, y = point
        t = now - .25 * interval
        if (not 443 <= x <= 853 or not 50 <= y <= 199
                or self.samples and not .09 <= t-self.samples[-1][0] <= .62):
            self.reset()
            return None
        if self.samples and math.dist(self.samples[-1][1:], point) < 3.:
            self.reset()
            return None
        if self.samples and math.dist(self.samples[-1][1:], point) > 370.*(t-self.samples[-1][0]) + 15.:
            self.reset()
            return None
        self.samples = self.samples[-3:] + [(t, x, y)]
        if len(self.samples) < 3 or x > 512:
            return None
        fitted = fit_arc(self.samples)
        if not fitted:
            return None
        crossing, side, error = fitted
        # PL10223 and PL10224: the clearest right approaches missed
        # much more often. Wait for a left turn with a consistent track.
        if side != 'left':
            return None
        # Times are measured on receipt of the frame. The left-handed
        # successes closest to the model put the release about .78s
        # ahead of the crossing, including the fall and input delay.
        delay = crossing - (now-t) - .78
        if not .055 <= delay <= .50:
            return None
        self.pending = side, error
        return delay
