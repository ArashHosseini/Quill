"""Desktop smoke test with offline reference cards and no proprietary SDK."""
import os
from tempfile import TemporaryDirectory
from unittest.mock import patch

from PySide6.QtGui import QPixmap

from check_portrait import spin
from companion_showcase import Showcase, SHOTS
from viewer import HERE, Window, create_app, gnm_numpy


def verify(window):
    # Avoid a network request. Supply a local image for the scripted web card.
    reference = QPixmap(str(HERE.parent/"examples/Portrait-Window.png"))
    assert not reference.isNull()
    demo = Showcase(window, reference, False)
    demo.timer.stop()
    window.show()
    spin(650)
    view = window.view
    assert not view.portrait.aa and not view.portrait.fg
    window.maps_button.click()
    spin(450)
    assert view.map_targets and window.map_strip.isVisible()
    window.maps_button.click()
    seen = []
    while not demo.finished:
        if demo.waiting:
            demo.choose(1)
            continue
        name,kind,card,_ = SHOTS[demo.index]
        seen.append(name)
        if kind=="Review":
            preview = demo.mem.items["Review:"+card].data
            assert not preview.isNull(), card
        # Skip the holds but exercise the same frame and cue path as playback.
        view.elapsed = demo.until - 1.4
        view.apply_performance_frame()
        spin(130)
        assert view.stage==name
        demo.tick()
        view.elapsed = demo.until
        demo.tick()
    assert demo.choice==1 and len(set(seen))==37 and demo.observed==set(seen)
    assert view.ctx.error=="GL_NO_ERROR"
    print("All 37 showcase cues, images, lighting prompt and SDK-free rendering passed.")


if __name__=="__main__":
    app = create_app()
    with TemporaryDirectory() as temp, patch.dict(os.environ, CODEX_HOME=temp), patch("portrait.BRIDGE",HERE/"no-sdk"):
        w = Window(gnm_numpy.GNM.from_custom_file(HERE.parent/"models/v4_0/gnm_head.npz"))
        try:
            verify(w)
        finally:
            w.close()
