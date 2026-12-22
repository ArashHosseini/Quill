"""Generate clean reference cards from the release rig, without chat or UI."""
from PySide6.QtWidgets import QComboBox

from check_portrait import spin
from emotion_score import BEATS
from viewer import HERE, Window, create_app, gnm_numpy


def render(window):
    target = HERE.parent/"examples"
    target.mkdir(exist_ok=True)
    view = window.view
    light = next(c for c in window.findChildren(QComboBox) if c.accessibleName()=="Lighting preset")
    names = [beat.name for beat in BEATS]
    window.mode_selector.setCurrentText("Performance")
    view.toggle_playback()
    window.show()
    spin(650)
    for name,emotion,angle,preset in [
        ("Side","Listening",58,1), ("Comparison","Curiosity",24,1),
        ("Active-Wrinkles","Delight",0,1), ("Smile","Delight",-8,1),
        ("Studio","Composure",0,0), ("Window","Composure",0,1),
        ("Warm","Composure",0,2),
    ]:
        window.emotions.setCurrentIndex(names.index(emotion))
        view.yaw = angle
        light.activated.emit(preset)
        window.material_selector.setCurrentIndex(5 if name=="Active-Wrinkles" else 0)
        view.update()
        spin(950)
        if not view.grabFramebuffer().save(str(target/f"Portrait-{name}.png")):
            raise OSError(name)
        print(name,flush=True)


if __name__=="__main__":
    app = create_app()
    window = Window(gnm_numpy.GNM.from_custom_file(HERE.parent/"models/v4_0/gnm_head.npz"))
    window.resize(980,770)
    try:
        render(window)
    finally:
        window.close()
