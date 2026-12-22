"""Regression checks for speech marks and their geometry on the shipped head."""
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
import wave

import numpy as np
from gnm.shape import gnm_numpy
from expression_rig import ExpressionRig
from coarticulation import prepare_speech
from speech_rig import SpeechRig, SpeechTrack
from speech_synthesis import synthesize, speech_library


class SpeechTest(unittest.TestCase):
    @unittest.skipUnless(speech_library(), "Optional eSpeak NG library is absent")
    def test_marks_match_pcm_and_cover_text(self):
        text = "Meet me — by the pool. Bring 25 books!"
        with TemporaryDirectory() as directory:
            wav = Path(directory)/"sentence.wav"
            manifest, groups = synthesize(text,wav)
            with wave.open(str(wav)) as stream:
                self.assertEqual(manifest["duration"],stream.getnframes()/stream.getframerate())
        self.assertEqual(groups[-1][2],manifest["duration"])
        covered = [i for begin,end,_ in groups for i in range(begin,end)]
        self.assertEqual(covered,list(range(len(text.split()))))
        self.assertTrue(np.all(np.diff([0]+[end for _,_,end in groups])>0))
        track = SpeechTrack(manifest)
        rendered = SpeechTrack(prepare_speech(manifest))
        np.testing.assert_array_equal(rendered.frames,track.frames)
        self.assertEqual(track.frames[:,13].max(),1.)  # Bilabial contact.
        self.assertEqual(track.sample(manifest["duration"])[1][0],0.)

    def test_same_consonant_responds_to_both_vowels(self):
        def consonant(before,after):
            track = SpeechTrack(dict(duration=.58,phones=[(0,before),(.18,"t"),(.28,after),(.48,"_:")]))
            return track.sample(.23)[0]
        transition = consonant("i:","u:")
        # Future /u/ advances the upper lip during /t/. Earlier /u/ also
        # leaves measurable rounding during an otherwise identical /t u/.
        self.assertGreater(transition[0]-consonant("i:","i:")[0],.4)
        self.assertGreater(consonant("u:","u:")[0]-transition[0],.4)

    def test_speaking_keeps_upper_face_and_seals_lips(self):
        head = Path(__file__).resolve().parents[1]/"models/v4_0/gnm_head.npz"
        model = gnm_numpy.GNM.from_custom_file(head)
        rig = ExpressionRig(model)
        speech = SpeechRig(SimpleNamespace(identity=np.zeros(model.identity_dim,"f4"),model=model,rig=rig))
        track = SpeechTrack(dict(phones=[(0,"m"),(.1,"T"),(.2,"_:")],duration=.3))
        base = np.random.default_rng(42).normal(0,.35,model.expression_dim)
        face = base.copy()
        speech.apply(face,track,.01)
        upper = np.r_[rig.channels["left"],rig.channels["right"],rig.channels["pupil"]]
        np.testing.assert_array_equal(face[upper],base[upper])
        self.assertLess(np.abs(speech.rest_gap+speech.gap@face[speech.channels]).max(),.5)
        sealed = face.copy()
        face = base.copy()
        speech.apply(face,track,.11)
        tip = rig.tongue[0].vertex
        advance = (face-sealed) @ model.expression_basis[:,tip,2]
        self.assertGreater(advance,0)
        # Absolute contact is the invariant. The tongue can already anticipate
        # the dental during /m/, so its total travel depends on the context.
        np.testing.assert_allclose(speech.tongue_rows[:2]@face[speech.channels],speech.dental,atol=.8)
        face = base.copy()
        speech.apply(face,track,.29)
        np.testing.assert_array_equal(face,base)


if __name__ == "__main__":
    unittest.main()
