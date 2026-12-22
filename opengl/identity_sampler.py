"""Sample the loaded GNM head basis while protecting the demo's contact poses."""
import numpy as np
from gnm.shape import gnm_landmarks


class IdentitySampler:
    def __init__(self, model, rng=None):
        self.rng = rng if rng is not None else np.random.default_rng()
        # The leading head components describe broad changes to the face. Keep
        # fine detail, independent eyeball changes and dental offsets smaller.
        scales = []
        for name in model.identity_names:
            group, index = name.rsplit('_', 1)
            if group == 'head':
                scales.append(1.0 if int(index) < 20 else .60)
            else:
                scales.append(.45 if group == 'eyes' else .28)
        self.scales = np.array(scales)

        # Project the identity basis onto the rig's 68 landmarks once. The
        # checks below then cost a small matrix multiply, with no GPU readback.
        lm = gnm_landmarks.load_landmarks(gnm_landmarks.GNMLandmarksType.HEAD_SPARSE_68)
        deltas = np.einsum('ijkl,jk->ijl', model.vertex_identity_basis[:,lm.indices], lm.weights)
        self.basis_mm = (1000*deltas).reshape(model.identity_dim, -1)

    def sample(self, current):
        weights = self.rng.normal(size=(64,len(current))).clip(-2.2,2.2)*self.scales
        offsets = (weights @ self.basis_mm).reshape(len(weights),68,3)
        # Bound changes in opposing inner lip and lid heights relative to the
        # authored face, and limit overall shape excursions. Units are mm.
        lips = offsets[:,[61,62,63],1] - offsets[:,[67,66,65],1]
        lids = offsets[:,[37,38,43,44],1] - offsets[:,[41,40,47,46],1]
        rms = np.sqrt(np.mean(np.sum(offsets**2,axis=2),axis=1))
        scale = np.maximum.reduce([np.ones(len(weights)),rms/6.,
                                   np.abs(lips).max(axis=1)/.4,
                                   np.abs(lids).max(axis=1)/.65])
        # Prefer an unscaled sample with a visibly different shape. If all
        # candidates exceed a limit, use a proportionally reduced sample.
        previous = (current @ self.basis_mm).reshape(68,3)
        change = offsets/scale[:,None,None] - previous
        change -= change.mean(axis=1,keepdims=True)
        distance = np.sqrt(np.mean(np.sum(change**2,axis=2),axis=1))
        eligible = np.flatnonzero((scale==1) & (distance>=2.))
        i = eligible[0] if len(eligible) else distance.argmax()
        return np.round(weights[i]/scale[i],3).astype('f4')
