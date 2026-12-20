"""Behavioral checks; run only when owner explicitly authorizes verification."""
import unittest
import numpy as np
from scipy.spatial import Delaunay
from engine import elastic_solve, load_scenarios, regions


class MechanicsTests(unittest.TestCase):
    def setUp(self):
        self.nodes=np.array([[0.,0,0],[1,0,0],[0,1,0],[0,0,1]])
        self.tets=np.array([[0,1,2,3]])
        self.config={"elasticModulusMPa":1000,"poissonRatio":.3,"forceN":[1,0,0],
            "fixedRegions":[{"min":[-.1,-.1,-.1],"max":[.1,1.1,1.1]}],
            "loadRegions":[{"min":[.32,-.1,-.1],"max":[.34,.34,.34]}]}

    def test_empty_load_is_rejected(self):
        config={**self.config,"loadRegions":[{"min":[2,2,2],"max":[3,3,3]}]}
        with self.assertRaisesRegex(ValueError,"does not select"):
            elastic_solve(self.nodes,self.tets,config)

    def test_support_load_overlap_is_rejected(self):
        with self.assertRaisesRegex(ValueError,"overlap"):
            elastic_solve(self.nodes,self.tets,self.config)

    def test_nonfinite_material_rejected(self):
        with self.assertRaises(ValueError):
            elastic_solve(self.nodes,self.tets,{**self.config,"elasticModulusMPa":float("nan")})

    def test_load_sharing_and_moment_units(self):
        cases=load_scenarios(2,.6,3,100,30)
        self.assertAlmostEqual(cases[0]["forceN"],11.76798)
        self.assertAlmostEqual(cases[1]["forceN"],3*cases[0]["forceN"])
        self.assertAlmostEqual(cases[2]["forceN"],19.6133)
        self.assertEqual(cases[3]["momentNmm"],3000)

    def test_box_union_and_invalid_extents(self):
        boxes=[{"min":[-.1,-.1,-.1],"max":[.1,.1,.1]}]
        self.assertEqual(regions(self.nodes,boxes).tolist(),[True,False,False,False])
        with self.assertRaises(ValueError):
            regions(self.nodes,[{"min":[0,0,0],"max":[0,1,1]}])

    def test_force_scaling_and_global_equilibrium(self):
        nodes=np.array([[x,y,z] for x in (0.,1.,2.) for y in (0.,1.) for z in (0.,1.)])
        tets=Delaunay(nodes).simplices
        # Qhull can include zero-volume cells for this symmetric grid.
        xyz=nodes[tets]
        volume=np.abs(np.linalg.det(xyz[:,1:]-xyz[:,:1]))/6
        tets=tets[volume>1e-10]
        config={**self.config,"fixedRegions":[{"min":[-.1,-.1,-.1],"max":[.1,1.1,1.1]}],
                "loadRegions":[{"min":[1.99,-.1,-.1],"max":[2.01,1.1,1.1]}]}
        first,*_=elastic_solve(nodes,tets,config)
        second,*_=elastic_solve(nodes,tets,{**config,"forceN":[2,0,0]})
        np.testing.assert_allclose(first['reactionN'],[-1,0,0],atol=1e-9)
        self.assertAlmostEqual(second['maxDisplacementMm'],2*first['maxDisplacementMm'],places=10)
        self.assertAlmostEqual(second['maxVonMisesMPa'],2*first['maxVonMisesMPa'],places=10)


if __name__ == "__main__":
    unittest.main()
