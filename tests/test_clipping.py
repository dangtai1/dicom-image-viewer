import unittest
import numpy as np
from vtkmodules.util.numpy_support import vtk_to_numpy
from medical_viewer.rendering.clipping import ClippingManager
from test_volume_rendering import make_volume_image, capture_rgb
from medical_viewer.visualization.volume_renderer import VolumeRenderer
from medical_viewer.rendering.scene import Scene

class ClippingTests(unittest.TestCase):
    def setUp(self):
        self.viewer=VolumeRenderer(Scene())
        self.addCleanup(self.viewer.close)
        self.viewer.scene.render_window.SetSize(192,192)
        self.image=make_volume_image()
        self.viewer.set_input(self.image)
        self.clip=self.viewer.clipping

    def test_lps_planes_invert_clamp_and_reset(self):
        for name,axis in [('Axial',2),('Coronal',1),('Sagittal',0)]:
            self.clip.configure(True,name,1e6,False)
            bounds=self.image.GetBounds()
            self.assertEqual(self.clip.position,bounds[2*axis+1])
            normal=np.eye(3)[axis]
            np.testing.assert_allclose(self.clip.plane.GetNormal(),normal)
            self.assertAlmostEqual(self.clip.plane.GetOrigin()[axis],self.clip.position)
            self.assertGreater(self.clip.plane.EvaluateFunction(np.array(self.clip.plane.GetOrigin())+normal),0)
            self.clip.configure(True,name,self.clip.position,True)
            np.testing.assert_allclose(self.clip.plane.GetNormal(),-normal)
            self.assertEqual(self.viewer.mapper.GetNumberOfClippingPlanes(),1)
        self.clip.reset()
        self.assertFalse(self.clip.enabled)
        self.assertEqual(self.clip.orientation,'Axial')
        self.assertEqual(self.viewer.mapper.GetNumberOfClippingPlanes(),0)
        self.assertAlmostEqual(self.clip.position,sum(self.image.GetBounds()[4:6])/2)

    def test_pixels_modes_and_preserved_source_camera_transfer_functions(self):
        hu=vtk_to_numpy(self.image.GetPointData().GetScalars()).copy()
        camera=self.viewer.scene.renderer.GetActiveCamera()
        before=(camera.GetPosition(),camera.GetFocalPoint(),camera.GetViewUp())
        color=self.viewer.property.GetRGBTransferFunction()
        alpha=self.viewer.property.GetScalarOpacity()
        for mode in ('composite','mip'):
            self.viewer.set_settings(mode,1,(1,1,1),True)
            self.clip.reset()
            color=self.viewer.property.GetRGBTransferFunction()
            alpha=self.viewer.property.GetScalarOpacity()
            full=capture_rgb(self.viewer)
            self.clip.configure(True,'Sagittal',self.image.GetBounds()[1],False)
            self.assertIs(color,self.viewer.property.GetRGBTransferFunction())
            self.assertIs(alpha,self.viewer.property.GetScalarOpacity())
            cut=capture_rgb(self.viewer)
            self.assertLess(cut.sum(),full.sum()*.1)
            self.clip.configure(False,'Sagittal',0,False)
            np.testing.assert_allclose(capture_rgb(self.viewer),full,atol=1)
        self.assertEqual(before,(camera.GetPosition(),camera.GetFocalPoint(),camera.GetViewUp()))
        np.testing.assert_array_equal(hu,vtk_to_numpy(self.image.GetPointData().GetScalars()))
        self.assertIs(self.viewer.mapper.GetInput(),self.image)

    def test_invalid_atomic_and_reload(self):
        self.clip.configure(True,'Coronal',0,True)
        for args in [(True,'bad',0,False),(True,'Axial',float('nan'),False),('yes','Axial',0,False)]:
            with self.assertRaises((ValueError,TypeError)):
                self.clip.configure(*args)
            self.assertEqual((self.clip.enabled,self.clip.orientation,self.clip.inverted),(True,'Coronal',True))
        self.viewer.set_input(make_volume_image())
        self.assertFalse(self.clip.enabled)

import test_volume_rendering as fixtures

class ClippingInteractionTests(unittest.TestCase):
    setUp = fixtures.VolumeControllerTests.setUp
    request_frame = fixtures.VolumeControllerTests.request_frame
    def test_clip_slider_drag_busy_and_reset_preserve_camera(self):
        self.controller.set_image(make_volume_image())
        self.viewer.scene.initialize()
        camera=self.viewer.scene.renderer.GetActiveCamera()
        before=(camera.GetPosition(),camera.GetFocalPoint(),camera.GetViewUp())
        with self.state:
            self.state.clip_enabled=True
            self.state.clip_orientation='Coronal'
            self.state.volume_mouse_mode='clip'
        start=self.viewer.clipping.position
        interactor=self.viewer.scene.interactor
        interactor.SetEventInformation(96,96)
        interactor.LeftButtonPressEvent()
        interactor.SetEventInformation(96,120)
        interactor.MouseMoveEvent()
        interactor.LeftButtonReleaseEvent()
        self.assertGreater(self.viewer.clipping.position,start)
        self.assertEqual(self.state.clip_position,self.viewer.clipping.position)
        self.assertEqual(before,(camera.GetPosition(),camera.GetFocalPoint(),camera.GetViewUp()))
        self.state.dataset_busy=True
        position=self.viewer.clipping.position
        with self.state:
            self.state.clip_position=-1000
        self.assertEqual(self.state.clip_position,position)
        self.state.dataset_busy=False
        self.controller.reset_clipping()
        self.assertFalse(self.state.clip_enabled)
