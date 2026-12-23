# Counting traffic from cameras

`vision/counter.py` counts road users crossing a line you draw. It runs on a
computer at the council. Only counts leave it.

```bash
pip install -r requirements-vision.txt
python -m vision.counter clip.mp4 --model detector.onnx \
    --line 0.1,0.6,0.9,0.6 --start 2026-12-01T08:00 --minutes 15
```

Each printed line becomes a `POST /api/v1/authorities/{slug}/counts` once you add
`site_id`, `camera` and `method`.

**Bring your own model.** Any ONNX detector with COCO classes and output shape
`(1, 84, N)`. None is bundled. Ultralytics YOLO models are AGPL-3.0, which
affects how a service using them may be distributed; take advice or buy their
licence.

**Accuracy is not known yet.** Tracking and counting are tested with synthetic
movement, not East African video. COCO has no class for a matatu or a boda-boda
with passengers. Before using counts, compare at least two hours, day and night,
with a person counting the same clip, and record the error.

It is not for enforcement. It does not read plates or measure speed.
