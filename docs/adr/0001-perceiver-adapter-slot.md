# ADR-1: One Perceiver protocol, detector slot documented not coded
**Status:** accepted. **Context:** a two-day build cannot ship and tune YOLO/ByteTrack/RT-DETR, but the design must show where
they go. **Decision:** every source implements `Perceiver.perceive(frame, telemetry, scene_state) -> Observation`. Today: regex text
and a cached OpenRouter VLM. A YOLO+ByteTrack perceiver would fill `Detection.bbox` and `track_hint`, which the resolver already reads.
**Consequences:** no PyTorch/Ultralytics dependency; rules and memory are unchanged when a detector lands.