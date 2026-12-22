"""Register the scan's facial features to the neutral GNM surface."""
import numpy as np
from scipy.interpolate import RBFInterpolator
from gnm.shape import gnm_landmarks


def scan_coordinates(materials):
    """Map the neutral chart to the Tojek UV set once, before posing.

    Columns are center-relative horizontal distance and row in pixels. The
    landmark chart is 750 square. Both Tojek textures are 1024 square with the
    forehead at the bottom. Mirrored anchors keep the original skin asymmetry.
    """
    anchors = [
        #  Infinite     Tojek
        (  0,  65,      0, 848),
        (  0, 152,      0, 754),
        (100, 145,    202, 754),
        ( 20, 198,     43, 688),
        ( 57, 190,    120, 701),
        ( 96, 207,    185, 685),
        ( 35, 222,     70, 635),
        ( 59, 223,    123, 635),
        ( 82, 224,    187, 636),
        (  0, 248,      0, 605),
        ( 80, 267,    163, 570),
        (  0, 294,      0, 532),
        ( 29, 307,     80, 512),
        (  0, 316,      0, 492),
        (  0, 352,      0, 426),
        ( 43, 352,     90, 426),
        (150, 280,    284, 555),
        (128, 370,    242, 395),
        (  0, 412,      0, 292),
        ( 75, 427,    146, 263),
        (  0, 490,      0, 197),
    ]
    points = []
    for row in anchors:
        for side in (-1,1) if row[0] else (1,):
            point = np.array(row, dtype=float)
            point[::2] *= side
            point[::2] += [375,512]
            points.append(point)
    points = np.array(points)
    fit = RBFInterpolator(points[:,:2]/750, points[:,2:]/1024, smoothing=1.e-5)
    coords = np.zeros((len(materials),2),dtype='f4')
    skin = materials[:,2] > 0
    coords[skin] = fit(materials[skin,:2])
    return coords


def material_coordinates(model):
    rest = model.template_vertex_positions
    landmarks = gnm_landmarks.load_landmarks(gnm_landmarks.GNMLandmarksType.HEAD_SPARSE_68)
    face = (rest[landmarks.indices] * landmarks.weights[:, :, None]).sum(1)

    # Homologous features measured on a 750-square reference of the scan atlas.
    # An unwrapped cylinder avoids projecting a frontal photograph onto the ears.
    def cylinder(xyz):
        x, y, z = np.asarray(xyz).T
        return np.column_stack((.105 * np.arctan2(x, z-.010), y))

    jaw = [(226,278),(227,307),(232,337),(242,365),(256,394),(277,417),(303,437),
           (337,449),(374,455),(409,449),(445,437),(474,417),(494,394),(507,365),
           (517,337),(523,307),(524,278)]
    brow = [(278,209),(294,196),(314,190),(337,193),(354,198),
            (392,198),(411,192),(435,190),(453,194),(468,205)]
    nose = [(373,226),(373,248),(373,271),(374,294),(346,306),(358,312),
            (374,316),(389,312),(402,305)]
    eyes = [(293,224),(307,216),(326,216),(341,222),(325,230),(306,230),
            (406,222),(418,216),(437,216),(450,224),(437,230),(419,230)]
    lips = [(332,352),(346,343),(362,340),(374,342),(386,340),(402,344),(417,352),
            (402,359),(388,362),(374,364),(359,362),(345,359)]
    # Inner lip anchors keep the vermilion attached as the mouth opens.
    inner = [(335,352),(352,350),(374,350),(395,350),(414,352),
             (395,354),(374,355),(352,354)]
    source = list(cylinder(face))
    atlas = jaw+brow+nose+eyes+lips+inner
    for theta, y, u, v in [
        (0,.406,375,12),(0,.369,375,92),(0,.345,375,153),(0,.159,375,523),
        (0,.116,375,609),(0,.069,375,648),
        (.75,.362,480,112),(1.2,.328,520,180),(1.45,.296,560,233),
        (1.49,.272,568,274),(1.50,.245,560,324),(1.45,.17,530,501),
        (1.45,.096,600,632),(2.20,.34,645,147),(2.25,.25,660,326),
        (2.20,.18,654,468),(3.14,.32,737,194),(3.14,.23,737,365),
        (3.14,.13,737,553),(2.6,.395,645,28),
    ]:
        source.append((.105*theta,y))
        atlas.append((u,v))
        if theta:
            source.append((-.105*theta,y))
            atlas.append((750-u,v))
    warp = RBFInterpolator(np.array(source)*10, np.array(atlas)/750, smoothing=.000025)
    cyl = cylinder(rest)
    uv = warp(10*cyl)
    # Fade into continuous skin at the scalp pole and posterior seam.
    weight = np.clip((3.03-np.abs(cyl[:,0])/.105)/.52,0,1)*np.clip((.403-rest[:,1])/.018,0,1)
    skin = np.zeros(model.num_vertices, np.float32)
    ids = model.vertex_group_indices("skin_exterior")
    skin[ids] = weight[ids]
    eye = np.zeros_like(skin)
    for side, sign in [("left_eye",1),("right_eye",-1)]:
        idx = model.vertex_group_indices(side)
        joint = model.joint_names.index(side)
        uv[idx] = (rest[idx,:2]-model.template_joint_positions[joint,:2])/.006
        eye[idx] = sign
    return np.column_stack((uv, skin, eye)).astype("f4")
