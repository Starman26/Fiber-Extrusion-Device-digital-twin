# -*- coding: utf-8 -*-

################################################################################
## Form generated from reading UI file 'CalibrationConfirmation_Message.ui'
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

class Ui_CalibrationConfirmation_Dialog(object):
    def setupUi(self, CalibrationConfirmation_Dialog):
        if not CalibrationConfirmation_Dialog.objectName():
            CalibrationConfirmation_Dialog.setObjectName(u"CalibrationConfirmation_Dialog")
        CalibrationConfirmation_Dialog.resize(480, 270)
        self.CalibrationConfirmationBG_Label = QLabel(CalibrationConfirmation_Dialog)
        self.CalibrationConfirmationBG_Label.setObjectName(u"CalibrationConfirmationBG_Label")
        self.CalibrationConfirmationBG_Label.setGeometry(QRect(0, 0, 480, 270))
        self.CalibrationConfirmationBG_Label.setStyleSheet(u"QWidget#CalibrationConfirmationBG_Label {\n"
"    border-image: url(IMAGE_PATH/CalibrationConfirmation_Background.png) 0 0 0 0 stretch stretch;\n"
"}\n"
"")
        self.CalibrationConfirmation_YES_PushButton = QPushButton(CalibrationConfirmation_Dialog)
        self.CalibrationConfirmation_YES_PushButton.setObjectName(u"CalibrationConfirmation_YES_PushButton")
        self.CalibrationConfirmation_YES_PushButton.setGeometry(QRect(20, 115, 211, 121))
        sizePolicy = QSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        sizePolicy.setHorizontalStretch(0)
        sizePolicy.setVerticalStretch(0)
        sizePolicy.setHeightForWidth(self.CalibrationConfirmation_YES_PushButton.sizePolicy().hasHeightForWidth())
        self.CalibrationConfirmation_YES_PushButton.setSizePolicy(sizePolicy)
        self.CalibrationConfirmation_YES_PushButton.setStyleSheet(u"QPushButton#CalibrationConfirmation_YES_PushButton {\n"
"    border-radius: 10px;\n"
"}")
        self.CalibrationConfirmation_NO_PushButton = QPushButton(CalibrationConfirmation_Dialog)
        self.CalibrationConfirmation_NO_PushButton.setObjectName(u"CalibrationConfirmation_NO_PushButton")
        self.CalibrationConfirmation_NO_PushButton.setGeometry(QRect(250, 120, 211, 111))
        sizePolicy.setHeightForWidth(self.CalibrationConfirmation_NO_PushButton.sizePolicy().hasHeightForWidth())
        self.CalibrationConfirmation_NO_PushButton.setSizePolicy(sizePolicy)
        self.CalibrationConfirmation_NO_PushButton.setStyleSheet(u"QPushButton#CalibrationConfirmation_NO_PushButton {\n"
"    border-radius: 10px;\n"
"}")

        self.retranslateUi(CalibrationConfirmation_Dialog)

        QMetaObject.connectSlotsByName(CalibrationConfirmation_Dialog)
    # setupUi

    def retranslateUi(self, CalibrationConfirmation_Dialog):
        CalibrationConfirmation_Dialog.setWindowTitle(QCoreApplication.translate("CalibrationConfirmation_Dialog", u"Dialog", None))
        self.CalibrationConfirmationBG_Label.setText("")
        self.CalibrationConfirmation_YES_PushButton.setText("")
        self.CalibrationConfirmation_NO_PushButton.setText("")
    # retranslateUi

