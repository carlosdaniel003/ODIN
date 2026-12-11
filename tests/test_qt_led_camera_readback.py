import unittest
from src.ui.qt.camera_settings_controls import verify_camera_updates, driver_description


class CameraReadbackTests(unittest.TestCase):
    def test_set_true_without_readback_is_not_confirmed(self):
        context = {"settings":{"brightness_enabled":True}, "status":{
            "brightness":{"status":"aplicado","valor_solicitado":35,"valor_lido":0}}}
        self.assertEqual({"brightness"},verify_camera_updates({"brightness":35},context))
        context["status"]["brightness"]["valor_lido"] = None
        self.assertEqual({"brightness"},verify_camera_updates({"brightness":35},context))
        context["status"]["brightness"]["valor_lido"] = 35
        self.assertEqual(set(),verify_camera_updates({"brightness":35},context))

    def test_unknown_zero_is_not_support_and_auto_requires_readback(self):
        self.assertIn("não verificada",driver_description({},0))
        self.assertIn("Não suportado",driver_description({"status":"nao_suportado"}))
        context = {"settings":{}, "status":{"autofocus":{
            "status":"aplicado","valor_solicitado":1,"valor_lido":0}}}
        self.assertEqual({"focus_auto"},verify_camera_updates({"focus_auto":True},context))
        context["status"]["autofocus"]["valor_lido"] = 1
        self.assertEqual(set(),verify_camera_updates({"focus_auto":True},context))


    def test_zero_sentinel_requires_prior_evidence(self):
        context = {"settings":{"pan_enabled":True}, "status":{
            "pan":{"status":"aplicado","valor_solicitado":0,"valor_lido":0}}}
        self.assertEqual({"pan"},verify_camera_updates({"pan":0},context))
        before = {"values":{"pan":10}}
        self.assertEqual(set(),verify_camera_updates({"pan":0},context,before=before))
        self.assertEqual(set(),verify_camera_updates({"pan":0},context,verified={"pan"}))
