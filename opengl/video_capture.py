"""Track one visible face and bake a timed GNM controller take from a local video."""
import argparse
from pathlib import Path

import cv2
import mediapipe as mp
import numpy as np
from mediapipe.tasks.python import BaseOptions, vision
from scipy.spatial.transform import Rotation

HERE = Path(__file__).resolve().parent


def eye_directions(weights):
    directions = []
    for side, sign in (("Left",1), ("Right",-1)):
        yaw = np.deg2rad(32*sign*(weights["eyeLookOut"+side]-weights["eyeLookIn"+side]))
        pitch = np.deg2rad(24*(weights["eyeLookUp"+side]-weights["eyeLookDown"+side]))
        directions.append([np.sin(yaw)*np.cos(pitch), np.sin(pitch), np.cos(yaw)*np.cos(pitch)])
    return directions


def track(path, output):
    with np.load(HERE / "motion/video-mapping.npz", allow_pickle=False) as mapping:
        names, poses = mapping["names"].tolist(), mapping["poses"]
    options = vision.FaceLandmarkerOptions(
        base_options=BaseOptions(model_asset_buffer=(HERE.parent/"models/face_landmarker.task").read_bytes()),
        running_mode=vision.RunningMode.VIDEO, num_faces=1,
        output_face_blendshapes=True, output_facial_transformation_matrixes=True)
    capture = cv2.VideoCapture(str(path))
    if not capture.isOpened():
        raise ValueError("The video could not be opened.")
    time, expression, head, translation, gaze, tracked = [], [], [], [], [], []
    origin = previous_pts = None
    clock_start = None
    try:
        fps = capture.get(cv2.CAP_PROP_FPS)
        step_ms = 1000/fps if np.isfinite(fps) and fps > 0 else 1000/30
        frame_count = int(capture.get(cv2.CAP_PROP_FRAME_COUNT))
        with vision.FaceLandmarker.create_from_options(options) as detector:
            while True:
                ok, frame = capture.read()
                if not ok:
                    break
                pts = capture.get(cv2.CAP_PROP_POS_MSEC)
                if clock_start is None:
                    clock_start = pts if np.isfinite(pts) else 0
                pts -= clock_start
                if not np.isfinite(pts) or (previous_pts is not None and pts <= previous_pts):
                    pts = 0 if previous_pts is None else previous_pts + step_ms
                timestamp = max(round(pts), round(time[-1]*1000)+1 if time else 0)
                previous_pts = pts
                if max(frame.shape[:2]) > 1280:
                    scale = 1280/max(frame.shape[:2])
                    frame = cv2.resize(frame, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
                rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                result = detector.detect_for_video(mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb), timestamp)
                seen = bool(result.face_blendshapes and result.facial_transformation_matrixes)
                if seen:
                    weights = {c.category_name: c.score for c in result.face_blendshapes[0]}
                    transform = result.facial_transformation_matrixes[0]
                    if origin is None:
                        origin = transform[:3,3].copy()
                    expression.append(np.asarray([weights[n] for n in names], dtype="f4") @ poses)
                    head.append(Rotation.from_matrix(transform[:3,:3]).as_rotvec())
                    translation.append((transform[:3,3]-origin)*.01)
                    gaze.append(eye_directions(weights))
                else:
                    # Preserve the source clock through cuts and occlusions.
                    expression.append(expression[-1] if expression else np.zeros(poses.shape[1]))
                    head.append(head[-1] if head else np.zeros(3))
                    translation.append(translation[-1] if translation else np.zeros(3))
                    gaze.append(gaze[-1] if gaze else [[0,0,1],[0,0,1]])
                tracked.append(seen)
                time.append(timestamp*.001)
                if len(time) == 1 or len(time)%10 == 0:
                    print(len(time), frame_count, flush=True)
    finally:
        capture.release()
    if sum(tracked) < 2:
        raise ValueError("Fewer than two frames contained a trackable face. Choose a clip with a clear face.")
    period = float(np.median(np.diff(time))) if len(time) > 1 else step_ms*.001
    np.savez_compressed(output, time=np.asarray(time, dtype="f8"), expression=np.asarray(expression, dtype="f4"),
                        head=np.asarray(head, dtype="f4"), translation=np.asarray(translation, dtype="f4"),
                        gaze=np.asarray(gaze, dtype="f4"), tracked=tracked, duration=time[-1]+period,
                        source=Path(path).name)
    print(len(time), len(time), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("video", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    try:
        track(args.video, args.output)
    except Exception as error:
        parser.exit(1, f"{error}\n")
