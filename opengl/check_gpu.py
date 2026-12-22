"""Small desktop smoke test for the actual adapter, modes and companion renderer."""
import sys

from check_portrait import spin
from viewer import HERE, Window, create_app, gnm_numpy


def verify(window):
    view = window.view
    spin(1000)
    p = view.portrait
    print("OpenGL adapter:",view.renderer)
    print("Vulkan ray queries:",view.ray_backend.name if view.ray_enabled else "off")
    print("NGX:",p.failure or p.status())
    print("Available:",", ".join(name for bit,name in (
        (1,"DLSS"),(2,"Ray Reconstruction"),(4,"Frame Generation")) if p.caps&bit) or "spatial AA")
    window.maps_button.click()
    spin(750)
    # Opening Maps may resize the surface and reset the frame counter.
    start = p.frame
    spin(400)
    if p.frame<=start or not view.map_targets or not view.playback.isActive():
        raise RuntimeError(f"Frames {start} to {p.frame}, maps {bool(view.map_targets)}, playback {view.playback.isActive()}")
    if "--require-rtx" in sys.argv and not view.ray_enabled:
        raise RuntimeError("RTX requested but inactive")
    if "--require-dlss" in sys.argv:
        if p.aa!=2 or not p.fg or p.caps!=7:
            raise RuntimeError("Expected DLSS Quality, Frame Generation and Ray Reconstruction support")
        for mode in (1,3,2):
            window.quality_selector.setCurrentIndex(mode)
            spin(800)
            if p.aa!=mode or not p.fg:
                raise RuntimeError(f"Failed to activate mode {mode}: {p.failure}")
    view.makeCurrent()
    try:
        error = view.ctx.error
        if error!="GL_NO_ERROR":
            raise RuntimeError(error)
    finally:
        view.doneCurrent()
    print("Playback and live maps passed.")


if __name__=="__main__":
    app=create_app()
    window=Window(gnm_numpy.GNM.from_custom_file(HERE.parent/"models/v4_0/gnm_head.npz"))
    window.mode_selector.setCurrentText("Performance")
    window.show()
    try:
        verify(window)
    finally:
        window.close()
