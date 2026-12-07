# -*- coding: utf-8 -*-

################################################################################
## Form generated from reading UI file 'CalibrationComplete_Message.ui'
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

class Ui_CalibrationComplete_Dialog(object):
    def setupUi(self, CalibrationComplete_Dialog):
        if not CalibrationComplete_Dialog.objectName():
            CalibrationComplete_Dialog.setObjectName(u"CalibrationComplete_Dialog")
        CalibrationComplete_Dialog.setWindowModality(Qt.WindowModality.WindowModal)
        CalibrationComplete_Dialog.resize(480, 270)
        CalibrationComplete_Dialog.setMinimumSize(QSize(480, 270))
        CalibrationComplete_Dialog.setMaximumSize(QSize(480, 270))
        CalibrationComplete_Dialog.setStyleSheet(u"")
        CalibrationComplete_Dialog.setModal(True)
        self.CalibrationComplete_OK_PushButton = QPushButton(CalibrationComplete_Dialog)
        self.CalibrationComplete_OK_PushButton.setObjectName(u"CalibrationComplete_OK_PushButton")
        self.CalibrationComplete_OK_PushButton.setGeometry(QRect(30, 140, 421, 111))
        sizePolicy = QSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        sizePolicy.setHorizontalStretch(0)
        sizePolicy.setVerticalStretch(0)
        sizePolicy.setHeightForWidth(self.CalibrationComplete_OK_PushButton.sizePolicy().hasHeightForWidth())
        self.CalibrationComplete_OK_PushButton.setSizePolicy(sizePolicy)
        self.CalibrationComplete_OK_PushButton.setStyleSheet(u"QPushButton#CalibrationComplete_OK_PushButton {\n"
"    border-radius: 10px;\n"
"}")
        self.CalibrationCompleteBG_Label = QLabel(CalibrationComplete_Dialog)
        self.CalibrationCompleteBG_Label.setObjectName(u"CalibrationCompleteBG_Label")
        self.CalibrationCompleteBG_Label.setGeometry(QRect(0, 0, 480, 270))
        self.CalibrationCompleteBG_Label.setStyleSheet(u"QWidget#CalibrationCompleteBG_Label {\n"
"    border-image: url(IMAGE_PATH/CalibrationComplete_Background.png) 0 0 0 0 stretch stretch;\n"
"}")
        self.CalibrationCompleteBG_Label.raise_()
        self.CalibrationComplete_OK_PushButton.raise_()

        self.retranslateUi(CalibrationComplete_Dialog)

        QMetaObject.connectSlotsByName(CalibrationComplete_Dialog)
    # setupUi

    def retranslateUi(self, CalibrationComplete_Dialog):
        CalibrationComplete_Dialog.setWindowTitle(QCoreApplication.translate("CalibrationComplete_Dialog", u"Dialog", None))
        self.CalibrationComplete_OK_PushButton.setText("")
        self.CalibrationCompleteBG_Label.setText("")
    # retranslateUi

