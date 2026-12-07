from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QGraphicsView,
    QGraphicsScene,
    QGraphicsProxyWidget,
)


class ScaledWidget(QGraphicsView):

    DESIGN_W = 1920
    DESIGN_H = 1132

    def __init__(self, content_widget, parent=None):

        super().__init__(parent)

        self.content_widget = content_widget

        # Detach from QMainWindow
        self.content_widget.setParent(None)

        # ---------------------------------------------------------
        # Scene
        # ---------------------------------------------------------

        self.scene = QGraphicsScene(self)

        self.setScene(
            self.scene
        )

        self.scene.setSceneRect(
            0,
            0,
            self.DESIGN_W,
            self.DESIGN_H
        )

        # ---------------------------------------------------------
        # View
        # ---------------------------------------------------------

        self.setHorizontalScrollBarPolicy(
            Qt.ScrollBarAlwaysOff
        )

        self.setVerticalScrollBarPolicy(
            Qt.ScrollBarAlwaysOff
        )

        self.setFrameShape(
            QGraphicsView.NoFrame
        )

        self.setAlignment(
            Qt.AlignCenter
        )

        self.setStyleSheet(
            "background: transparent; border: none;"
        )

        # ---------------------------------------------------------
        # Proxy
        # ---------------------------------------------------------

        self.proxy = QGraphicsProxyWidget()

        self.proxy.setWidget(
            self.content_widget
        )

        # Force design size
        self.content_widget.resize(
            self.DESIGN_W,
            self.DESIGN_H
        )

        self.scene.addItem(
            self.proxy
        )

        self.proxy.setPos(
            0,
            0
        )

        # Current scale
        self.current_scale = 1.0

    # -------------------------------------------------------------
    # Resize
    # -------------------------------------------------------------

    def resizeEvent(self, event):

        super().resizeEvent(event)

        self.apply_scale()

    # -------------------------------------------------------------
    # Apply scale
    # -------------------------------------------------------------

    def apply_scale(self):

        available_w = self.viewport().width()
        available_h = self.viewport().height()

        if available_w <= 0 or available_h <= 0:
            return

        scale_x = (
            available_w / self.DESIGN_W
        )

        scale_y = (
            available_h / self.DESIGN_H
        )

        scale = min(
            scale_x,
            scale_y
        )

        self.current_scale = scale

        # Reset previous transform
        self.resetTransform()

        # Apply uniform scale
        self.scale(
            scale,
            scale
        )

        # Keep scene in design coordinates
        self.setSceneRect(
            0,
            0,
            self.DESIGN_W,
            self.DESIGN_H
        )

        # Center the design
        self.centerOn(
            self.DESIGN_W / 2,
            self.DESIGN_H / 2
        )

        # Proxy remains at design origin
        self.proxy.setPos(
            0,
            0
        )
