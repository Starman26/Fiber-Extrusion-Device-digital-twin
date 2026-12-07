# -*- coding: utf-8 -*-

################################################################################
## Form generated from reading UI file 'PleaseConnect_Message.ui'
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

class Ui_PleaseConnect_Dialog(object):
    def setupUi(self, PleaseConnect_Dialog):
        if not PleaseConnect_Dialog.objectName():
            PleaseConnect_Dialog.setObjectName(u"PleaseConnect_Dialog")
        PleaseConnect_Dialog.setWindowModality(Qt.WindowModality.WindowModal)
        PleaseConnect_Dialog.resize(480, 270)
        sizePolicy = QSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        sizePolicy.setHorizontalStretch(0)
        sizePolicy.setVerticalStretch(0)
        sizePolicy.setHeightForWidth(PleaseConnect_Dialog.sizePolicy().hasHeightForWidth())
        PleaseConnect_Dialog.setSizePolicy(sizePolicy)
        PleaseConnect_Dialog.setMinimumSize(QSize(480, 270))
        PleaseConnect_Dialog.setMaximumSize(QSize(480, 270))
        PleaseConnect_Dialog.setStyleSheet(u"")
        PleaseConnect_Dialog.setModal(True)
        self.PleaseConnect_OK_PushButton = QPushButton(PleaseConnect_Dialog)
        self.PleaseConnect_OK_PushButton.setObjectName(u"PleaseConnect_OK_PushButton")
        self.PleaseConnect_OK_PushButton.setGeometry(QRect(30, 140, 421, 111))
        sizePolicy.setHeightForWidth(self.PleaseConnect_OK_PushButton.sizePolicy().hasHeightForWidth())
        self.PleaseConnect_OK_PushButton.setSizePolicy(sizePolicy)
        self.PleaseConnect_OK_PushButton.setStyleSheet(u"QPushButton#PleaseConnect_OK_PushButton {\n"
"    border-radius: 10px;\n"
"}")
        self.PleaseConnectBG_Label = QLabel(PleaseConnect_Dialog)
        self.PleaseConnectBG_Label.setObjectName(u"PleaseConnectBG_Label")
        self.PleaseConnectBG_Label.setGeometry(QRect(0, 0, 480, 270))
        self.PleaseConnectBG_Label.setStyleSheet(u"QWidget#PleaseConnectBG_Label {\n"
"    border-image: url(IMAGE_PATH/PleaseConnect_Background.png) 0 0 0 0 stretch stretch;\n"
"}")
        self.PleaseConnectBG_Label.raise_()
        self.PleaseConnect_OK_PushButton.raise_()

        self.retranslateUi(PleaseConnect_Dialog)

        QMetaObject.connectSlotsByName(PleaseConnect_Dialog)
    # setupUi

    def retranslateUi(self, PleaseConnect_Dialog):
        PleaseConnect_Dialog.setWindowTitle(QCoreApplication.translate("PleaseConnect_Dialog", u"Dialog", None))
        self.PleaseConnect_OK_PushButton.setText("")
        self.PleaseConnectBG_Label.setText("")
    # retranslateUi

