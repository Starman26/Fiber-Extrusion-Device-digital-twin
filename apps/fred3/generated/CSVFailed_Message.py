# -*- coding: utf-8 -*-

################################################################################
## Form generated from reading UI file 'CSVFailed_Message.ui'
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

class Ui_CSVFailed_Dialog(object):
    def setupUi(self, CSVFailed_Dialog):
        if not CSVFailed_Dialog.objectName():
            CSVFailed_Dialog.setObjectName(u"CSVFailed_Dialog")
        CSVFailed_Dialog.setWindowModality(Qt.WindowModality.WindowModal)
        CSVFailed_Dialog.resize(480, 270)
        sizePolicy = QSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        sizePolicy.setHorizontalStretch(0)
        sizePolicy.setVerticalStretch(0)
        sizePolicy.setHeightForWidth(CSVFailed_Dialog.sizePolicy().hasHeightForWidth())
        CSVFailed_Dialog.setSizePolicy(sizePolicy)
        CSVFailed_Dialog.setMinimumSize(QSize(480, 270))
        CSVFailed_Dialog.setMaximumSize(QSize(480, 270))
        CSVFailed_Dialog.setStyleSheet(u"")
        CSVFailed_Dialog.setModal(True)
        self.CSVFailed_OK_PushButton = QPushButton(CSVFailed_Dialog)
        self.CSVFailed_OK_PushButton.setObjectName(u"CSVFailed_OK_PushButton")
        self.CSVFailed_OK_PushButton.setGeometry(QRect(30, 135, 421, 111))
        self.CSVFailed_OK_PushButton.setStyleSheet(u"QPushButton#CSVFailed_OK_PushButton {\n"
"    border-radius: 10px;\n"
"}")
        self.CSVFailedBG_Label = QLabel(CSVFailed_Dialog)
        self.CSVFailedBG_Label.setObjectName(u"CSVFailedBG_Label")
        self.CSVFailedBG_Label.setGeometry(QRect(0, 0, 480, 270))
        self.CSVFailedBG_Label.setStyleSheet(u"QWidget#CSVFailedBG_Label {\n"
"    border-image: url(IMAGE_PATH/CSVFailed_Background.png) 0 0 0 0 stretch stretch;\n"
"}")
        self.CSVFailedBG_Label.raise_()
        self.CSVFailed_OK_PushButton.raise_()

        self.retranslateUi(CSVFailed_Dialog)

        QMetaObject.connectSlotsByName(CSVFailed_Dialog)
    # setupUi

    def retranslateUi(self, CSVFailed_Dialog):
        CSVFailed_Dialog.setWindowTitle(QCoreApplication.translate("CSVFailed_Dialog", u"Dialog", None))
        self.CSVFailed_OK_PushButton.setText("")
        self.CSVFailedBG_Label.setText("")
    # retranslateUi

