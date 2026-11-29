#!/usr/bin/env python3
import copy, importlib.util, json, unittest
from pathlib import Path
HERE=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location("route", HERE/"select-lkg-promotion-route.py")
route=importlib.util.module_from_spec(spec); spec.loader.exec_module(route)
proof=route._proof408
class Run43(unittest.TestCase):
    def setUp(self):
        self.p=json.loads((HERE.parents[1]/".github/config/ota-verified/OS4.0.8.0.XBLCNXM/persistent-candidate.json").read_text())
        self.r={"id":proof.RUN,"head_sha":proof.HEAD,"event":"push","head_branch":"dev","status":"completed","conclusion":"success","path":route.CUSTOM,"repository":{"full_name":route.REPO}}
        self.a={"total_count":1,"artifacts":[{"id":proof.ARTIFACT,"name":proof.ARTIFACT_NAME,"expired":False,"digest":proof.ARTIFACT_DIGEST}]}
    def test_exact(self):
        self.assertEqual(route.route(str(proof.RUN),self.r,self.a,True,persistent=self.p),"ota-compat-persistent")
    def test_negative(self):
        for field,value in (("head_sha","0"*40),("event","workflow_dispatch"),("head_branch","other")):
            with self.subTest(field=field),self.assertRaises(ValueError):
                route.route(str(proof.RUN),dict(self.r,**{field:value}),self.a,True,persistent=self.p)
        for field,value in (("id",12),("digest","sha256:"+"0"*64),("expired",True)):
            a=copy.deepcopy(self.a); a["artifacts"][0][field]=value
            with self.subTest(field=field),self.assertRaises(ValueError):
                route.route(str(proof.RUN),self.r,a,True,persistent=self.p)
        p=copy.deepcopy(self.p); p["second_true_device_persistent_reboot"]["boot_partition_sha256"]="0"*64
        with self.assertRaises(ValueError):
            route.route(str(proof.RUN),self.r,self.a,True,persistent=p)
if __name__=="__main__": unittest.main()
