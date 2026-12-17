"""
Where the selected kibo is in star-link mode, from what moves on a still camera.

A kibo is selected (its rate shows) as soon as it is inside the circle of 20 % of the screen around the crosshair
(PetCatchCameraConfig.ScreenCirclePercent), but the card flies along the crosshair ray and only a hit on the body
counts: live 12-17, a flying kibo selected at 87 % hung 140 px above-left of the crosshair, the card flew under it,
the kibo woke and fought, the card was used up. In star-link mode its name plate is hidden or far above a big kibo,
so the body is found by motion instead: kibo always move (walk, hover, flap, breathe), the scene behind a still
camera does not, the HUD and the character are masked.

    frames = [image_0, image_1, image_2]  # a still camera, ~0.15 s apart
    body = kibo_body(frames)
    body.point  # screen (x, y) of the body
"""
from dataclasses import dataclass

import cv2
import numpy as np

# The crosshair, the centre of the screen
CROSSHAIR = (640, 360)
# Areas where motion is not a kibo: the card column, the throw button and the joystick ring, the top bar, the bottom
# bar, the rate text and the card bonus panel beside the reticle, the reticle ring and the mark above it (a kibo
# inside the ring is on the crosshair anyway), the character in front of the camera
MOTION_MASK = (
    (0, 0, 110, 720),
    (990, 380, 1280, 720),
    (0, 0, 1280, 45),
    (0, 650, 1280, 720),
    (555, 290, 645, 342),
    (660, 315, 880, 395),
    (600, 318, 682, 400),
    (625, 272, 655, 302),
    (380, 320, 620, 720),
)
# Grey level change of a moving pixel (blurred frames), and the size of a blob that can be a kibo, px
MOTION_DIFF = 18
MOTION_AREA = 150
# A kibo farther than this from the crosshair is not the selected one (the selection circle is 20 % of the screen)
MOTION_REACH = 320


@dataclass
class KiboBody:
    point: tuple
    area: int
    box: tuple

    def distance(self, point=CROSSHAIR):
        return float(np.hypot(self.point[0] - point[0], self.point[1] - point[1]))

    def __str__(self):
        return f'KiboBody({self.point[0]}, {self.point[1]}, area={self.area})'

    __repr__ = __str__


def motion_mask(frames):
    """
    Returns:
        np.ndarray: uint8 0 / 255, pixels that changed across the frames outside the masked areas
    """
    grey = [cv2.GaussianBlur(cv2.cvtColor(f, cv2.COLOR_RGB2GRAY), (5, 5), 0) for f in frames]
    diff = np.zeros_like(grey[0])
    for a, b in zip(grey, grey[1:]):
        diff = np.maximum(diff, cv2.absdiff(a, b))
    for x1, y1, x2, y2 in MOTION_MASK:
        diff[y1:y2, x1:x2] = 0
    _, moving = cv2.threshold(diff, MOTION_DIFF, 255, cv2.THRESH_BINARY)
    moving = cv2.morphologyEx(moving, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    moving = cv2.morphologyEx(moving, cv2.MORPH_CLOSE, np.ones((9, 9), np.uint8))
    return moving


def kibo_bodies(frames, reach=MOTION_REACH):
    """
    Args:
        frames (list[np.ndarray]): RGB screenshots of a still camera, oldest first, at least 2
        reach (float): px from the crosshair to look in

    Returns:
        list[KiboBody]: Moving blobs that can be a kibo, the likeliest first: big and near the crosshair
    """
    moving = motion_mask(frames)
    n, _, stats, centres = cv2.connectedComponentsWithStats(moving)
    bodies = []
    for i in range(1, n):
        x, y, w, h, area = stats[i].tolist()
        if area < MOTION_AREA:
            continue
        # A blob as wide as the scene is the whole camera moving, not a kibo
        if w > 500 or h > 400:
            continue
        body = KiboBody(point=(int(centres[i][0]), int(centres[i][1])), area=int(area), box=(x, y, x + w, y + h))
        if body.distance() > reach:
            continue
        bodies.append(body)
    bodies.sort(key=lambda b: -b.area / (1. + b.distance() / 150.))
    return bodies


def is_camera_moving(frames, limit=0.25):
    """
    Returns:
        bool: If a large part of the unmasked scene changed: the camera turned, the frames say nothing of a kibo
    """
    moving = motion_mask(frames)
    return float(np.count_nonzero(moving)) / moving.size > limit
