"""Read-only reference thumbnails; no calibration or camera ownership."""
from PySide6.QtCore import Qt, QSize, Signal
from PySide6.QtGui import QImageReader, QPixmap
from PySide6.QtWidgets import QFrame, QLabel, QPushButton, QVBoxLayout, QHBoxLayout

from src.ui.qt.dashboard_widgets import ImageViewer, paint_guides


class ReferenceCard(QFrame):
    clicked = Signal()
    removed = Signal()

    def __init__(self, title, action):
        super().__init__()
        self.setObjectName("imageCard")
        self.title = title
        self.path = None
        self.guides = ()
        self.resolution = None
        layout = QVBoxLayout(self)
        heading = QLabel(title)
        heading.setObjectName("imageHeading")
        heading.setWordWrap(True)
        header = QHBoxLayout()
        header.addWidget(heading, 1)
        self.remove = QPushButton("×")
        self.remove.setFixedWidth(28)
        self.remove.setToolTip("Remover referência")
        self.remove.setAccessibleName("Remover referência")
        self.remove.clicked.connect(self.removed.emit)
        self.remove.hide()
        header.addWidget(self.remove)
        layout.addLayout(header)
        self.image = QLabel()
        self.image.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.image.setMinimumHeight(100)
        self.image.setMaximumHeight(100)
        layout.addWidget(self.image)
        self.status = QLabel()
        self.status.setWordWrap(True)
        self.status.setObjectName("hint")
        layout.addWidget(self.status)
        self.action = QPushButton(action)
        self.action.clicked.connect(self.clicked.emit)
        layout.addWidget(self.action)
        self.enlarge = QPushButton("Ampliar")
        self.enlarge.clicked.connect(self._enlarge)
        layout.addWidget(self.enlarge)
        self.set_photo(None, "Não cadastrada")

    def set_photo(self, path, status, *, rois=(), resolution=None):
        """Decode at bounded display size, keeping original coordinates for guides."""
        self.image.clear()
        self.path = None
        self.guides = ()
        self.resolution = resolution
        self.enlarge.setEnabled(False)
        if not path:
            self.image.setText("SEM FOTO")
            self.status.setText(status)
            return
        reader = QImageReader(str(path))
        size = reader.size()
        if size.isValid():
            reader.setScaledSize(size.scaled(QSize(220, 100), Qt.AspectRatioMode.KeepAspectRatio))
        image = reader.read()
        if image.isNull():
            self.image.setText("FOTO INDISPONÍVEL")
            self.status.setText(status + " · arquivo ausente ou ilegível")
            return
        pixmap = QPixmap.fromImage(image)
        if resolution is not None and (size.width(), size.height()) != tuple(resolution):
            status += " · resolução incompatível; guias ocultadas"
        elif rois and resolution is not None:
            paint_guides(pixmap, rois, *resolution, 0)
        self.image.setPixmap(pixmap)
        self.status.setText(status)
        self.path = path
        self.guides = tuple(rois)
        self.enlarge.setEnabled(True)

    def _enlarge(self):
        if not self.path:
            return
        image = QImageReader(str(self.path)).read()
        if image.isNull():
            self.set_photo(self.path, "Foto indisponível")
            return
        pixmap = QPixmap.fromImage(image)
        if self.resolution == (image.width(), image.height()):
            paint_guides(pixmap, self.guides, image.width(), image.height(), 0)
        viewer = ImageViewer(self.title, pixmap, self)
        viewer.showFullScreen()
        viewer.exec()
        viewer.deleteLater()
