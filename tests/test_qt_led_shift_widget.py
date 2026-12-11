"""Real Qt rendering and bidirectional minute-precision editing."""
import os
import unittest
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt, QTime
from PySide6.QtWidgets import QApplication, QCheckBox, QStyle, QStyleOptionButton
from PySide6.QtTest import QTest

from src.ui.qt.odin_theme import STYLES
from src.ui.qt.shift_time_editor import ShiftTimeEditor


class ShiftWidgetTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_slider_keyboard_and_typing(self):
        widget = ShiftTimeEditor("1º turno")
        self.addCleanup(widget.close)
        widget.resize(350,100)
        widget.show()
        widget.setTime(QTime(6,45))
        self.assertEqual(405,widget.slider.value())
        widget.slider.setFocus()
        QTest.keyClick(widget.slider,Qt.Key.Key_Right)
        self.assertEqual("06:46",widget.field.text())
        widget.field.setFocus()
        widget.field.selectAll()
        QTest.keyClicks(widget.field,"23:59")
        self.assertEqual("23:59",widget.field.text())
        self.assertEqual(1439,widget.slider.value())
        self.assertEqual(QTime(23,59),widget.time())
        widget.slider.setValue(0)
        self.assertEqual("00:00",widget.field.text())
        widget.field.setText("24:00")
        with self.assertRaises(ValueError):
            widget.time()
        widget.slider.setValue(1)
        self.assertEqual("00:01",widget.field.text())

    def test_checkbox_rendered_red_with_white_tick(self):
        box = QCheckBox("Análise automática")
        self.addCleanup(box.close)
        box.setStyleSheet(STYLES)
        box.resize(240,36)
        box.show()
        self.app.processEvents()
        def indicator_pixels():
            option = QStyleOptionButton()
            box.initStyleOption(option)
            rect = box.style().subElementRect(QStyle.SubElement.SE_CheckBoxIndicator,option,box)
            image = box.grab().toImage()
            scale = image.devicePixelRatio()
            return [image.pixelColor(int(x*scale),int(y*scale))
                    for x in range(rect.left()+2,rect.right()-1)
                    for y in range(rect.top()+2,rect.bottom()-1)]
        unchecked = indicator_pixels()
        box.setChecked(True)
        self.app.processEvents()
        checked = indicator_pixels()
        self.assertTrue(any(p.red() >= 175 and p.green() < 95 and p.blue() < 95 for p in checked))
        self.assertTrue(any(p.red()>230 and p.green()>220 and p.blue()>210 for p in checked))
        self.assertFalse(any(p.red()>230 and p.green()>220 and p.blue()>210 for p in unchecked))
        box.setEnabled(False)
        self.app.processEvents()
        self.assertNotEqual(checked,indicator_pixels())
