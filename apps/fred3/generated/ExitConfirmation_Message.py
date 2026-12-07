# -*- coding: utf-8 -*-

################################################################################
## Form generated from reading UI file 'ExitConfirmation_Message.ui'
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

class Ui_ExitConfirmation_Dialog(object):
    def setupUi(self, ExitConfirmation_Dialog):
        if not ExitConfirmation_Dialog.objectName():
            ExitConfirmation_Dialog.setObjectName(u"ExitConfirmation_Dialog")
        ExitConfirmation_Dialog.setWindowModality(Qt.WindowModality.WindowModal)
        ExitConfirmation_Dialog.resize(480, 270)
        sizePolicy = QSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        sizePolicy.setHorizontalStretch(0)
        sizePolicy.setVerticalStretch(0)
        sizePolicy.setHeightForWidth(ExitConfirmation_Dialog.sizePolicy().hasHeightForWidth())
        ExitConfirmation_Dialog.setSizePolicy(sizePolicy)
        ExitConfirmation_Dialog.setMinimumSize(QSize(480, 270))
        ExitConfirmation_Dialog.setMaximumSize(QSize(480, 270))
        ExitConfirmation_Dialog.setStyleSheet(u"")
        ExitConfirmation_Dialog.setModal(True)
        self.ExitConfirmation_EXIT_PushButton = QPushButton(ExitConfirmation_Dialog)
        self.ExitConfirmation_EXIT_PushButton.setObjectName(u"ExitConfirmation_EXIT_PushButton")
        self.ExitConfirmation_EXIT_PushButton.setGeometry(QRect(20, 115, 211, 121))
        sizePolicy.setHeightForWidth(self.ExitConfirmation_EXIT_PushButton.sizePolicy().hasHeightForWidth())
        self.ExitConfirmation_EXIT_PushButton.setSizePolicy(sizePolicy)
        self.ExitConfirmation_EXIT_PushButton.setStyleSheet(u"QPushButton#ExitConfirmation_EXIT_PushButton {\n"
"    border-radius: 10px;\n"
"}")
        self.ExitConfirmation_CANCEL_PushButton = QPushButton(ExitConfirmation_Dialog)
        self.ExitConfirmation_CANCEL_PushButton.setObjectName(u"ExitConfirmation_CANCEL_PushButton")
        self.ExitConfirmation_CANCEL_PushButton.setGeometry(QRect(250, 120, 211, 111))
        sizePolicy.setHeightForWidth(self.ExitConfirmation_CANCEL_PushButton.sizePolicy().hasHeightForWidth())
        self.ExitConfirmation_CANCEL_PushButton.setSizePolicy(sizePolicy)
        self.ExitConfirmation_CANCEL_PushButton.setStyleSheet(u"QPushButton#ExitConfirmation_CANCEL_PushButton {\n"
"    border-radius: 10px;\n"
"}")
        self.ExitConfirmationBG_Label = QLabel(ExitConfirmation_Dialog)
        self.ExitConfirmationBG_Label.setObjectName(u"ExitConfirmationBG_Label")
        self.ExitConfirmationBG_Label.setGeometry(QRect(0, 0, 480, 270))
        self.ExitConfirmationBG_Label.setStyleSheet(u"QWidget#ExitConfirmationBG_Label {\n"
"    border-image: url(IMAGE_PATH/ExitConfirmation_Background.png) 0 0 0 0 stretch stretch;\n"
"}\n"
"")
        self.ExitConfirmationBG_Label.raise_()
        self.ExitConfirmation_EXIT_PushButton.raise_()
        self.ExitConfirmation_CANCEL_PushButton.raise_()

        self.retranslateUi(ExitConfirmation_Dialog)

        QMetaObject.connectSlotsByName(ExitConfirmation_Dialog)
    # setupUi

    def retranslateUi(self, ExitConfirmation_Dialog):
        ExitConfirmation_Dialog.setWindowTitle(QCoreApplication.translate("ExitConfirmation_Dialog", u"Dialog", None))
        self.ExitConfirmation_EXIT_PushButton.setText("")
        self.ExitConfirmation_CANCEL_PushButton.setText("")
        self.ExitConfirmationBG_Label.setText("")
    # retranslateUi

