"""Numerical checks for skin textures, wrinkle drivers, ocular motion and studio lighting."""
from check_portrait import spin
from viewer import HERE, Window, create_app, gnm_numpy, QComboBox, QPushButton
from face_material import MAPS
from performance import FacePerformance, E
import numpy as np
from PIL import Image


def check(viewer):
    view = viewer.view
    material = view.face_material
    for name,path,mode in MAPS:
        with Image.open(HERE/'materials'/path) as source:
            x = np.asarray(source)
            assert x.shape[0]==x.shape[1] and np.ptp(x)>0,name
            if name=='skin_orm':
                assert not x[:,:,2].any() and np.ptp(x[:,:,0])>0 and np.ptp(x[:,:,1])>0
            if name=='skin_normal':
                normal = x[::4,::4].astype(float)/127.5-1
                assert np.max(abs(np.linalg.norm(normal,axis=2)-1.))<.008
    assert np.max(material.activity)<.001
    baseline = material.optical.copy()
    view.rotations[view.follow.joint]=[.06,-.2,.03]
    view.request_deform()
    spin(250)
    assert np.max(material.activity)<.001
    channel = view.model.expression_names.index('pupils_000')
    view.expression[channel]=1.
    view.request_deform()
    spin(250)
    assert np.all(material.optical[:,0]>baseline[:,0]+.0005)
    assert np.allclose(material.optical[:,2],baseline[:,2],atol=.00001)
    view.expression[channel]=0
    view.rotations.fill(0)
    view.request_deform()
    spin(300)

    def capture():
        spin(350)
        image=view.grabFramebuffer()
        pixels=np.frombuffer(image.constBits(),np.uint8).copy()
        assert view.ctx.error=='GL_NO_ERROR'
        return pixels

    presets=next(c for c in viewer.findChildren(QComboBox) if c.accessibleName()=='Lighting preset')
    assert presets.currentText()=="Window light"
    assert (view.light_angle,view.elevation,view.light_size,view.fill_level,view.rim_level,view.warmth)==(55,19,.55,.71,.55,.08)
    window=capture()
    presets.activated.emit(0)
    soft=capture()
    assert view.groom.tearline.count==80 and view.groom.count>view.groom.face_count+60000
    before=view.posed.copy()
    viewer.hair_selector.setCurrentIndex(0)
    bald=capture()
    assert np.abs(soft.astype(float)-bald).mean()>.5
    viewer.hair_selector.setCurrentIndex(1)
    view.environment=0.
    view.update()
    no_room=capture()
    assert np.abs(no_room.astype(float)-soft).mean()>.2
    view.environment=1.
    assert np.array_equal(before,view.posed)
    if view.ray_enabled:
        viewer.ray_selector.setCurrentIndex(2)
        for _ in range(60):
            spin(100)
            if view.ray_pass==24:
                break
        assert view.ray_enabled and view.ray_pass==24
        for change in ('camera','pose'):
            if change=='camera':
                view.yaw += 12
            else:
                view.translation[0]+=.001
                view.request_deform()
            view.grabFramebuffer()
            assert 0<view.ray_pass<24 and view.ray_enabled
            spin(170)
            assert view.ray_pass>=2
        view.translation.fill(0)
        view.yaw -= 12
        view.request_deform()
        viewer.ray_selector.setCurrentIndex(1)
        spin(350)
        assert view.ray_pass==1
        print('Passed hair, studio HDRI and progressive accumulation reset checks.',flush=True)
    presets.activated.emit(2)
    warm=capture()
    assert abs(window.astype(float)-soft).mean()>1
    assert abs(warm.astype(float)-window).mean()>1
    next(b for b in viewer.findChildren(QPushButton) if b.text()=="Reset skin and lighting").click()
    spin(300)
    assert presets.currentText()=="Window light"
    assert view.light_angle==55 and view.light_size==.55 and view.fill_level==.71
    rig=FacePerformance(view,np.random.default_rng(42))
    # Keep the partial blink fixed to isolate the cheek lift contribution
    # to the lateral eye creases. A full wink can saturate this response.
    for ids,_,_,closed in rig.lids:
        view.expression[ids]=.4*closed
    view.request_deform()
    spin(180)
    blink=material.activity[:,2].mean()
    print("Partial blink strain",material.activity.round(3),flush=True)
    mouth=rig.channels["mouth"]
    view.expression[mouth]=rig.poses[E.SMILE_WIDE][mouth]
    view.request_deform()
    spin(180)
    print("Smile strain",material.activity.round(3),flush=True)
    assert material.activity[:,3].min()>.65
    assert material.activity[:,2].mean()>blink
    previous=None
    for mode in [1,2,3,4,5,6,0]:
        viewer.material_selector.setCurrentIndex(mode)
        image=capture()
        if previous is not None:
            assert np.count_nonzero(image!=previous)>10000
        assert view.map_view==mode
        previous=image
    print('Passed texture, strain, eye, lighting and material view checks.')


if __name__=='__main__':
    app=create_app()
    w=Window(gnm_numpy.GNM.from_custom_file(HERE.parent/'models/v4_0/gnm_head.npz'))
    w.show()
    try:
        spin(600)
        check(w)
    finally:
        w.close()
