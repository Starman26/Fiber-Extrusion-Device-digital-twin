from pathlib import Path
import re

from PySide6.QtWidgets import QWidget


BASE_DIR = Path(__file__).resolve().parent.parent
IMAGE_DIR = BASE_DIR / "images"


# ==========================================================
# BASE STYLESHEET MANAGEMENT
# ==========================================================

def _get_base_stylesheet(widget):

    return getattr(
        widget,
        "_fred_base_stylesheet",
        widget.styleSheet()
    )


def _set_base_stylesheet(widget, stylesheet):

    widget._fred_base_stylesheet = stylesheet

    scale = _get_current_scale(widget)

   
    scaled_stylesheet = _scale_stylesheet(
        stylesheet,
        scale
    )


    widget.setStyleSheet(scaled_stylesheet)

# ==========================================================
# IMAGE PATH REPLACEMENT
# ==========================================================

def replace_image_paths(widget: QWidget):

    stylesheet = widget.styleSheet()

    if "IMAGE_PATH" in stylesheet:

        stylesheet = stylesheet.replace(
            "IMAGE_PATH",
            IMAGE_DIR.as_posix()
        )

        _set_base_stylesheet(
            widget,
            stylesheet
        )

    else:

        # Preserve the existing stylesheet as the
        # logical/base stylesheet.

        if not hasattr(widget, "_fred_base_stylesheet"):

            widget._fred_base_stylesheet = stylesheet

    for child in widget.findChildren(QWidget):

        replace_image_paths(child)






def _get_current_scale(widget):

    scaled_widget = getattr(
        widget.window(),
        "_fred_scaled_widget",
        None
    )

    if scaled_widget is None:
        return 1.0

    return scaled_widget.current_scale


def _scale_stylesheet(stylesheet, scale):

    if not stylesheet:
        return stylesheet

    def replace_px(match):

        value = float(match.group(1))
        scaled_value = value * scale

        if scaled_value.is_integer():
            return f"{int(scaled_value)}px"

        return f"{scaled_value:.2f}px"

    return re.sub(
        r"(-?\d+(?:\.\d+)?)px",
        replace_px,
        stylesheet
    )


# ==========================================================
# STYLESHEET PROPERTY
# ==========================================================

def set_stylesheet_property(
    widget,
    property_name,
    value
):

    stylesheet = _get_base_stylesheet(widget)

    pattern = (
        rf"({re.escape(property_name)}\s*:\s*)"
        rf"[^;]+"
        rf"(;)"
    )

    updated_stylesheet = re.sub(
        pattern,
        rf"\g<1>{value}\g<2>",
        stylesheet
    )

    _set_base_stylesheet(
        widget,
        updated_stylesheet
    )


# ==========================================================
# STYLESHEET IMAGE
# ==========================================================

def set_stylesheet_image(
    widget,
    image_name
):

    image_path = IMAGE_DIR / image_name

    stylesheet = _get_base_stylesheet(widget)

    stylesheet = re.sub(
        r"(border-image\s*:\s*url\s*\()[^)]+(\))",
        rf"\g<1>{image_path.as_posix()}\g<2>",
        stylesheet
    )

    stylesheet = re.sub(
        r"(background-image\s*:\s*url\s*\()[^)]+(\))",
        rf"\g<1>{image_path.as_posix()}\g<2>",
        stylesheet
    )

    _set_base_stylesheet(
        widget,
        stylesheet
    )