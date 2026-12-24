from vision.counter import Detection, LineCounter, crosses

LINE = (0.0, 0.5, 1.0, 0.5)


def drive(counter, xs, kind="motorcycle", down=True, steps=20):
    total = {}
    for i in range(steps):
        y = (i + 0.5) / steps
        for k, n in counter.update([Detection(kind, x, y if down else 1 - y) for x in xs]).items():
            total[k] = total.get(k, 0) + n
    return total


def test_each_vehicle_is_counted_once_in_both_directions():
    assert drive(LineCounter(LINE), [0.2, 0.5, 0.8]) == {"motorcycle": 3}
    assert drive(LineCounter(LINE), [0.4], "car", down=False) == {"car": 1}


def test_parked_and_shaking_objects():
    counter = LineCounter(LINE)
    assert sum(sum(counter.update([Detection("car", 0.5, 0.2)]).values()) for _ in range(50)) == 0
    # Stopped on the line with a jittering box: one count at most, not one per wobble.
    wobble = sum(sum(counter.update([Detection("bus", 0.9, 0.49 + 0.02 * (i % 2))]).values()) for i in range(50))
    assert wobble == 1


def test_a_missed_frame_does_not_lose_the_vehicle():
    counter, total = LineCounter(LINE), 0
    for i in range(20):
        seen = [] if i in (9, 10) else [Detection("truck", 0.5, (i + 0.5) / 20)]
        total += sum(counter.update(seen).values())
    assert total == 1


def test_the_class_is_decided_by_all_frames():
    counter, total = LineCounter(LINE), {}
    for i in range(20):
        total |= counter.update([Detection("truck" if i == 9 else "bus", 0.5, (i + 0.5) / 20)])
    assert total == {"bus": 1}


def test_only_the_drawn_segment_counts():
    short = (0.0, 0.5, 0.3, 0.5)
    assert crosses(short, 0.2, 0.4, 0.2, 0.6)
    assert not crosses(short, 0.8, 0.4, 0.8, 0.6)


def test_counts_from_a_real_video_file(tmp_path):
    """Two vehicles cross in the first minute of footage, one in the second."""
    from datetime import datetime

    import pytest

    cv2 = pytest.importorskip("cv2")
    import numpy as np

    from vision.counter import count_video

    path, fps = str(tmp_path / "clip.avi"), 5
    video = cv2.VideoWriter(path, cv2.VideoWriter_fourcc(*"MJPG"), fps, (320, 240))
    assert video.isOpened()
    starts = [(80, 5), (220, 30), (150, 80)]  # column, second it enters
    for n in range(120 * fps):
        frame = np.zeros((240, 320, 3), np.uint8)
        for x, second in starts:
            y = int((n / fps - second) * 24)
            if 0 <= y < 240:
                cv2.rectangle(frame, (x - 12, y - 8), (x + 12, y + 8), (255, 255, 255), -1)
        video.write(frame)
    video.release()

    def bright_blobs(frame):
        mask = (frame[:, :, 0] > 128).astype(np.uint8)
        _, _, _, centres = cv2.connectedComponentsWithStats(mask)
        return [Detection("car", cx / 320, cy / 240) for cx, cy in centres[1:]]

    rows = list(count_video(path, bright_blobs, LINE, datetime(2026, 12, 1, 8), 1))
    assert [r["counts"] for r in rows] == [{"car": 2}, {"car": 1}]
    assert [r["started_at"] for r in rows] == ["2026-12-01T08:00:00", "2026-12-01T08:01:00"]
