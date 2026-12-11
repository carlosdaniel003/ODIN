"""Identidade nativa e atalhos: não inicia câmera nem toca a configuração."""
import os
import struct
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtGui import QImage
from PySide6.QtWidgets import QApplication

from src.ui.qt import odin_identity as identity
from src.ui.qt.desktop_shortcut import install_linux, install_windows
from src.ui.qt.odin_theme import odin_icon


class DesktopIdentityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_original_mark_and_multiresolution_exports(self):
        icon = identity.application_icon()
        for size in identity.ICON_SIZES:
            self.assertFalse(icon.pixmap(size,size).isNull())
        # Native icon must be the exact existing red vector, not new artwork.
        actual = icon.pixmap(32,32).toImage()
        expected = odin_icon("mark",32).pixmap(32,32).toImage()
        self.assertEqual(actual, expected)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            data = identity.export_icon(root / "odin_led.ico").read_bytes()
            self.assertEqual((0,1,len(identity.ICON_SIZES)),struct.unpack_from("<HHH",data))
            for i, size in enumerate(identity.ICON_SIZES):
                w,h,_,_,planes,depth,length,offset = struct.unpack_from("<BBBBHHII",data,6+i*16)
                self.assertEqual((size,size,1,32),(w or 256,h or 256,planes,depth))
                image = QImage.fromData(data[offset:offset+length],"PNG")
                self.assertEqual((size,size),(image.width(),image.height()))
                self.assertTrue(image.hasAlphaChannel())
            png = QImage(str(identity.export_png(root / "odin_led.png")))
            self.assertEqual((256,256),(png.width(),png.height()))
            self.assertTrue(png.hasAlphaChannel())

    def test_windows_identity_and_shortcut(self):
        with patch.object(identity.sys,"platform","win32"), patch.object(identity,"_set_windows_app_id",return_value=0) as setter:
            self.assertTrue(identity.configure_windows_identity())
            setter.assert_called_once_with("ODIN.LED.Inspection")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "ODIN com espaços"
            python = root / ".venv" / "Scripts" / "python.exe"
            python.parent.mkdir(parents=True)
            python.with_name("pythonw.exe").touch()
            with patch("src.ui.qt.desktop_shortcut.subprocess.run") as run:
                link = install_windows(python,root,root/"Desktop")
            env = run.call_args.kwargs["env"]
            self.assertEqual(str(python.with_name("pythonw.exe")),env["ODIN_PYTHONW"])
            self.assertEqual(str(root/"main.py"),env["ODIN_MAIN"])
            self.assertEqual(str(link),env["ODIN_SHORTCUT"])
            self.assertTrue(Path(env["ODIN_ICON"]).is_file())
            self.assertIn(" --qt",run.call_args.args[0][-1])
            self.assertEqual("ODIN - LED.lnk",link.name)

    def test_linux_shortcuts_target_current_environment(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "ODIN com espaços"
            python = root / ".venv" / "bin" / "python"
            desktop, menu = install_linux(python,root,root/"Desktop",root/"applications")
            content = desktop.read_text(encoding="utf-8")
            self.assertEqual(content,menu.read_text(encoding="utf-8"))
            self.assertIn(f'Exec="{python}" "{root / "main.py"}" --qt',content)
            self.assertIn("Name=ODIN - LED",content)
            self.assertIn("Terminal=false",content)
            self.assertTrue((root/"data"/"desktop"/"odin_led.png").is_file())
            self.assertTrue(desktop.stat().st_mode & 0o100)
