"""Desktop RTX regression check for live map previews and playback defaults."""
import sys

import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QCheckBox

from check_portrait import spin
from face_material import VIEWS
from viewer import HERE, Window, create_app, gnm_numpy


def verify(window):
    view, strip = window.view, window.map_strip
    rig = next(c for c in window.findChildren(QCheckBox) if c.text()=="Show live controllers")
    assert view.portrait.aa == 2 and view.portrait.fg
    assert not rig.isChecked() and not view.overlay.isVisible()
    assert not strip.isVisible() and view.map_targets is None

    def tiles():
        # Read back the displayed widget to check sharing between GL contexts.
        frame = strip.grabFramebuffer()
        pixels = np.frombuffer(frame.constBits(),np.uint8).reshape(frame.height(),frame.width(),4)
        scale = strip.devicePixelRatioF()
        images = []
        for rect in strip.rectangles:
            x,y,w,h = (round(n*scale) for n in rect.getRect())
            tile = pixels[y:y+h,x:x+w,:3].copy()
            assert tile.std() > 5
            assert all(not np.array_equal(tile,other) for other in images)
            images.append(tile)
        assert len(images)==len(VIEWS)-1==6
        return images

    window.maps_button.click()
    window.emotions.setCurrentIndex(31)
    spin(1000)
    assert strip.isVisible() and view.portrait.fg
    before = tiles()
    if "--capture" in sys.argv:
        assert window.grab().save(str(HERE.parent/"Portrait-Maps.png"))
    view.yaw += 32
    view.update()
    spin(350)
    assert all(np.count_nonzero(a!=b)>500 for a,b in zip(before,tiles()))
    for index,button in enumerate(strip.buttons,1):
        QTest.mouseClick(button,Qt.LeftButton)
        spin(180)
        assert view.map_view==window.material_selector.currentIndex()==index
        assert button.isChecked() and sum(b.isChecked() for b in strip.buttons)==1
        assert view.portrait.fg
    button.click()
    assert view.map_view==0

    rig.click()
    spin(450)
    assert not view.portrait.fg and view.overlay.isVisible()
    rig.click()
    window.resize(980,750)
    spin(650)
    assert view.portrait.fg and not view.overlay.isVisible()
    tiles()
    window.material_selector.setCurrentIndex(2)
    assert strip.buttons[1].isChecked()
    window.maps_button.click()
    spin(350)
    assert not strip.isVisible() and view.map_view==0 and view.portrait.fg
    window.maps_button.click()
    window.mode_selector.setCurrentText("Tongue handles")
    spin(500)
    tiles()
    assert view.tongue_only and not strip.isEnabled()
    window.mode_selector.setCurrentText("All handles")
    spin(1000)
    assert strip.isEnabled() and view.overlay.isVisible()
    tiles()
    view.makeCurrent()
    try:
        assert view.ctx.error=="GL_NO_ERROR"
    finally:
        view.doneCurrent()
    print("Passed live maps, selection, resizing, controller visibility and frame generation checks.")


if __name__=="__main__":
    app = create_app()
    window = Window(gnm_numpy.GNM.from_custom_file(HERE.parent/"models/v4_0/gnm_head.npz"))
    window.resize(1540,1020)
    window.mode_selector.setCurrentText("Performance")
    window.show()
    try:
        spin(800)
        verify(window)
    finally:
        window.close()
