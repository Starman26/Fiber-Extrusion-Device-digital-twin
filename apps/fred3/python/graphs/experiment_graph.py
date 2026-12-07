from __future__ import annotations

from typing import Iterable

import numpy as np
import pyqtgraph as pg

from PySide6.QtGui import QFont
from PySide6.QtWidgets import QVBoxLayout, QWidget


class ExperimentGraph(QWidget):
    """
    Reusable live experiment graph.

    Displays:
        - target value
        - actual measured value

    The graph is intentionally independent from:
        - SerialManager
        - CommandManager
        - MainPageController
        - DataManager internals

    It receives already-prepared time/target/actual arrays and
    only handles visualization.
    """

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        y_label: str = "",
        target_color: str = "#FFFFFF",
        actual_color: str = "#FFFFFF",
    ):
        super().__init__(parent)

        self.plot_widget = pg.PlotWidget(self)

        self.plot_widget.setBackground("#131517")

        self.plot_widget.showGrid(
            x=True,
            y=True,
            alpha=0.20,
        )

        

        # White axes and tick labels.
        axis_font = QFont("Agency FB")
        axis_font.setBold(True)
        axis_font.setPointSize(10)

        for axis_name in ("left", "bottom"):
            axis = self.plot_widget.getAxis(axis_name)
            axis.setPen(pg.mkPen("white"))
            axis.setTextPen(pg.mkPen("white"))
            axis.setTickFont(axis_font)

        # Remove unnecessary top/right axes.
        self.plot_widget.hideAxis("top")
        self.plot_widget.hideAxis("right")

        self.target_curve = self.plot_widget.plot(
            [],
            [],
            pen=pg.mkPen(
                target_color,
                width=2,
            ),
        )

        self.actual_curve = self.plot_widget.plot(
            [],
            [],
            pen=pg.mkPen(
                actual_color,
                width=2,
            ),
        )

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.plot_widget)

    def clear(self):
        """
        Clear the currently displayed experiment.
        """

        self.target_curve.setData([], [])
        self.actual_curve.setData([], [])

        self.plot_widget.enableAutoRange()

    def update_data(
        self,
        time_s: Iterable[float],
        target: Iterable[float],
        actual: Iterable[float],
        max_points: int = 4000,
    ):
        """
        Replace the currently displayed graph data.

        Raw experiment data remains untouched in DataManager.

        This method only limits the number of points sent to the
        visualization layer.
        """

        time_array = np.asarray(time_s, dtype=float)
        target_array = np.asarray(target, dtype=float)
        actual_array = np.asarray(actual, dtype=float)

        if len(time_array) == 0:
            self.clear()
            return

        if len(time_array) > max_points:
            indices = np.linspace(
                0,
                len(time_array) - 1,
                max_points,
                dtype=int,
            )

            time_array = time_array[indices]
            target_array = target_array[indices]
            actual_array = actual_array[indices]

        self.target_curve.setData(
            time_array,
            target_array,
        )

        self.actual_curve.setData(
            time_array,
            actual_array,
        )

        self.plot_widget.enableAutoRange()
