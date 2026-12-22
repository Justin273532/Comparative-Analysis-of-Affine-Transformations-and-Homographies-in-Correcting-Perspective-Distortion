import unittest
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"))
import numpy as np
from transforms import corners, estimate_affine, estimate_homography, project_points
from warp import warp_inverse


class TransformTests(unittest.TestCase):
    def test_affine_exact(self):
        p = corners(12, 9)
        H = np.array([[2, .1, 5], [-.2, 1, 3], [0, 0, 1.]])
        np.testing.assert_allclose(estimate_affine(p, project_points(H, p)), H, atol=1e-10)

    def test_homography_exact(self):
        p = corners(120,80)
        H = np.array([[1.2,.1,20], [0.1, .8, 8],[.002,.003,1.]])
        M=estimate_homography(p,project_points(H,p))
        check=np.array([[57,23],[2,45],[100,70]])
        np.testing.assert_allclose(project_points(M,check),project_points(H,check),atol=1e-9)

    def test_affine_cannot_fit_general_trapezoid(self):
        p = np.array([[0,0],[5,0],[5,5],[0,5]],float)
        d = np.array([[0,0],[5,0],[4,5],[1,5]],float)
        self.assertGreater(np.linalg.norm(project_points(estimate_affine(p,d),p)-d),0.1)
        np.testing.assert_allclose(project_points(estimate_homography(p,d),p),d,atol=1e-9)

    def test_degenerate(self):
        p = np.array([[0,0],[1,0],[2,0],[3,0]],float)
        for fn in (estimate_affine,estimate_homography):
            with self.assertRaises(ValueError): fn(p,p)

    def test_warp_identity(self):
        img=np.arange(30,dtype=np.uint8).reshape(5,6)
        np.testing.assert_array_equal(warp_inverse(img,np.eye(3),6,5),img)

    def test_inverse_mapping_translation(self):
        img=np.array([[1,2,3],[4,5,6]],dtype=np.uint8)
        H=np.array([[1,0,1],[0,1,0],[0,0,1.]])
        np.testing.assert_array_equal(warp_inverse(img,H,3,2),[[0,1,2],[0,4,5]])

    def test_bilinear(self):
        img=np.array([[0,100],[200,100]],dtype=np.uint8)
        M=np.array([[1,0,-.5],[0,1,-.5],[0,0,1.]])
        self.assertEqual(warp_inverse(img,M,1,1)[0,0],100)

    def test_rgb_identity(self):
        img=np.arange(60,dtype=np.uint8).reshape(4,5,3)
        np.testing.assert_array_equal(warp_inverse(img,np.eye(3),5,4),img)


if __name__=="__main__":
    unittest.main()
