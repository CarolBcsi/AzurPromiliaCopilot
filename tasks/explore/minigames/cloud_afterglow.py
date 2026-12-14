"""PL20403, first two waves: the horn search while the sun leaves the straw, and stars that are no cloud's own."""
import cv2
import numpy as np

from tasks.explore.minigames.cloud_sunlit import _BOTTOM, _TOP, _stars, sunlit_flock


def fading_field(image):
    """Straw in the light between daylight and dusk: neither sunlit nor green.

    21:27: the first wave began on straw (169,141,78). Within eight seconds the
    middle colour of the lower view was (128,107,74), then (96,82,64) to
    (111,89,56) through the second wave: too dim for the daylight sign, and
    redder than green where dusk is greener than red. The horn search stopped
    there after one tap while five clouds walked in. Dimmest, under smoke and a
    storm, it was (90,82,68).
    """
    if getattr(image, 'shape', None) != (720, 1280, 3):
        return False
    red, green, blue = (int(v) for v in np.median(image[284:539:4, 100:1180:4].reshape(-1, 3), axis=0))
    return red >= 80 and red - green >= 6 and green - blue >= 10


def _hosts(star, animal):
    """On or just above the upper fleece, as in daylight, and large enough to be this animal's own."""
    sx, sy, sw, sh = star
    x, y, w, h = animal.box
    # On this rail a star grows with its cloud: .42–.84 of the body's half height
    # on 21 views of four counted clouds. A hay bale's top behind the leading
    # cloud was .16–.24 of it, and the star of a cloud standing behind the
    # largest one .26–.37.
    return (max(sw, sh) >= .4 * animal.size
            and x - 8 - .2 * w <= sx <= x + w + 8 + .2 * w and y - 30 - sh <= sy <= y + .45 * h)


class Afterglow:
    """`sunlit_flock` for those waves, with every star given to the cloud that earned it or to none."""

    def __init__(self):
        # Star-like marks followed over the screenshots: [x, y, sightings, scenery, misses, dx, dy].
        self.marks = []
        self.sunlit = False

    def light(self, image, sunny):
        """Whether the search goes on beside the older one: fading straw that was sunlit earlier in this run.

        A run played in this light from its first wave is left to the older search, as it was.
        """
        self.sunlit = self.sunlit or bool(sunny)
        return self.sunlit and not sunny and fading_field(image)

    def find(self, image):
        clouds, bodies = sunlit_flock(image)
        if getattr(image, 'shape', None) != (720, 1280, 3):
            return clouds, bodies
        view = image[_TOP:_BOTTOM]
        stars = [(x, y + _TOP, w, h) for x, y, w, h in _stars(view, *cv2.split(view))]
        animals = list(clouds) + list(bodies)
        # 21:27: the top of a hay bale read as a star on eleven screenshots, the
        # first seven with nothing near it. The leading cloud of the second group
        # then walked in front of it and was taken for counted on each of the
        # three screenshots that showed its coil in daylight. A real star first
        # appears on the animal that was tapped; a mark seen twice with no animal
        # under it belongs to the pasture and moves on with it at its own pace.
        real, seen = [], set()
        for star in stars:
            hosted = any(_hosts(star, animal) for animal in animals)
            near = []
            for index, (x, y, sightings, _, misses, dx, dy) in enumerate(self.marks):
                steps = misses + 1
                reach = 12 + 8 * misses if sightings > 1 else 32
                if (index not in seen and abs(star[0] - x - dx * steps) <= reach
                        and abs(star[1] - y - dy * steps) <= 8):
                    near.append((abs(star[0] - x - dx * steps), index))
            if near:
                index = min(near)[1]
                mark = self.marks[index]
                steps = mark[4] + 1
                if mark[2] == 1 and mark[3] is None:
                    mark[3] = not hosted
                mark[5:] = (star[0] - mark[0]) / steps, (star[1] - mark[1]) / steps
                mark[:3] = star[0], star[1], mark[2] + 1
                mark[4] = 0
            else:
                index = len(self.marks)
                mark = [star[0], star[1], 1, None if not hosted else False, 0, 0., 0.]
                self.marks.append(mark)
            seen.add(index)
            if not mark[3]:
                real.append(star)
        for index, mark in enumerate(self.marks):
            if index not in seen:
                mark[4] += 1
        self.marks = [mark for mark in self.marks
                      if mark[4] <= 6 and -40 <= mark[0] + mark[5] * mark[4] <= 1320]

        def marked(animal):
            return animal._replace(counted=any(_hosts(star, animal) for star in real))

        return [marked(cloud) for cloud in clouds], [marked(body) for body in bodies]
