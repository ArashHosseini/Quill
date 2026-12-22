# Motion and speech

The 37 reactions, gaze choreography, attention logic, blink timing and breathing are authored for this project. Small variations in the eyebrows, lips, eyes and neck come from smooth procedural oscillators applied to the GNM expression basis. They use no recorded actor curves.

The included [sample take](../../takes/GNM-sample-01.npz) is a new controller fit of [Google GNM Team synthetic video set 01, clip 01](https://github.com/google/GNM/blob/90ba15b0d4ab97c32414a363463f66e8e9215b18/gnm/prediction/fitter/sample_data/video/set_01/clip_01.mp4). Google LLC licenses the [source samples](https://github.com/google/GNM/blob/90ba15b0d4ab97c32414a363463f66e8e9215b18/gnm/prediction/fitter/sample_data/README.md) under Apache 2.0. The video itself is external. To reproduce the fit, run the following command using a local copy of that clip.

```bash
python opengl/video_capture.py /path/to/clip_01.mp4 /tmp/fit.npz
```

[video-mapping.npz](video-mapping.npz) maps facial actions to GNM v4 coefficients. [build_video_mapping.py](build_video_mapping.py) calculates this transformation using the [Google GNM v4](https://huggingface.co/google/gnm-v4) PCA and OpenXR heads and the included Google converter. Both inputs are Apache 2.0. The mapping contains no recorded performance.

```bash
PYTHONPATH=opengl python opengl/motion/build_video_mapping.py models/v4_0/gnm_head.npz /path/to/openxr_head.npz
```

The optional English speech modules consume phoneme timestamps. Independent lip, jaw and tongue gestures overlap before and after each phoneme. Closure envelopes impose bilabial, dental and lip-to-teeth targets. These hand-authored targets are estimates, without training data or learned speech weights. The optional eSpeak NG synthesizer supplies timing and audio separately. See [third-party notices](../../THIRD_PARTY_NOTICES.md).

User imports are local. Only share video, voice, performance data and rendered likenesses you have permission to publish.
