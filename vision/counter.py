"""Count vehicles crossing a line, on a computer at the council.

    python -m vision.counter clip.mp4 --line 0.1,0.6,0.9,0.6 --model detector.onnx --start 2026-12-01T08:00

Video is read, counted and forgotten. No frame, face or number plate is saved or
sent; the only output is a JSON count per interval, ready for POST /counts.

The detector is pluggable: any YOLO-style ONNX model with COCO classes and output
shape (1, 84, N). The model file is not bundled, because model licences differ
(Ultralytics YOLO models are AGPL-3.0; see docs/VISION.md).
"""

from __future__ import annotations

import argparse
import json
import math
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime, timedelta

# COCO class number -> our road-user type. A matatu usually appears as car or bus.
CLASSES = {0: "pedestrian", 1: "bicycle", 2: "car", 3: "motorcycle", 5: "bus", 7: "truck"}


@dataclass(frozen=True)
class Detection:
    kind: str
    x: float  # centre, as a share of the frame width
    y: float
    score: float = 1.0


@dataclass
class Track:
    x: float
    y: float
    votes: Counter = field(default_factory=Counter)
    missed: int = 0
    counted: bool = False


def _side(line: tuple[float, float, float, float], x: float, y: float) -> float:
    x1, y1, x2, y2 = line
    return (x2 - x1) * (y - y1) - (y2 - y1) * (x - x1)


def crosses(line: tuple[float, float, float, float], ax: float, ay: float, bx: float, by: float) -> bool:
    """Does the step a->b cross the drawn segment (not its endless extension)?"""
    if (_side(line, ax, ay) > 0) == (_side(line, bx, by) > 0):
        return False
    path = (ax, ay, bx, by)
    return (_side(path, line[0], line[1]) > 0) != (_side(path, line[2], line[3]) > 0)


class LineCounter:
    """Nearest-neighbour tracking. Each tracked object is counted at most once."""

    def __init__(self, line: tuple[float, float, float, float], max_step: float = 0.08, patience: int = 5):
        self.line, self.max_step, self.patience = line, max_step, patience
        self.tracks: list[Track] = []

    def update(self, detections: Iterable[Detection]) -> Counter:
        found, crossed = list(detections), Counter()
        pairs = sorted((math.hypot(t.x - d.x, t.y - d.y), i, j)
                       for i, t in enumerate(self.tracks) for j, d in enumerate(found))
        used_tracks, used = set(), set()
        for distance, i, j in pairs:
            if distance > self.max_step * (1 + self.tracks[i].missed):
                continue
            if i in used_tracks or j in used:
                continue
            used_tracks.add(i)
            used.add(j)
            track, d = self.tracks[i], found[j]
            track.votes[d.kind] += d.score
            if not track.counted and crosses(self.line, track.x, track.y, d.x, d.y):
                track.counted = True
                crossed[track.votes.most_common(1)[0][0]] += 1
            track.x, track.y, track.missed = d.x, d.y, 0
        for i, track in enumerate(self.tracks):
            if i not in used_tracks:
                track.missed += 1
        self.tracks = [t for t in self.tracks if t.missed <= self.patience]
        self.tracks += [Track(d.x, d.y, Counter({d.kind: d.score})) for j, d in enumerate(found) if j not in used]
        return crossed


class OnnxDetector:
    """YOLO-style ONNX model through OpenCV; needs `pip install -r requirements-vision.txt`."""

    def __init__(self, path: str, size: int = 640, threshold: float = 0.35):
        import cv2

        self.cv2, self.size, self.threshold = cv2, size, threshold
        self.net = cv2.dnn.readNetFromONNX(path)

    def __call__(self, frame) -> list[Detection]:
        height, width = frame.shape[:2]
        scale = self.size / max(height, width)
        canvas = self.cv2.copyMakeBorder(
            self.cv2.resize(frame, (round(width * scale), round(height * scale))),
            0, self.size - round(height * scale), 0, self.size - round(width * scale),
            self.cv2.BORDER_CONSTANT, value=(114, 114, 114))
        self.net.setInput(self.cv2.dnn.blobFromImage(canvas, 1 / 255, swapRB=True))
        output = self.net.forward()
        if output.ndim != 3 or output.shape[1] != 84:
            raise SystemExit(f"This model gives output {output.shape}; (1, 84, N) is needed.")
        boxes, scores, kinds = [], [], []
        for row in output[0].T:
            best = int(row[4:].argmax())
            if best in CLASSES and row[4 + best] >= self.threshold:
                x, y, w, h = (float(v) / scale for v in row[:4])
                boxes.append([x - w / 2, y - h / 2, w, h])
                scores.append(float(row[4 + best]))
                kinds.append(best)
        keep = self.cv2.dnn.NMSBoxesBatched(boxes, scores, kinds, self.threshold, 0.5) if boxes else []
        return [Detection(CLASSES[kinds[i]], (boxes[i][0] + boxes[i][2] / 2) / width,
                          (boxes[i][1] + boxes[i][3] / 2) / height, scores[i]) for i in keep]


def count_video(path: str, detector, line, start: datetime, minutes: int, fps_target: float = 10):
    import cv2

    video = cv2.VideoCapture(path)
    if not video.isOpened():
        raise SystemExit(f"Cannot open {path}")
    fps = video.get(cv2.CAP_PROP_FPS) or 25
    stride = max(1, round(fps / fps_target))
    counter, total, slot, frame_no = LineCounter(line), Counter(), 0, 0
    span = minutes * 60

    def result(seconds: float) -> dict:
        return {"started_at": (start + timedelta(seconds=slot * span)).isoformat(),
                "minutes": round(seconds / 60, 3), "counts": dict(total)}

    while video.grab():
        second = frame_no / fps
        if int(second // span) > slot:
            yield result(span)
            total, slot = Counter(), int(second // span)
        if frame_no % stride == 0:
            ok, frame = video.retrieve()
            if ok:
                total += counter.update(detector(frame))
        frame_no += 1
    if frame_no:
        yield result(frame_no / fps - slot * span)


def main() -> None:
    parser = argparse.ArgumentParser(description="Count road users crossing a line in a video")
    parser.add_argument("video")
    parser.add_argument("--model", required=True)
    parser.add_argument("--line", required=True, help="x1,y1,x2,y2 as shares of the frame, 0 to 1")
    parser.add_argument("--start", required=True, type=datetime.fromisoformat, help="when the clip begins")
    parser.add_argument("--minutes", type=int, default=15)
    args = parser.parse_args()
    line = tuple(float(v) for v in args.line.split(","))
    if len(line) != 4 or not all(0 <= v <= 1 for v in line) or args.minutes < 1:
        parser.error("--line needs four numbers from 0 to 1, and --minutes at least 1")
    for row in count_video(args.video, OnnxDetector(args.model), line, args.start, args.minutes):
        print(json.dumps(row))


if __name__ == "__main__":
    main()
