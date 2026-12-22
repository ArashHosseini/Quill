"""Bake MediaPipe facial actions into GNM v4 PCA poses from the two GNM heads."""
import argparse
from pathlib import Path

import numpy as np
from gnm.shape import gnm_numpy
from gnm.shape.conversion.openxr.openxr_to_pca.openxr_to_pca_converter import OpenXRToPCAConverter


def build(head_path, openxr_path):
    pca = gnm_numpy.GNM.from_custom_file(head_path)
    xr = gnm_numpy.GNM.from_custom_file(openxr_path)
    actions = {
        "jawOpen": ["jaw_drop"], "jawForward": ["jaw_thrust"], "jawLeft": ["jaw_sideways_left"],
        "jawRight": ["jaw_sideways_right"], "mouthClose": ["lips_toward"],
        "mouthLeft": ["mouth_left"], "mouthRight": ["mouth_right"],
        "mouthShrugUpper": ["chin_raiser_t"], "mouthShrugLower": ["chin_raiser_b"],
    }
    paired = {"browDown": "brow_lowerer", "browOuterUp": "outer_brow_raiser",
              "eyeBlink": "eyes_closed", "eyeSquint": "lid_tightener", "eyeWide": "upper_lid_raiser",
              "cheekSquint": "cheek_raiser", "noseSneer": "nose_wrinkler", "mouthSmile": "lip_corner_puller",
              "mouthFrown": "lip_corner_depressor", "mouthDimple": "dimpler", "mouthUpperUp": "upper_lip_raiser",
              "mouthLowerDown": "lower_lip_depressor", "mouthPress": "lip_pressor", "mouthStretch": "lip_stretcher"}
    for suffix, side in [("Left","l"), ("Right","r")]:
        for name, target in paired.items():
            actions[name+suffix] = [target+"_"+side]
        for name, target in [("browInnerUp","inner_brow_raiser"), ("cheekPuff","cheek_puff"),
                             ("mouthPucker","lip_pucker")]:
            actions.setdefault(name, []).append(target+"_"+side)
        for half, name in [("b","mouthRollLower"), ("t","mouthRollUpper")]:
            actions.setdefault(name, []).append("lip_suck_"+side+half)
            actions.setdefault("mouthFunnel", []).append("lip_funneler_"+side+half)
    weights = np.zeros((len(actions),xr.expression_dim), np.float32)
    for i, targets in enumerate(actions.values()):
        weights[i, [xr.expression_names.index(name) for name in targets]] = 1
    np.savez_compressed(Path(__file__).with_name("video-mapping.npz"), names=list(actions),
                        poses=OpenXRToPCAConverter(pca,xr)(weights))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("head")
    parser.add_argument("openxr_head")
    args = parser.parse_args()
    build(args.head, args.openxr_head)
