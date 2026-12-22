"""Offline smoke test for the source distribution. No GUI or SDK required."""
from hashlib import sha256
from pathlib import Path
import sys

import numpy as np

ROOT = Path(__file__).resolve().parents[1]


def verify_assets():
    for line in (ROOT/"ASSETS.sha256").read_text().splitlines():
        digest, name = line.split("  ",1)
        path = ROOT/name
        if not path.resolve().is_relative_to(ROOT) or sha256(path.read_bytes()).hexdigest()!=digest:
            raise ValueError(f"Missing or changed release asset: {name}")


def check():
    from viewer import gnm_numpy
    from check_emotions import verify_cycle
    from performance import MotionTake
    from expression_rig import ExpressionRig
    from types import SimpleNamespace
    from coarticulation import trajectory
    from face_material import MAPS
    from companion_showcase import SHOTS
    from PIL import Image
    if not Path(gnm_numpy.__file__).resolve().is_relative_to(ROOT/"opengl/gnm"):
        raise RuntimeError("The included GNM runtime is being shadowed by another installation.")
    verify_assets()
    model = gnm_numpy.GNM.from_custom_file(ROOT/"models/v4_0/gnm_head.npz")
    assert (model.identity_dim, model.expression_dim)==(253,383)
    rig = ExpressionRig(model)
    view = SimpleNamespace(model=model,rig=rig,translation=np.zeros(3,"f4"),identity=np.zeros(model.identity_dim,"f4"),
                           expression=np.zeros(model.expression_dim,"f4"),
                           rotations=np.zeros((len(model.joint_names),3),"f4"))
    from eye_aim import EyeAim
    view.eye_aim = EyeAim(model)
    verify_cycle(view)
    take = MotionTake(ROOT/"takes/GNM-sample-01.npz")
    assert len(take.time)==100 and take.tracked.any()
    frames = trajectory(dict(duration=.5,phones=[(0,"m"),(.12,"i:"),(.35,"_:")]))
    assert np.isfinite(frames).all() and frames[:,13].max()==1
    for _,path,_ in MAPS:
        with Image.open(ROOT/"opengl/materials"/path) as image:
            image.verify()
    cards = {name for _,kind,name,_ in SHOTS if kind=="Review"}-{"Chosen light"}
    for name in cards | {"Studio","Window","Warm"}:
        with Image.open(ROOT/"examples"/f"Portrait-{name}.png") as image:
            image.verify()
    print("Verified release assets, bundled GNM runtime, motion, speech and showcase cards.")


if __name__=="__main__":
    if not __debug__:
        sys.exit("Run the release check without Python optimization.")
    check()
