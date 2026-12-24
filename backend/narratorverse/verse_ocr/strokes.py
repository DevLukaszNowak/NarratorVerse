import cv2
import numpy as np

BLOCK = 24
STILL, MOVED = 22, 30
KEPT = .85


class Strokes:
    """Pixels of a line that stayed in place, so scenery moving behind the letters does not count."""

    def __init__(self, box, image):
        self.box, self.gray = box, crop(image, box)
        self.mask = None

    def compare(self, image, left=None, right=None):
        gray = crop(image, self.box)
        if gray.shape != self.gray.shape or gray.size == 0:
            return 0.
        change = cv2.absdiff(gray, self.gray)
        if self.mask is None:
            edges = cv2.absdiff(self.gray, cv2.blur(self.gray, (9, 9))) > 18
            mask = edges & (change < STILL)
            if edges.sum() < 24 or mask.sum() < .45 * edges.sum() or self._blocks(mask, edges) < .3:
                return 0.
            self.mask = mask
        start = 0 if left is None else max(0, int(left - self.box[0]))
        end = gray.shape[1] if right is None else max(start + 1, int(right - self.box[0]))
        return self._blocks((self.mask & (change < MOVED))[:, start:end], self.mask[:, start:end])

    @staticmethod
    def _blocks(kept, wanted):
        if not wanted.size:
            return 0.
        starts = np.arange(0, wanted.shape[1], BLOCK)
        total = np.add.reduceat(wanted.sum(0), starts)
        share = np.add.reduceat(kept.sum(0), starts)
        used = total >= 10
        return float((share[used] / total[used]).min()) if used.any() else 0.


def crop(image, box):
    height, width = image.shape[:2]
    x0, y0, x1, y1 = box
    part = image[max(0, int(y0)):min(height, int(y1) + 1), max(0, int(x0)):min(width, int(x1) + 1)]
    return cv2.cvtColor(part, cv2.COLOR_RGB2GRAY) if part.size else np.zeros((0, 0), np.uint8)
