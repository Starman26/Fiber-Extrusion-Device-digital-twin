# -*- coding: utf-8 -*-

################################################################################
## Form generated from reading UI file 'CalibrationFailed_Message.ui'
##
## Created by: Qt User Interface Compiler version 6.11.2
##
## WARNING! All changes made in this file will be lost when recompiling UI file!
################################################################################

from PySide6.QtCore import (QCoreApplication, QDate, QDateTime, QLocale,
    QMetaObject, QObject, QPoint, QRect,
    QSize, QTime, QUrl, Qt)
from PySide6.QtGui import (QBrush, QColor, QConicalGradient, QCursor,
    QFont, QFontDatabase, QGradient, QIcon,
    QImage, QKeySequence, QLinearGradient, QPainter,
    QPalette, QPixmap, QRadialGradient, QTransform)
from PySide6.QtWidgets import (QApplication, QDialog, QLabel, QPushButton,
    QSizePolicy, QWidget)

class Ui_CalibrationFailed_Dialog(object):
    def setupUi(self, CalibrationFailed_Dialog):
        if not CalibrationFailed_Dialog.objectName():
            CalibrationFailed_Dialog.setObjectName(u"CalibrationFailed_Dialog")
        CalibrationFailed_Dialog.setWindowModality(Qt.WindowModality.WindowModal)
        CalibrationFailed_Dialog.resize(480, 270)
        CalibrationFailed_Dialog.setMinimumSize(QSize(480, 270))
        CalibrationFailed_Dialog.setMaximumSize(QSize(480, 270))
        CalibrationFailed_Dialog.setStyleSheet(u"")
        CalibrationFailed_Dialog.setModal(True)
        self.CalibrationFailed_OK_PushButton = QPushButton(CalibrationFailed_Dialog)
        self.CalibrationFailed_OK_PushButton.setObjectName(u"CalibrationFailed_OK_PushButton")
        self.CalibrationFailed_OK_PushButton.setGeometry(QRect(30, 140, 421, 111))
        sizePolicy = QSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        sizePolicy.setHorizontalStretch(0)
        sizePolicy.setVerticalStretch(0)
        sizePolicy.setHeightForWidth(self.CalibrationFailed_OK_PushButton.sizePolicy().hasHeightForWidth())
        self.CalibrationFailed_OK_PushButton.setSizePolicy(sizePolicy)
        self.CalibrationFailed_OK_PushButton.setStyleSheet(u"QPushButton#CalibrationFailed_OK_PushButton {\n"
"    border-radius: 10px;\n"
"}")
        self.CalibrationFailedBG_Label = QLabel(CalibrationFailed_Dialog)
        self.CalibrationFailedBG_Label.setObjectName(u"CalibrationFailedBG_Label")
        self.CalibrationFailedBG_Label.setGeometry(QRect(0, 0, 480, 270))
        self.CalibrationFailedBG_Label.setStyleSheet(u"QWidget#CalibrationFailedBG_Label {\n"
"    border-image: url(IMAGE_PATH/CalibrationFailed_Background.png) 0 0 0 0 stretch stretch;\n"
"}")
        self.CalibrationFailedBG_Label.raise_()
        self.CalibrationFailed_OK_PushButton.raise_()

        self.retranslateUi(CalibrationFailed_Dialog)

        QMetaObject.connectSlotsByName(CalibrationFailed_Dialog)
    # setupUi

    def retranslateUi(self, CalibrationFailed_Dialog):
        CalibrationFailed_Dialog.setWindowTitle(QCoreApplication.translate("CalibrationFailed_Dialog", u"Dialog", None))
        self.CalibrationFailed_OK_PushButton.setText("")
        self.CalibrationFailedBG_Label.setText("")
    # retranslateUi

