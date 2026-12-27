"""
What a herding round saw and did, look by look, kept when it was lost.

The log has the orders only. Whether a Dulu was read at a wrong place, ran another way than expected or a fence held
her up is told by all markers of a look beside where the herd was taken to be, and by the pictures.
"""
import csv
import time
from threading import Thread

import cv2
from alasio.logger import logger

from module.base.frames import debug_frames, log_folder, save_sheet
from module.base.private import PrivateSheet, privacy_mask

# Looks from one picture to the next, .37 s each, and the pictures side by side on a sheet
EVERY = 4
CELL = (640, 360)
SHEET = 16
COLUMNS = ('seconds', 'age', 'x', 'z', 'cone', 'view', 'turning', 'left', 'count', 'stick', 'target', 'herd', 'markers')


class Film(PrivateSheet):
    """
    Whole small pictures of a round, each masked and packed before it is kept: 60 kB instead of 700
    """
    COLUMNS = 4

    def __init__(self, packed=()):
        super().__init__()
        self.packed = list(packed)

    def add(self, image, label):
        small = cv2.resize(privacy_mask(image), CELL, interpolation=cv2.INTER_AREA)
        # Beside the strip of the UID
        cv2.putText(small, label, (130, CELL[1] - 8), cv2.FONT_HERSHEY_SIMPLEX, .6, (255, 255, 0), 2)
        done, data = cv2.imencode('.jpg', cv2.cvtColor(small, cv2.COLOR_RGB2BGR), [cv2.IMWRITE_JPEG_QUALITY, 85])
        if done:
            self.packed.append(data)

    def sheets(self):
        """
        Yields:
            Film: SHEET pictures each
        """
        for first in range(0, len(self.packed), SHEET):
            part = Film(self.packed[first:first + SHEET])
            part.cells = [cv2.cvtColor(cv2.imdecode(data, cv2.IMREAD_COLOR), cv2.COLOR_BGR2RGB) for data in part.packed]
            yield part


class HerdRecord:
    def __init__(self, spec):
        self.spec = spec
        self.rows = []
        # Every EVERY-th look, in memory until the round is over
        self.film = Film()
        # The last read of the look going on: (cone, view, turning, markers)
        self.read = None
        self.writer = None

    def note(self, cone, view, turning, markers):
        self.read = cone, view, turning, markers

    def look(self, game):
        """
        Args:
            game (HerdRound): After its order for this look was given
        """
        if self.read is None:
            return
        (cone, view, turning, markers), self.read = self.read, None
        seconds = game.now - game.begun
        stick = game.sent[-1][1] if game.sent else None
        self.rows.append((
            f'{seconds:.2f}', f'{game.looks[-1][1]:.2f}', f'{game.here[0]:.2f}', f'{game.here[1]:.2f}',
            '' if cone is None else f'{cone:.0f}', f'{view % 360:.0f}', int(turning), f'{game.left:.0f}', game.count,
            '' if stick is None else f'{stick:.0f}',
            next((n for n, d in enumerate(game.herd) if d is game.target), ''),
            ' '.join(f'{d.position[0]:.1f}/{d.position[1]:.1f}/{d.missed:.1f}' for d in game.herd),
            ' '.join(f'{m.distance}m/{m.x:.0f}/{m.y:.0f}/{m.side}' for m in markers)))
        if debug_frames() and len(self.rows) % EVERY == 1:
            self.film.add(game.ui.device.image, f'{seconds:.1f}s {game.here[0]:.1f} {game.here[1]:.1f}')

    def lost(self):
        """Write it all, log/minigames/<time>_T26_pl<id>_lost.csv for everybody, the pictures for a developer"""
        if not self.rows:
            return
        path = log_folder('minigames') / f'{time.strftime("%Y%m%d_%H%M%S")}_T26_pl{self.spec.id}_lost.csv'
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            with open(path, 'w', encoding='utf-8', newline='') as f:
                csv.writer(f).writerows([COLUMNS, *self.rows])
        except OSError as e:
            logger.warning(f'Round not kept: {e}')
            return
        logger.info(f'T26 pl={self.spec.id}: {len(self.rows)} looks of the lost round kept in {path.name}')
        if self.film.packed:
            # Three seconds a sheet, ten sheets: beside what comes next
            self.writer = Thread(target=self.write_film, daemon=True)
            self.writer.start()

    def write_film(self):
        for number, sheet in enumerate(self.film.sheets(), 1):
            save_sheet(sheet, 'minigames', f'T26_pl{self.spec.id}_lost_{number:02d}', keep=1000)
