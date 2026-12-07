# -*- coding: utf-8 -*-

################################################################################
## Form generated from reading UI file 'CSVSaved_Message.ui'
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

class Ui_CSVSaved_Dialog(object):
    def setupUi(self, CSVSaved_Dialog):
        if not CSVSaved_Dialog.objectName():
            CSVSaved_Dialog.setObjectName(u"CSVSaved_Dialog")
        CSVSaved_Dialog.setWindowModality(Qt.WindowModality.WindowModal)
        CSVSaved_Dialog.resize(480, 270)
        sizePolicy = QSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        sizePolicy.setHorizontalStretch(0)
        sizePolicy.setVerticalStretch(0)
        sizePolicy.setHeightForWidth(CSVSaved_Dialog.sizePolicy().hasHeightForWidth())
        CSVSaved_Dialog.setSizePolicy(sizePolicy)
        CSVSaved_Dialog.setMinimumSize(QSize(480, 270))
        CSVSaved_Dialog.setMaximumSize(QSize(480, 270))
        CSVSaved_Dialog.setStyleSheet(u"")
        CSVSaved_Dialog.setModal(True)
        self.CSVSaved_OK_PushButton = QPushButton(CSVSaved_Dialog)
        self.CSVSaved_OK_PushButton.setObjectName(u"CSVSaved_OK_PushButton")
        self.CSVSaved_OK_PushButton.setGeometry(QRect(30, 135, 421, 111))
        sizePolicy.setHeightForWidth(self.CSVSaved_OK_PushButton.sizePolicy().hasHeightForWidth())
        self.CSVSaved_OK_PushButton.setSizePolicy(sizePolicy)
        self.CSVSaved_OK_PushButton.setStyleSheet(u"QPushButton#CSVSaved_OK_PushButton {\n"
"    border-radius: 10px;\n"
"}")
        self.CSVSavedBG_Label = QLabel(CSVSaved_Dialog)
        self.CSVSavedBG_Label.setObjectName(u"CSVSavedBG_Label")
        self.CSVSavedBG_Label.setGeometry(QRect(0, 0, 480, 270))
        self.CSVSavedBG_Label.setStyleSheet(u"QWidget#CSVSavedBG_Label {\n"
"    border-image: url(IMAGE_PATH/CSVSaved_Background.png) 0 0 0 0 stretch stretch;\n"
"}")
        self.CSVSavedBG_Label.raise_()
        self.CSVSaved_OK_PushButton.raise_()

        self.retranslateUi(CSVSaved_Dialog)

        QMetaObject.connectSlotsByName(CSVSaved_Dialog)
    # setupUi

    def retranslateUi(self, CSVSaved_Dialog):
        CSVSaved_Dialog.setWindowTitle(QCoreApplication.translate("CSVSaved_Dialog", u"Dialog", None))
        self.CSVSaved_OK_PushButton.setText("")
        self.CSVSavedBG_Label.setText("")
    # retranslateUi

