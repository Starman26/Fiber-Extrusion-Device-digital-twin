# -*- coding: utf-8 -*-

################################################################################
## Form generated from reading UI file 'FrED.ui'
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
from PySide6.QtWidgets import (QAbstractSpinBox, QApplication, QDoubleSpinBox, QLabel,
    QMainWindow, QMenuBar, QProgressBar, QPushButton,
    QRadioButton, QSizePolicy, QSpinBox, QStackedWidget,
    QStatusBar, QWidget)
#import FrED_GUI_Resources_rc

class Ui_MainWindow(object):
    def setupUi(self, MainWindow):
        if not MainWindow.objectName():
            MainWindow.setObjectName(u"MainWindow")
        MainWindow.resize(1920, 1134)
        sizePolicy = QSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        sizePolicy.setHorizontalStretch(0)
        sizePolicy.setVerticalStretch(0)
        sizePolicy.setHeightForWidth(MainWindow.sizePolicy().hasHeightForWidth())
        MainWindow.setSizePolicy(sizePolicy)
        MainWindow.setMinimumSize(QSize(960, 567))
        MainWindow.setMaximumSize(QSize(1920, 1134))
        self.centralwidget = QWidget(MainWindow)
        self.centralwidget.setObjectName(u"centralwidget")
        sizePolicy.setHeightForWidth(self.centralwidget.sizePolicy().hasHeightForWidth())
        self.centralwidget.setSizePolicy(sizePolicy)
        self.centralwidget.setMinimumSize(QSize(960, 540))
        self.centralwidget.setMaximumSize(QSize(1920, 1080))
        self.centralwidget.setStyleSheet(u"")
        self.stackedWidget = QStackedWidget(self.centralwidget)
        self.stackedWidget.setObjectName(u"stackedWidget")
        self.stackedWidget.setGeometry(QRect(0, 0, 1920, 1080))
        sizePolicy.setHeightForWidth(self.stackedWidget.sizePolicy().hasHeightForWidth())
        self.stackedWidget.setSizePolicy(sizePolicy)
        self.stackedWidget.setMinimumSize(QSize(960, 540))
        self.stackedWidget.setMaximumSize(QSize(1920, 1080))
        self.stackedWidget.setStyleSheet(u"")
        self.A_MainPage = QWidget()
        self.A_MainPage.setObjectName(u"A_MainPage")
        sizePolicy.setHeightForWidth(self.A_MainPage.sizePolicy().hasHeightForWidth())
        self.A_MainPage.setSizePolicy(sizePolicy)
        self.A_MainPage.setMinimumSize(QSize(960, 540))
        self.A_MainPage.setMaximumSize(QSize(1920, 1080))
        self.A_MainPage.setStyleSheet(u"")
        self.SystemStatus_Label = QLabel(self.A_MainPage)
        self.SystemStatus_Label.setObjectName(u"SystemStatus_Label")
        self.SystemStatus_Label.setGeometry(QRect(37, 110, 221, 71))
        sizePolicy.setHeightForWidth(self.SystemStatus_Label.sizePolicy().hasHeightForWidth())
        self.SystemStatus_Label.setSizePolicy(sizePolicy)
        self.SystemStatus_Label.setStyleSheet(u"QLabel#SystemStatus_Label {\n"
"    border-image: url(IMAGE_PATH/SystemStatus_Down.png) 0 0 0 0 stretch stretch;\n"
"}")
        self.StatusCamera_Label = QLabel(self.A_MainPage)
        self.StatusCamera_Label.setObjectName(u"StatusCamera_Label")
        self.StatusCamera_Label.setGeometry(QRect(273, 119, 131, 51))
        sizePolicy.setHeightForWidth(self.StatusCamera_Label.sizePolicy().hasHeightForWidth())
        self.StatusCamera_Label.setSizePolicy(sizePolicy)
        self.StatusCamera_Label.setStyleSheet(u"QLabel#StatusCamera_Label {\n"
"    border-image: url(IMAGE_PATH/StatusCamera_Down.png) 0 0 0 0 stretch stretch;\n"
"}")
        self.StatusESP32_Label = QLabel(self.A_MainPage)
        self.StatusESP32_Label.setObjectName(u"StatusESP32_Label")
        self.StatusESP32_Label.setGeometry(QRect(411, 119, 131, 51))
        sizePolicy.setHeightForWidth(self.StatusESP32_Label.sizePolicy().hasHeightForWidth())
        self.StatusESP32_Label.setSizePolicy(sizePolicy)
        self.StatusESP32_Label.setStyleSheet(u"QLabel#StatusESP32_Label {\n"
"    border-image: url(IMAGE_PATH/SatusESP32_Down.png) 0 0 0 0 stretch stretch;\n"
"}")
        self.Calibration_PushButton = QPushButton(self.A_MainPage)
        self.Calibration_PushButton.setObjectName(u"Calibration_PushButton")
        self.Calibration_PushButton.setGeometry(QRect(39, 206, 201, 81))
        sizePolicy.setHeightForWidth(self.Calibration_PushButton.sizePolicy().hasHeightForWidth())
        self.Calibration_PushButton.setSizePolicy(sizePolicy)
        self.Calibration_PushButton.setStyleSheet(u"QPushButton#Calibration_PushButton {\n"
"    border-radius: 10px;\n"
"}")
        self.SaveCSV_PushButton = QPushButton(self.A_MainPage)
        self.SaveCSV_PushButton.setObjectName(u"SaveCSV_PushButton")
        self.SaveCSV_PushButton.setGeometry(QRect(258, 206, 201, 81))
        sizePolicy.setHeightForWidth(self.SaveCSV_PushButton.sizePolicy().hasHeightForWidth())
        self.SaveCSV_PushButton.setSizePolicy(sizePolicy)
        self.SaveCSV_PushButton.setStyleSheet(u"QPushButton#SaveCSV_PushButton {\n"
"    border-radius: 10px;\n"
"}")
        self.ExtruderPlay_Label = QLabel(self.A_MainPage)
        self.ExtruderPlay_Label.setObjectName(u"ExtruderPlay_Label")
        self.ExtruderPlay_Label.setGeometry(QRect(45, 387, 69, 69))
        sizePolicy.setHeightForWidth(self.ExtruderPlay_Label.sizePolicy().hasHeightForWidth())
        self.ExtruderPlay_Label.setSizePolicy(sizePolicy)
        self.ExtruderPlay_Label.setStyleSheet(u"QLabel#ExtruderPlay_Label {\n"
"    border-image: url(IMAGE_PATH/PlayButton.png) 0 0 0 0 stretch stretch;\n"
"}")
        self.FansPlay_Label = QLabel(self.A_MainPage)
        self.FansPlay_Label.setObjectName(u"FansPlay_Label")
        self.FansPlay_Label.setGeometry(QRect(45, 488, 69, 69))
        sizePolicy.setHeightForWidth(self.FansPlay_Label.sizePolicy().hasHeightForWidth())
        self.FansPlay_Label.setSizePolicy(sizePolicy)
        self.FansPlay_Label.setStyleSheet(u"QLabel#FansPlay_Label {\n"
"    border-image: url(IMAGE_PATH/PlayButton.png) 0 0 0 0 stretch stretch;\n"
"}")
        self.Extruder_DoubleSpinBox = QDoubleSpinBox(self.A_MainPage)
        self.Extruder_DoubleSpinBox.setObjectName(u"Extruder_DoubleSpinBox")
        self.Extruder_DoubleSpinBox.setGeometry(QRect(148, 425, 291, 31))
        sizePolicy.setHeightForWidth(self.Extruder_DoubleSpinBox.sizePolicy().hasHeightForWidth())
        self.Extruder_DoubleSpinBox.setSizePolicy(sizePolicy)
        font = QFont()
        font.setFamilies([u"Agency FB"])
        font.setBold(True)
        self.Extruder_DoubleSpinBox.setFont(font)
        self.Extruder_DoubleSpinBox.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.Extruder_DoubleSpinBox.setStyleSheet(u"QDoubleSpinBox#Extruder_DoubleSpinBox {\n"
"     color: white;\n"
"        background-color: #33383D;\n"
"\n"
"font-family: \"Agency FB\";      /* Change text type */\n"
"        font-size: 18px;           /* Change text size */\n"
" font-weight: bold;         /* Optional: Bold text */\n"
"padding: 0px;}\n"
"\n"
"QDoubleSpinBox#Extruder_DoubleSpinBox::up-button,\n"
"QDoubleSpinBox#Extruder_DoubleSpinBox::down-button {\n"
"    width: 35px;\n"
"   \n"
"}")
        self.Extruder_DoubleSpinBox.setSpecialValueText(u"")
        self.Extruder_DoubleSpinBox.setCorrectionMode(QAbstractSpinBox.CorrectionMode.CorrectToNearestValue)
        self.Extruder_DoubleSpinBox.setDecimals(2)
        self.Extruder_DoubleSpinBox.setMaximum(10.000000000000000)
        self.Extruder_DoubleSpinBox.setSingleStep(0.010000000000000)
        self.Extruder_DoubleSpinBox.setValue(0.200000000000000)
        self.ExtruderPlay_PushButton = QPushButton(self.A_MainPage)
        self.ExtruderPlay_PushButton.setObjectName(u"ExtruderPlay_PushButton")
        self.ExtruderPlay_PushButton.setGeometry(QRect(44, 388, 71, 70))
        sizePolicy.setHeightForWidth(self.ExtruderPlay_PushButton.sizePolicy().hasHeightForWidth())
        self.ExtruderPlay_PushButton.setSizePolicy(sizePolicy)
        self.ExtruderPlay_PushButton.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.ExtruderPlay_PushButton.setStyleSheet(u"QPushButton#ExtruderPlay_PushButton {\n"
"    border-radius: 10px;\n"
"}")
        self.FansPlay_PushButton = QPushButton(self.A_MainPage)
        self.FansPlay_PushButton.setObjectName(u"FansPlay_PushButton")
        self.FansPlay_PushButton.setGeometry(QRect(40, 480, 81, 81))
        sizePolicy.setHeightForWidth(self.FansPlay_PushButton.sizePolicy().hasHeightForWidth())
        self.FansPlay_PushButton.setSizePolicy(sizePolicy)
        self.FansPlay_PushButton.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.FansPlay_PushButton.setStyleSheet(u"QPushButton#FansPlay_PushButton {\n"
"    border-radius: 10px;\n"
"}")
        self.ExtruderText_Label = QLabel(self.A_MainPage)
        self.ExtruderText_Label.setObjectName(u"ExtruderText_Label")
        self.ExtruderText_Label.setGeometry(QRect(151, 384, 231, 31))
        sizePolicy.setHeightForWidth(self.ExtruderText_Label.sizePolicy().hasHeightForWidth())
        self.ExtruderText_Label.setSizePolicy(sizePolicy)
        self.ExtruderText_Label.setFont(font)
        self.ExtruderText_Label.setStyleSheet(u"QLabel#ExtruderText_Label {\n"
"font-family: \"Agency FB\";      /* Change text type */\n"
"        font-size: 21.5px;           /* Change text size */\n"
" font-weight: bold;         /* Optional: Bold text */\n"
"color: white;\n"
"}")
        self.Fans_SpinBox = QSpinBox(self.A_MainPage)
        self.Fans_SpinBox.setObjectName(u"Fans_SpinBox")
        self.Fans_SpinBox.setGeometry(QRect(147, 526, 291, 31))
        self.Fans_SpinBox.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.Fans_SpinBox.setStyleSheet(u"QSpinBox#Fans_SpinBox {\n"
"     color: white;\n"
"        background-color: #33383D;\n"
"\n"
"font-family: \"Agency FB\";      /* Change text type */\n"
"        font-size: 18px;           /* Change text size */\n"
" font-weight: bold;         /* Optional: Bold text */\n"
"padding: 0px;}\n"
"\n"
"QSpinBox#Fans_SpinBox::up-button,\n"
"QSpinBox#Fans_SpinBox::down-button {\n"
"    width: 35px;\n"
"   \n"
"}")
        self.Fans_SpinBox.setMaximum(100)
        self.Fans_SpinBox.setValue(65)
        self.FansText_Label = QLabel(self.A_MainPage)
        self.FansText_Label.setObjectName(u"FansText_Label")
        self.FansText_Label.setGeometry(QRect(151, 484, 231, 31))
        sizePolicy.setHeightForWidth(self.FansText_Label.sizePolicy().hasHeightForWidth())
        self.FansText_Label.setSizePolicy(sizePolicy)
        self.FansText_Label.setFont(font)
        self.FansText_Label.setStyleSheet(u"QLabel#FansText_Label {\n"
"font-family: \"Agency FB\";      /* Change text type */\n"
"        font-size: 21.5px;           /* Change text size */\n"
" font-weight: bold;         /* Optional: Bold text */\n"
"color: white;\n"
"}")
        self.DiameterPlay_Label = QLabel(self.A_MainPage)
        self.DiameterPlay_Label.setObjectName(u"DiameterPlay_Label")
        self.DiameterPlay_Label.setGeometry(QRect(522, 365, 69, 69))
        sizePolicy.setHeightForWidth(self.DiameterPlay_Label.sizePolicy().hasHeightForWidth())
        self.DiameterPlay_Label.setSizePolicy(sizePolicy)
        self.DiameterPlay_Label.setStyleSheet(u"QLabel#DiameterPlay_Label {\n"
"    border-image: url(IMAGE_PATH/InactivePlayButton.png) 0 0 0 0 stretch stretch;\n"
"}")
        self.DiameterPlay_PushButton = QPushButton(self.A_MainPage)
        self.DiameterPlay_PushButton.setObjectName(u"DiameterPlay_PushButton")
        self.DiameterPlay_PushButton.setEnabled(False)
        self.DiameterPlay_PushButton.setGeometry(QRect(521, 366, 71, 70))
        sizePolicy.setHeightForWidth(self.DiameterPlay_PushButton.sizePolicy().hasHeightForWidth())
        self.DiameterPlay_PushButton.setSizePolicy(sizePolicy)
        self.DiameterPlay_PushButton.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.DiameterPlay_PushButton.setStyleSheet(u"QPushButton#DiameterPlay_PushButton {\n"
"    border-radius: 10px;\n"
"}")
        self.Diameter_DoubleSpinBox = QDoubleSpinBox(self.A_MainPage)
        self.Diameter_DoubleSpinBox.setObjectName(u"Diameter_DoubleSpinBox")
        self.Diameter_DoubleSpinBox.setGeometry(QRect(624, 404, 291, 31))
        sizePolicy.setHeightForWidth(self.Diameter_DoubleSpinBox.sizePolicy().hasHeightForWidth())
        self.Diameter_DoubleSpinBox.setSizePolicy(sizePolicy)
        self.Diameter_DoubleSpinBox.setFont(font)
        self.Diameter_DoubleSpinBox.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.Diameter_DoubleSpinBox.setStyleSheet(u"QDoubleSpinBox#Diameter_DoubleSpinBox {\n"
"     color: #33383D;\n"
"        background-color: #131517;\n"
"\n"
"font-family: \"Agency FB\";      /* Change text type */\n"
"        font-size: 18px;           /* Change text size */\n"
" font-weight: bold;         /* Optional: Bold text */\n"
"padding: 0px;\n"
"}\n"
"\n"
"QDoubleSpinBox#Diameter_DoubleSpinBox::up-button,\n"
"QDoubleSpinBox#Diameter_DoubleSpinBox::down-button {\n"
"    width: 35px;\n"
"   \n"
"}")
        self.Diameter_DoubleSpinBox.setSpecialValueText(u"")
        self.Diameter_DoubleSpinBox.setCorrectionMode(QAbstractSpinBox.CorrectionMode.CorrectToNearestValue)
        self.Diameter_DoubleSpinBox.setDecimals(2)
        self.Diameter_DoubleSpinBox.setMaximum(10.000000000000000)
        self.Diameter_DoubleSpinBox.setSingleStep(0.010000000000000)
        self.Diameter_DoubleSpinBox.setValue(0.400000000000000)
        self.DiameterText_Label = QLabel(self.A_MainPage)
        self.DiameterText_Label.setObjectName(u"DiameterText_Label")
        self.DiameterText_Label.setGeometry(QRect(629, 362, 231, 31))
        sizePolicy.setHeightForWidth(self.DiameterText_Label.sizePolicy().hasHeightForWidth())
        self.DiameterText_Label.setSizePolicy(sizePolicy)
        self.DiameterText_Label.setFont(font)
        self.DiameterText_Label.setStyleSheet(u"QLabel#DiameterText_Label {\n"
"font-family: \"Agency FB\";      /* Change text type */\n"
"        font-size: 21.5px;           /* Change text size */\n"
" font-weight: bold;         /* Optional: Bold text */\n"
"color: #33383D;\n"
"}")
        self.DiameterKp_DoubleSpinBox = QDoubleSpinBox(self.A_MainPage)
        self.DiameterKp_DoubleSpinBox.setObjectName(u"DiameterKp_DoubleSpinBox")
        self.DiameterKp_DoubleSpinBox.setGeometry(QRect(523, 520, 121, 31))
        sizePolicy.setHeightForWidth(self.DiameterKp_DoubleSpinBox.sizePolicy().hasHeightForWidth())
        self.DiameterKp_DoubleSpinBox.setSizePolicy(sizePolicy)
        self.DiameterKp_DoubleSpinBox.setFont(font)
        self.DiameterKp_DoubleSpinBox.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.DiameterKp_DoubleSpinBox.setStyleSheet(u"QDoubleSpinBox#DiameterKp_DoubleSpinBox {\n"
"     color: #33383D;\n"
"        background-color: #131517;\n"
"\n"
"font-family: \"Agency FB\";      /* Change text type */\n"
"        font-size: 18px;           /* Change text size */\n"
" font-weight: bold;         /* Optional: Bold text */\n"
"padding: 0px;\n"
"}\n"
"\n"
"QDoubleSpinBox#DiameterKp_DoubleSpinBox::up-button,\n"
"QDoubleSpinBox#DiameterKp_DoubleSpinBox::down-button {\n"
"    width: 35px;\n"
"   \n"
"}")
        self.DiameterKp_DoubleSpinBox.setSpecialValueText(u"")
        self.DiameterKp_DoubleSpinBox.setCorrectionMode(QAbstractSpinBox.CorrectionMode.CorrectToNearestValue)
        self.DiameterKp_DoubleSpinBox.setDecimals(3)
        self.DiameterKp_DoubleSpinBox.setMaximum(10.000000000000000)
        self.DiameterKp_DoubleSpinBox.setSingleStep(0.010000000000000)
        self.DiameterKp_DoubleSpinBox.setValue(0.400000000000000)
        self.DiameterKpText_Label = QLabel(self.A_MainPage)
        self.DiameterKpText_Label.setObjectName(u"DiameterKpText_Label")
        self.DiameterKpText_Label.setGeometry(QRect(529, 478, 101, 31))
        sizePolicy.setHeightForWidth(self.DiameterKpText_Label.sizePolicy().hasHeightForWidth())
        self.DiameterKpText_Label.setSizePolicy(sizePolicy)
        self.DiameterKpText_Label.setFont(font)
        self.DiameterKpText_Label.setStyleSheet(u"QLabel#DiameterKpText_Label{\n"
"font-family: \"Agency FB\";      /* Change text type */\n"
"        font-size: 21.5px;           /* Change text size */\n"
" font-weight: bold;         /* Optional: Bold text */\n"
"color: #33383D;\n"
"}")
        self.DiameterKi_DoubleSpinBox = QDoubleSpinBox(self.A_MainPage)
        self.DiameterKi_DoubleSpinBox.setObjectName(u"DiameterKi_DoubleSpinBox")
        self.DiameterKi_DoubleSpinBox.setGeometry(QRect(660, 520, 121, 31))
        sizePolicy.setHeightForWidth(self.DiameterKi_DoubleSpinBox.sizePolicy().hasHeightForWidth())
        self.DiameterKi_DoubleSpinBox.setSizePolicy(sizePolicy)
        self.DiameterKi_DoubleSpinBox.setFont(font)
        self.DiameterKi_DoubleSpinBox.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.DiameterKi_DoubleSpinBox.setStyleSheet(u"QDoubleSpinBox#DiameterKi_DoubleSpinBox {\n"
"     color: #33383D;\n"
"        background-color: #131517;\n"
"\n"
"font-family: \"Agency FB\";      /* Change text type */\n"
"        font-size: 18px;           /* Change text size */\n"
" font-weight: bold;         /* Optional: Bold text */\n"
"padding: 0px;\n"
"}\n"
"\n"
"QDoubleSpinBox#DiameterKi_DoubleSpinBox::up-button,\n"
"QDoubleSpinBox#DiameterKi_DoubleSpinBox::down-button {\n"
"    width: 35px;\n"
"   \n"
"}")
        self.DiameterKi_DoubleSpinBox.setSpecialValueText(u"")
        self.DiameterKi_DoubleSpinBox.setCorrectionMode(QAbstractSpinBox.CorrectionMode.CorrectToNearestValue)
        self.DiameterKi_DoubleSpinBox.setDecimals(3)
        self.DiameterKi_DoubleSpinBox.setMaximum(10.000000000000000)
        self.DiameterKi_DoubleSpinBox.setSingleStep(0.010000000000000)
        self.DiameterKi_DoubleSpinBox.setValue(0.400000000000000)
        self.DiameterKiText_Label = QLabel(self.A_MainPage)
        self.DiameterKiText_Label.setObjectName(u"DiameterKiText_Label")
        self.DiameterKiText_Label.setGeometry(QRect(666, 478, 101, 31))
        sizePolicy.setHeightForWidth(self.DiameterKiText_Label.sizePolicy().hasHeightForWidth())
        self.DiameterKiText_Label.setSizePolicy(sizePolicy)
        self.DiameterKiText_Label.setFont(font)
        self.DiameterKiText_Label.setStyleSheet(u"QLabel#DiameterKiText_Label{\n"
"font-family: \"Agency FB\";      /* Change text type */\n"
"        font-size: 21.5px;           /* Change text size */\n"
" font-weight: bold;         /* Optional: Bold text */\n"
"color: #33383D;\n"
"}")
        self.DiameterKd_DoubleSpinBox = QDoubleSpinBox(self.A_MainPage)
        self.DiameterKd_DoubleSpinBox.setObjectName(u"DiameterKd_DoubleSpinBox")
        self.DiameterKd_DoubleSpinBox.setGeometry(QRect(795, 520, 121, 31))
        sizePolicy.setHeightForWidth(self.DiameterKd_DoubleSpinBox.sizePolicy().hasHeightForWidth())
        self.DiameterKd_DoubleSpinBox.setSizePolicy(sizePolicy)
        self.DiameterKd_DoubleSpinBox.setFont(font)
        self.DiameterKd_DoubleSpinBox.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.DiameterKd_DoubleSpinBox.setStyleSheet(u"QDoubleSpinBox#DiameterKd_DoubleSpinBox {\n"
"     color: #33383D;\n"
"        background-color: #131517;\n"
"\n"
"font-family: \"Agency FB\";      /* Change text type */\n"
"        font-size: 18px;           /* Change text size */\n"
" font-weight: bold;         /* Optional: Bold text */\n"
"padding: 0px;\n"
"}\n"
"\n"
"QDoubleSpinBox#DiameterKd_DoubleSpinBox::up-button,\n"
"QDoubleSpinBox#DiameterKd_DoubleSpinBox::down-button {\n"
"    width: 35px;\n"
"   \n"
"}")
        self.DiameterKd_DoubleSpinBox.setSpecialValueText(u"")
        self.DiameterKd_DoubleSpinBox.setCorrectionMode(QAbstractSpinBox.CorrectionMode.CorrectToNearestValue)
        self.DiameterKd_DoubleSpinBox.setDecimals(3)
        self.DiameterKd_DoubleSpinBox.setMaximum(10.000000000000000)
        self.DiameterKd_DoubleSpinBox.setSingleStep(0.010000000000000)
        self.DiameterKd_DoubleSpinBox.setValue(0.400000000000000)
        self.DiameterKdText_Label = QLabel(self.A_MainPage)
        self.DiameterKdText_Label.setObjectName(u"DiameterKdText_Label")
        self.DiameterKdText_Label.setGeometry(QRect(801, 478, 101, 31))
        sizePolicy.setHeightForWidth(self.DiameterKdText_Label.sizePolicy().hasHeightForWidth())
        self.DiameterKdText_Label.setSizePolicy(sizePolicy)
        self.DiameterKdText_Label.setFont(font)
        self.DiameterKdText_Label.setStyleSheet(u"QLabel#DiameterKdText_Label{\n"
"font-family: \"Agency FB\";      /* Change text type */\n"
"        font-size: 21.5px;           /* Change text size */\n"
" font-weight: bold;         /* Optional: Bold text */\n"
"color: #33383D;\n"
"}")
        self.DiameterOpen_Label = QLabel(self.A_MainPage)
        self.DiameterOpen_Label.setObjectName(u"DiameterOpen_Label")
        self.DiameterOpen_Label.setGeometry(QRect(534, 269, 190, 64))
        sizePolicy.setHeightForWidth(self.DiameterOpen_Label.sizePolicy().hasHeightForWidth())
        self.DiameterOpen_Label.setSizePolicy(sizePolicy)
        self.DiameterOpen_Label.setStyleSheet(u"QLabel#DiameterOpen_Label {\n"
"    border-image: url(IMAGE_PATH/OpenLoop_Active.png) 0 0 0 0 stretch stretch;\n"
"}")
        self.DiameterClosed_Label = QLabel(self.A_MainPage)
        self.DiameterClosed_Label.setObjectName(u"DiameterClosed_Label")
        self.DiameterClosed_Label.setGeometry(QRect(725, 269, 190, 64))
        sizePolicy.setHeightForWidth(self.DiameterClosed_Label.sizePolicy().hasHeightForWidth())
        self.DiameterClosed_Label.setSizePolicy(sizePolicy)
        self.DiameterClosed_Label.setStyleSheet(u"QLabel#DiameterClosed_Label {\n"
"    border-image: url(IMAGE_PATH/ClosedLoop_Inactive.png) 0 0 0 0 stretch stretch;\n"
"}")
        self.TempClosed_Label = QLabel(self.A_MainPage)
        self.TempClosed_Label.setObjectName(u"TempClosed_Label")
        self.TempClosed_Label.setGeometry(QRect(250, 676, 190, 64))
        sizePolicy.setHeightForWidth(self.TempClosed_Label.sizePolicy().hasHeightForWidth())
        self.TempClosed_Label.setSizePolicy(sizePolicy)
        self.TempClosed_Label.setStyleSheet(u"QLabel#TempClosed_Label {\n"
"    border-image: url(IMAGE_PATH/ClosedLoop_Inactive.png) 0 0 0 0 stretch stretch;\n"
"}")
        self.TempOpen_Label = QLabel(self.A_MainPage)
        self.TempOpen_Label.setObjectName(u"TempOpen_Label")
        self.TempOpen_Label.setGeometry(QRect(59, 676, 190, 64))
        sizePolicy.setHeightForWidth(self.TempOpen_Label.sizePolicy().hasHeightForWidth())
        self.TempOpen_Label.setSizePolicy(sizePolicy)
        self.TempOpen_Label.setStyleSheet(u"QLabel#TempOpen_Label {\n"
"    border-image: url(IMAGE_PATH/OpenLoop_Active.png) 0 0 0 0 stretch stretch;\n"
"}")
        self.TempText_Label = QLabel(self.A_MainPage)
        self.TempText_Label.setObjectName(u"TempText_Label")
        self.TempText_Label.setGeometry(QRect(153, 768, 281, 31))
        sizePolicy.setHeightForWidth(self.TempText_Label.sizePolicy().hasHeightForWidth())
        self.TempText_Label.setSizePolicy(sizePolicy)
        self.TempText_Label.setFont(font)
        self.TempText_Label.setStyleSheet(u"QLabel#TempText_Label {\n"
"font-family: \"Agency FB\";      /* Change text type */\n"
"        font-size: 21.5px;           /* Change text size */\n"
" font-weight: bold;         /* Optional: Bold text */\n"
"color: #33383D;\n"
"}")
        self.Temp_SpinBox = QSpinBox(self.A_MainPage)
        self.Temp_SpinBox.setObjectName(u"Temp_SpinBox")
        self.Temp_SpinBox.setGeometry(QRect(149, 810, 291, 31))
        self.Temp_SpinBox.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.Temp_SpinBox.setStyleSheet(u"QSpinBox#Temp_SpinBox {\n"
"     color: #33383D;\n"
"        background-color: #131517;\n"
"\n"
"font-family: \"Agency FB\";      /* Change text type */\n"
"        font-size: 18px;           /* Change text size */\n"
" font-weight: bold;         /* Optional: Bold text */\n"
"padding: 0px;}\n"
"\n"
"QSpinBox#Temp_SpinBox::up-button,\n"
"QSpinBox#Temp_SpinBox::down-button {\n"
"    width: 35px;\n"
"   \n"
"}")
        self.Temp_SpinBox.setMaximum(130)
        self.Temp_SpinBox.setValue(100)
        self.TempPlay_Label = QLabel(self.A_MainPage)
        self.TempPlay_Label.setObjectName(u"TempPlay_Label")
        self.TempPlay_Label.setGeometry(QRect(47, 772, 69, 69))
        sizePolicy.setHeightForWidth(self.TempPlay_Label.sizePolicy().hasHeightForWidth())
        self.TempPlay_Label.setSizePolicy(sizePolicy)
        self.TempPlay_Label.setStyleSheet(u"QLabel#TempPlay_Label {\n"
"    border-image: url(IMAGE_PATH/InactivePlayButton.png) 0 0 0 0 stretch stretch;\n"
"}")
        self.TempPlay_PushButton = QPushButton(self.A_MainPage)
        self.TempPlay_PushButton.setObjectName(u"TempPlay_PushButton")
        self.TempPlay_PushButton.setGeometry(QRect(42, 764, 81, 81))
        sizePolicy.setHeightForWidth(self.TempPlay_PushButton.sizePolicy().hasHeightForWidth())
        self.TempPlay_PushButton.setSizePolicy(sizePolicy)
        self.TempPlay_PushButton.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.TempPlay_PushButton.setStyleSheet(u"QPushButton#TempPlay_PushButton {\n"
"    border-radius: 10px;\n"
"}")
        self.TempPWMText_Label = QLabel(self.A_MainPage)
        self.TempPWMText_Label.setObjectName(u"TempPWMText_Label")
        self.TempPWMText_Label.setGeometry(QRect(153, 865, 271, 31))
        sizePolicy.setHeightForWidth(self.TempPWMText_Label.sizePolicy().hasHeightForWidth())
        self.TempPWMText_Label.setSizePolicy(sizePolicy)
        self.TempPWMText_Label.setFont(font)
        self.TempPWMText_Label.setStyleSheet(u"QLabel#TempPWMText_Label {\n"
"font-family: \"Agency FB\";      /* Change text type */\n"
"        font-size: 21.5px;           /* Change text size */\n"
" font-weight: bold;         /* Optional: Bold text */\n"
"color: white;\n"
"}")
        self.TempPWM_SpinBox = QSpinBox(self.A_MainPage)
        self.TempPWM_SpinBox.setObjectName(u"TempPWM_SpinBox")
        self.TempPWM_SpinBox.setGeometry(QRect(149, 907, 291, 31))
        self.TempPWM_SpinBox.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.TempPWM_SpinBox.setStyleSheet(u"QSpinBox#TempPWM_SpinBox {\n"
"     color: white;\n"
"        background-color: #33383D;\n"
"\n"
"font-family: \"Agency FB\";      /* Change text type */\n"
"        font-size: 18px;           /* Change text size */\n"
" font-weight: bold;         /* Optional: Bold text */\n"
"padding: 0px;}\n"
"\n"
"QSpinBox#TempPWM_SpinBox::up-button,\n"
"QSpinBox#TempPWM_SpinBox::down-button {\n"
"    width: 35px;\n"
"   \n"
"}")
        self.TempPWM_SpinBox.setMaximum(100)
        self.TempPWM_SpinBox.setValue(50)
        self.TempPWMPlay_Label = QLabel(self.A_MainPage)
        self.TempPWMPlay_Label.setObjectName(u"TempPWMPlay_Label")
        self.TempPWMPlay_Label.setGeometry(QRect(47, 869, 69, 69))
        sizePolicy.setHeightForWidth(self.TempPWMPlay_Label.sizePolicy().hasHeightForWidth())
        self.TempPWMPlay_Label.setSizePolicy(sizePolicy)
        self.TempPWMPlay_Label.setStyleSheet(u"QLabel#TempPWMPlay_Label {\n"
"    border-image: url(IMAGE_PATH/PlayButton.png) 0 0 0 0 stretch stretch;\n"
"}")
        self.TempPWMPlay_PushButton = QPushButton(self.A_MainPage)
        self.TempPWMPlay_PushButton.setObjectName(u"TempPWMPlay_PushButton")
        self.TempPWMPlay_PushButton.setGeometry(QRect(42, 861, 81, 81))
        sizePolicy.setHeightForWidth(self.TempPWMPlay_PushButton.sizePolicy().hasHeightForWidth())
        self.TempPWMPlay_PushButton.setSizePolicy(sizePolicy)
        self.TempPWMPlay_PushButton.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.TempPWMPlay_PushButton.setStyleSheet(u"QPushButton#TempPWMPlay_PushButton {\n"
"    border-radius: 10px;\n"
"}")
        self.TempKi_DoubleSpinBox = QDoubleSpinBox(self.A_MainPage)
        self.TempKi_DoubleSpinBox.setObjectName(u"TempKi_DoubleSpinBox")
        self.TempKi_DoubleSpinBox.setGeometry(QRect(186, 1004, 121, 31))
        sizePolicy.setHeightForWidth(self.TempKi_DoubleSpinBox.sizePolicy().hasHeightForWidth())
        self.TempKi_DoubleSpinBox.setSizePolicy(sizePolicy)
        self.TempKi_DoubleSpinBox.setFont(font)
        self.TempKi_DoubleSpinBox.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.TempKi_DoubleSpinBox.setStyleSheet(u"QDoubleSpinBox#TempKi_DoubleSpinBox {\n"
"     color: #33383D;\n"
"        background-color: #131517;\n"
"\n"
"font-family: \"Agency FB\";      /* Change text type */\n"
"        font-size: 18px;           /* Change text size */\n"
" font-weight: bold;         /* Optional: Bold text */\n"
"padding: 0px;}\n"
"\n"
"QDoubleSpinBox#TempKi_DoubleSpinBox::up-button,\n"
"QDoubleSpinBox#TempKi_DoubleSpinBox::down-button {\n"
"    width: 35px;\n"
"   \n"
"}")
        self.TempKi_DoubleSpinBox.setSpecialValueText(u"")
        self.TempKi_DoubleSpinBox.setCorrectionMode(QAbstractSpinBox.CorrectionMode.CorrectToNearestValue)
        self.TempKi_DoubleSpinBox.setDecimals(3)
        self.TempKi_DoubleSpinBox.setMaximum(10.000000000000000)
        self.TempKi_DoubleSpinBox.setSingleStep(0.010000000000000)
        self.TempKi_DoubleSpinBox.setValue(0.400000000000000)
        self.TempKdText_Label = QLabel(self.A_MainPage)
        self.TempKdText_Label.setObjectName(u"TempKdText_Label")
        self.TempKdText_Label.setGeometry(QRect(327, 962, 101, 31))
        sizePolicy.setHeightForWidth(self.TempKdText_Label.sizePolicy().hasHeightForWidth())
        self.TempKdText_Label.setSizePolicy(sizePolicy)
        self.TempKdText_Label.setFont(font)
        self.TempKdText_Label.setStyleSheet(u"QLabel#TempKdText_Label{\n"
"font-family: \"Agency FB\";      /* Change text type */\n"
"        font-size: 21.5px;           /* Change text size */\n"
" font-weight: bold;         /* Optional: Bold text */\n"
"color: #33383D;\n"
"}")
        self.TempKiText_Label = QLabel(self.A_MainPage)
        self.TempKiText_Label.setObjectName(u"TempKiText_Label")
        self.TempKiText_Label.setGeometry(QRect(192, 962, 101, 31))
        sizePolicy.setHeightForWidth(self.TempKiText_Label.sizePolicy().hasHeightForWidth())
        self.TempKiText_Label.setSizePolicy(sizePolicy)
        self.TempKiText_Label.setFont(font)
        self.TempKiText_Label.setStyleSheet(u"QLabel#TempKiText_Label{\n"
"font-family: \"Agency FB\";      /* Change text type */\n"
"        font-size: 21.5px;           /* Change text size */\n"
" font-weight: bold;         /* Optional: Bold text */\n"
"color: #33383D;\n"
"}")
        self.TempKp_DoubleSpinBox = QDoubleSpinBox(self.A_MainPage)
        self.TempKp_DoubleSpinBox.setObjectName(u"TempKp_DoubleSpinBox")
        self.TempKp_DoubleSpinBox.setGeometry(QRect(49, 1004, 121, 31))
        sizePolicy.setHeightForWidth(self.TempKp_DoubleSpinBox.sizePolicy().hasHeightForWidth())
        self.TempKp_DoubleSpinBox.setSizePolicy(sizePolicy)
        self.TempKp_DoubleSpinBox.setFont(font)
        self.TempKp_DoubleSpinBox.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.TempKp_DoubleSpinBox.setStyleSheet(u"QDoubleSpinBox#TempKp_DoubleSpinBox {\n"
"     color: #33383D;\n"
"        background-color: #131517;\n"
"\n"
"font-family: \"Agency FB\";      /* Change text type */\n"
"        font-size: 18px;           /* Change text size */\n"
" font-weight: bold;         /* Optional: Bold text */\n"
"padding: 0px;}\n"
"\n"
"QDoubleSpinBox#TempKp_DoubleSpinBox::up-button,\n"
"QDoubleSpinBox#TempKp_DoubleSpinBox::down-button {\n"
"    width: 35px;\n"
"   \n"
"}")
        self.TempKp_DoubleSpinBox.setSpecialValueText(u"")
        self.TempKp_DoubleSpinBox.setCorrectionMode(QAbstractSpinBox.CorrectionMode.CorrectToNearestValue)
        self.TempKp_DoubleSpinBox.setDecimals(3)
        self.TempKp_DoubleSpinBox.setMaximum(10.000000000000000)
        self.TempKp_DoubleSpinBox.setSingleStep(0.010000000000000)
        self.TempKp_DoubleSpinBox.setValue(0.400000000000000)
        self.TempKd_DoubleSpinBox = QDoubleSpinBox(self.A_MainPage)
        self.TempKd_DoubleSpinBox.setObjectName(u"TempKd_DoubleSpinBox")
        self.TempKd_DoubleSpinBox.setGeometry(QRect(321, 1004, 121, 31))
        sizePolicy.setHeightForWidth(self.TempKd_DoubleSpinBox.sizePolicy().hasHeightForWidth())
        self.TempKd_DoubleSpinBox.setSizePolicy(sizePolicy)
        self.TempKd_DoubleSpinBox.setFont(font)
        self.TempKd_DoubleSpinBox.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.TempKd_DoubleSpinBox.setStyleSheet(u"QDoubleSpinBox#TempKd_DoubleSpinBox {\n"
"     color: #33383D;\n"
"        background-color: #131517;\n"
"\n"
"font-family: \"Agency FB\";      /* Change text type */\n"
"        font-size: 18px;           /* Change text size */\n"
" font-weight: bold;         /* Optional: Bold text */\n"
"padding: 0px;}\n"
"\n"
"QDoubleSpinBox#TempKd_DoubleSpinBox::up-button,\n"
"QDoubleSpinBox#TempKd_DoubleSpinBox::down-button {\n"
"    width: 35px;\n"
"   \n"
"}")
        self.TempKd_DoubleSpinBox.setSpecialValueText(u"")
        self.TempKd_DoubleSpinBox.setCorrectionMode(QAbstractSpinBox.CorrectionMode.CorrectToNearestValue)
        self.TempKd_DoubleSpinBox.setDecimals(3)
        self.TempKd_DoubleSpinBox.setMaximum(10.000000000000000)
        self.TempKd_DoubleSpinBox.setSingleStep(0.010000000000000)
        self.TempKd_DoubleSpinBox.setValue(0.400000000000000)
        self.TempKpText_Label = QLabel(self.A_MainPage)
        self.TempKpText_Label.setObjectName(u"TempKpText_Label")
        self.TempKpText_Label.setGeometry(QRect(55, 962, 101, 31))
        sizePolicy.setHeightForWidth(self.TempKpText_Label.sizePolicy().hasHeightForWidth())
        self.TempKpText_Label.setSizePolicy(sizePolicy)
        self.TempKpText_Label.setFont(font)
        self.TempKpText_Label.setStyleSheet(u"QLabel#TempKpText_Label{\n"
"font-family: \"Agency FB\";      /* Change text type */\n"
"        font-size: 21.5px;           /* Change text size */\n"
" font-weight: bold;         /* Optional: Bold text */\n"
"color: #33383D;\n"
"}")
        self.SpoolerKi_DoubleSpinBox = QDoubleSpinBox(self.A_MainPage)
        self.SpoolerKi_DoubleSpinBox.setObjectName(u"SpoolerKi_DoubleSpinBox")
        self.SpoolerKi_DoubleSpinBox.setGeometry(QRect(660, 1004, 121, 31))
        sizePolicy.setHeightForWidth(self.SpoolerKi_DoubleSpinBox.sizePolicy().hasHeightForWidth())
        self.SpoolerKi_DoubleSpinBox.setSizePolicy(sizePolicy)
        self.SpoolerKi_DoubleSpinBox.setFont(font)
        self.SpoolerKi_DoubleSpinBox.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.SpoolerKi_DoubleSpinBox.setStyleSheet(u"QDoubleSpinBox#SpoolerKi_DoubleSpinBox {\n"
"     color: #33383D;\n"
"        background-color: #131517;\n"
"\n"
"font-family: \"Agency FB\";      /* Change text type */\n"
"        font-size: 18px;           /* Change text size */\n"
" font-weight: bold;         /* Optional: Bold text */\n"
"padding: 0px;}\n"
"\n"
"QDoubleSpinBox#SpoolerKi_DoubleSpinBox::up-button,\n"
"QDoubleSpinBox#SpoolerKi_DoubleSpinBox::down-button {\n"
"    width: 35px;\n"
"   \n"
"}")
        self.SpoolerKi_DoubleSpinBox.setSpecialValueText(u"")
        self.SpoolerKi_DoubleSpinBox.setCorrectionMode(QAbstractSpinBox.CorrectionMode.CorrectToNearestValue)
        self.SpoolerKi_DoubleSpinBox.setDecimals(3)
        self.SpoolerKi_DoubleSpinBox.setMaximum(10.000000000000000)
        self.SpoolerKi_DoubleSpinBox.setSingleStep(0.010000000000000)
        self.SpoolerKi_DoubleSpinBox.setValue(0.400000000000000)
        self.SpoolerKd_DoubleSpinBox = QDoubleSpinBox(self.A_MainPage)
        self.SpoolerKd_DoubleSpinBox.setObjectName(u"SpoolerKd_DoubleSpinBox")
        self.SpoolerKd_DoubleSpinBox.setGeometry(QRect(795, 1004, 121, 31))
        sizePolicy.setHeightForWidth(self.SpoolerKd_DoubleSpinBox.sizePolicy().hasHeightForWidth())
        self.SpoolerKd_DoubleSpinBox.setSizePolicy(sizePolicy)
        self.SpoolerKd_DoubleSpinBox.setFont(font)
        self.SpoolerKd_DoubleSpinBox.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.SpoolerKd_DoubleSpinBox.setStyleSheet(u"QDoubleSpinBox#SpoolerKd_DoubleSpinBox {\n"
"     color: #33383D;\n"
"        background-color: #131517;\n"
"\n"
"font-family: \"Agency FB\";      /* Change text type */\n"
"        font-size: 18px;           /* Change text size */\n"
" font-weight: bold;         /* Optional: Bold text */\n"
"padding: 0px;}\n"
"\n"
"QDoubleSpinBox#SpoolerKd_DoubleSpinBox::up-button,\n"
"QDoubleSpinBox#SpoolerKd_DoubleSpinBox::down-button {\n"
"    width: 35px;\n"
"   \n"
"}")
        self.SpoolerKd_DoubleSpinBox.setSpecialValueText(u"")
        self.SpoolerKd_DoubleSpinBox.setCorrectionMode(QAbstractSpinBox.CorrectionMode.CorrectToNearestValue)
        self.SpoolerKd_DoubleSpinBox.setDecimals(3)
        self.SpoolerKd_DoubleSpinBox.setMaximum(10.000000000000000)
        self.SpoolerKd_DoubleSpinBox.setSingleStep(0.010000000000000)
        self.SpoolerKd_DoubleSpinBox.setValue(0.400000000000000)
        self.SpoolerKpText_Label = QLabel(self.A_MainPage)
        self.SpoolerKpText_Label.setObjectName(u"SpoolerKpText_Label")
        self.SpoolerKpText_Label.setGeometry(QRect(529, 962, 101, 31))
        sizePolicy.setHeightForWidth(self.SpoolerKpText_Label.sizePolicy().hasHeightForWidth())
        self.SpoolerKpText_Label.setSizePolicy(sizePolicy)
        self.SpoolerKpText_Label.setFont(font)
        self.SpoolerKpText_Label.setStyleSheet(u"QLabel#SpoolerKpText_Label{\n"
"font-family: \"Agency FB\";      /* Change text type */\n"
"        font-size: 21.5px;           /* Change text size */\n"
" font-weight: bold;         /* Optional: Bold text */\n"
"color: #33383D;\n"
"}")
        self.SpoolerKp_DoubleSpinBox = QDoubleSpinBox(self.A_MainPage)
        self.SpoolerKp_DoubleSpinBox.setObjectName(u"SpoolerKp_DoubleSpinBox")
        self.SpoolerKp_DoubleSpinBox.setGeometry(QRect(523, 1004, 121, 31))
        sizePolicy.setHeightForWidth(self.SpoolerKp_DoubleSpinBox.sizePolicy().hasHeightForWidth())
        self.SpoolerKp_DoubleSpinBox.setSizePolicy(sizePolicy)
        self.SpoolerKp_DoubleSpinBox.setFont(font)
        self.SpoolerKp_DoubleSpinBox.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.SpoolerKp_DoubleSpinBox.setStyleSheet(u"QDoubleSpinBox#SpoolerKp_DoubleSpinBox {\n"
"     color: #33383D;\n"
"        background-color: #131517;\n"
"\n"
"font-family: \"Agency FB\";      /* Change text type */\n"
"        font-size: 18px;           /* Change text size */\n"
" font-weight: bold;         /* Optional: Bold text */\n"
"padding: 0px;}\n"
"\n"
"QDoubleSpinBox#SpoolerKp_DoubleSpinBox::up-button,\n"
"QDoubleSpinBox#SpoolerKp_DoubleSpinBox::down-button {\n"
"    width: 35px;\n"
"   \n"
"}")
        self.SpoolerKp_DoubleSpinBox.setSpecialValueText(u"")
        self.SpoolerKp_DoubleSpinBox.setCorrectionMode(QAbstractSpinBox.CorrectionMode.CorrectToNearestValue)
        self.SpoolerKp_DoubleSpinBox.setDecimals(3)
        self.SpoolerKp_DoubleSpinBox.setMaximum(10.000000000000000)
        self.SpoolerKp_DoubleSpinBox.setSingleStep(0.010000000000000)
        self.SpoolerKp_DoubleSpinBox.setValue(0.400000000000000)
        self.SpoolerKiText_Label = QLabel(self.A_MainPage)
        self.SpoolerKiText_Label.setObjectName(u"SpoolerKiText_Label")
        self.SpoolerKiText_Label.setGeometry(QRect(666, 962, 101, 31))
        sizePolicy.setHeightForWidth(self.SpoolerKiText_Label.sizePolicy().hasHeightForWidth())
        self.SpoolerKiText_Label.setSizePolicy(sizePolicy)
        self.SpoolerKiText_Label.setFont(font)
        self.SpoolerKiText_Label.setStyleSheet(u"QLabel#SpoolerKiText_Label{\n"
"font-family: \"Agency FB\";      /* Change text type */\n"
"        font-size: 21.5px;           /* Change text size */\n"
" font-weight: bold;         /* Optional: Bold text */\n"
"color: #33383D;\n"
"}")
        self.SpoolerKdText_Label = QLabel(self.A_MainPage)
        self.SpoolerKdText_Label.setObjectName(u"SpoolerKdText_Label")
        self.SpoolerKdText_Label.setGeometry(QRect(801, 962, 101, 31))
        sizePolicy.setHeightForWidth(self.SpoolerKdText_Label.sizePolicy().hasHeightForWidth())
        self.SpoolerKdText_Label.setSizePolicy(sizePolicy)
        self.SpoolerKdText_Label.setFont(font)
        self.SpoolerKdText_Label.setStyleSheet(u"QLabel#SpoolerKdText_Label{\n"
"font-family: \"Agency FB\";      /* Change text type */\n"
"        font-size: 21.5px;           /* Change text size */\n"
" font-weight: bold;         /* Optional: Bold text */\n"
"color: #33383D;\n"
"}")
        self.SpoolerPWMText_Label = QLabel(self.A_MainPage)
        self.SpoolerPWMText_Label.setObjectName(u"SpoolerPWMText_Label")
        self.SpoolerPWMText_Label.setGeometry(QRect(628, 865, 271, 31))
        sizePolicy.setHeightForWidth(self.SpoolerPWMText_Label.sizePolicy().hasHeightForWidth())
        self.SpoolerPWMText_Label.setSizePolicy(sizePolicy)
        self.SpoolerPWMText_Label.setFont(font)
        self.SpoolerPWMText_Label.setStyleSheet(u"QLabel#SpoolerPWMText_Label {\n"
"font-family: \"Agency FB\";      /* Change text type */\n"
"        font-size: 21.5px;           /* Change text size */\n"
" font-weight: bold;         /* Optional: Bold text */\n"
"color: white;\n"
"}")
        self.SpoolerPWMPlay_PushButton = QPushButton(self.A_MainPage)
        self.SpoolerPWMPlay_PushButton.setObjectName(u"SpoolerPWMPlay_PushButton")
        self.SpoolerPWMPlay_PushButton.setGeometry(QRect(517, 861, 81, 81))
        sizePolicy.setHeightForWidth(self.SpoolerPWMPlay_PushButton.sizePolicy().hasHeightForWidth())
        self.SpoolerPWMPlay_PushButton.setSizePolicy(sizePolicy)
        self.SpoolerPWMPlay_PushButton.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.SpoolerPWMPlay_PushButton.setStyleSheet(u"QPushButton#SpoolerPWMPlay_PushButton {\n"
"    border-radius: 10px;\n"
"}")
        self.SpoolerPWMPlay_Label = QLabel(self.A_MainPage)
        self.SpoolerPWMPlay_Label.setObjectName(u"SpoolerPWMPlay_Label")
        self.SpoolerPWMPlay_Label.setGeometry(QRect(522, 869, 69, 69))
        sizePolicy.setHeightForWidth(self.SpoolerPWMPlay_Label.sizePolicy().hasHeightForWidth())
        self.SpoolerPWMPlay_Label.setSizePolicy(sizePolicy)
        self.SpoolerPWMPlay_Label.setStyleSheet(u"QLabel#SpoolerPWMPlay_Label {\n"
"    border-image: url(IMAGE_PATH/PlayButton.png) 0 0 0 0 stretch stretch;\n"
"}")
        self.SpoolerPWM_SpinBox = QSpinBox(self.A_MainPage)
        self.SpoolerPWM_SpinBox.setObjectName(u"SpoolerPWM_SpinBox")
        self.SpoolerPWM_SpinBox.setGeometry(QRect(624, 907, 291, 31))
        self.SpoolerPWM_SpinBox.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.SpoolerPWM_SpinBox.setStyleSheet(u"QSpinBox#SpoolerPWM_SpinBox {\n"
"     color: white;\n"
"        background-color: #33383D;\n"
"\n"
"font-family: \"Agency FB\";      /* Change text type */\n"
"        font-size: 18px;           /* Change text size */\n"
" font-weight: bold;         /* Optional: Bold text */\n"
"padding: 0px;}\n"
"\n"
"QSpinBox#SpoolerPWM_SpinBox::up-button,\n"
"QSpinBox#SpoolerPWM_SpinBox::down-button {\n"
"    width: 35px;\n"
"   \n"
"}")
        self.SpoolerPWM_SpinBox.setMaximum(100)
        self.SpoolerPWM_SpinBox.setValue(50)
        self.SpoolerText_Label = QLabel(self.A_MainPage)
        self.SpoolerText_Label.setObjectName(u"SpoolerText_Label")
        self.SpoolerText_Label.setGeometry(QRect(630, 769, 231, 31))
        sizePolicy.setHeightForWidth(self.SpoolerText_Label.sizePolicy().hasHeightForWidth())
        self.SpoolerText_Label.setSizePolicy(sizePolicy)
        self.SpoolerText_Label.setFont(font)
        self.SpoolerText_Label.setStyleSheet(u"QLabel#SpoolerText_Label {\n"
"font-family: \"Agency FB\";      /* Change text type */\n"
"        font-size: 21.5px;           /* Change text size */\n"
" font-weight: bold;         /* Optional: Bold text */\n"
"color: #33383D;\n"
"}")
        self.SpoolerPlay_PushButton = QPushButton(self.A_MainPage)
        self.SpoolerPlay_PushButton.setObjectName(u"SpoolerPlay_PushButton")
        self.SpoolerPlay_PushButton.setEnabled(False)
        self.SpoolerPlay_PushButton.setGeometry(QRect(522, 773, 71, 70))
        sizePolicy.setHeightForWidth(self.SpoolerPlay_PushButton.sizePolicy().hasHeightForWidth())
        self.SpoolerPlay_PushButton.setSizePolicy(sizePolicy)
        self.SpoolerPlay_PushButton.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.SpoolerPlay_PushButton.setStyleSheet(u"QPushButton#SpoolerPlay_PushButton {\n"
"    border-radius: 10px;\n"
"}")
        self.Spooler_DoubleSpinBox = QDoubleSpinBox(self.A_MainPage)
        self.Spooler_DoubleSpinBox.setObjectName(u"Spooler_DoubleSpinBox")
        self.Spooler_DoubleSpinBox.setGeometry(QRect(625, 811, 291, 31))
        sizePolicy.setHeightForWidth(self.Spooler_DoubleSpinBox.sizePolicy().hasHeightForWidth())
        self.Spooler_DoubleSpinBox.setSizePolicy(sizePolicy)
        self.Spooler_DoubleSpinBox.setFont(font)
        self.Spooler_DoubleSpinBox.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.Spooler_DoubleSpinBox.setStyleSheet(u"QDoubleSpinBox#Spooler_DoubleSpinBox {\n"
"     color: #33383D;\n"
"        background-color: #131517;\n"
"\n"
"font-family: \"Agency FB\";      /* Change text type */\n"
"        font-size: 18px;           /* Change text size */\n"
" font-weight: bold;         /* Optional: Bold text */\n"
"padding: 0px;}\n"
"\n"
"QDoubleSpinBox#Spooler_DoubleSpinBox::up-button,\n"
"QDoubleSpinBox#Spooler_DoubleSpinBox::down-button {\n"
"    width: 35px;\n"
"   \n"
"}")
        self.Spooler_DoubleSpinBox.setSpecialValueText(u"")
        self.Spooler_DoubleSpinBox.setCorrectionMode(QAbstractSpinBox.CorrectionMode.CorrectToNearestValue)
        self.Spooler_DoubleSpinBox.setDecimals(2)
        self.Spooler_DoubleSpinBox.setMaximum(60.000000000000000)
        self.Spooler_DoubleSpinBox.setSingleStep(0.010000000000000)
        self.Spooler_DoubleSpinBox.setValue(30.000000000000000)
        self.SpoolerPlay_Label = QLabel(self.A_MainPage)
        self.SpoolerPlay_Label.setObjectName(u"SpoolerPlay_Label")
        self.SpoolerPlay_Label.setGeometry(QRect(523, 772, 69, 69))
        sizePolicy.setHeightForWidth(self.SpoolerPlay_Label.sizePolicy().hasHeightForWidth())
        self.SpoolerPlay_Label.setSizePolicy(sizePolicy)
        self.SpoolerPlay_Label.setStyleSheet(u"QLabel#SpoolerPlay_Label {\n"
"    border-image: url(IMAGE_PATH/PlayButton.png) 0 0 0 0 stretch stretch;\n"
"}")
        self.DiameterOpen_RadioButton = QRadioButton(self.A_MainPage)
        self.DiameterOpen_RadioButton.setObjectName(u"DiameterOpen_RadioButton")
        self.DiameterOpen_RadioButton.setGeometry(QRect(530, 265, 191, 71))
        self.DiameterOpen_RadioButton.setStyleSheet(u"QRadioButton#DiameterOpen_RadioButton{\n"
"        color: transparent;\n"
"    }\n"
"\n"
"QRadioButton#DiameterOpen_RadioButton::indicator {\n"
"        width: 0px;\n"
"        height: 0px;\n"
"        border: none;\n"
"        background: transparent;\n"
"    }")
        self.DiameterClosed_RadioButton = QRadioButton(self.A_MainPage)
        self.DiameterClosed_RadioButton.setObjectName(u"DiameterClosed_RadioButton")
        self.DiameterClosed_RadioButton.setGeometry(QRect(727, 266, 191, 71))
        self.DiameterClosed_RadioButton.setStyleSheet(u"QRadioButton#DiameterClosed_RadioButton{\n"
"        color: transparent;\n"
"    }\n"
"\n"
"QRadioButton#DiameterClosed_RadioButton::indicator {\n"
"        width: 0px;\n"
"        height: 0px;\n"
"        border: none;\n"
"        background: transparent;\n"
"    }")
        self.TempClosed_RadioButton = QRadioButton(self.A_MainPage)
        self.TempClosed_RadioButton.setObjectName(u"TempClosed_RadioButton")
        self.TempClosed_RadioButton.setGeometry(QRect(253, 673, 191, 71))
        self.TempClosed_RadioButton.setStyleSheet(u"QRadioButton#TempClosed_RadioButton{\n"
"        color: transparent;\n"
"    }\n"
"\n"
"QRadioButton#TempClosed_RadioButton::indicator {\n"
"        width: 0px;\n"
"        height: 0px;\n"
"        border: none;\n"
"        background: transparent;\n"
"    }")
        self.TempOpen_RadioButton = QRadioButton(self.A_MainPage)
        self.TempOpen_RadioButton.setObjectName(u"TempOpen_RadioButton")
        self.TempOpen_RadioButton.setGeometry(QRect(56, 672, 191, 71))
        self.TempOpen_RadioButton.setStyleSheet(u"QRadioButton#TempOpen_RadioButton{\n"
"        color: transparent;\n"
"    }\n"
"\n"
"QRadioButton#TempOpen_RadioButton::indicator {\n"
"        width: 0px;\n"
"        height: 0px;\n"
"        border: none;\n"
"        background: transparent;\n"
"    }")
        self.SpoolerOpen_RadioButton = QRadioButton(self.A_MainPage)
        self.SpoolerOpen_RadioButton.setObjectName(u"SpoolerOpen_RadioButton")
        self.SpoolerOpen_RadioButton.setGeometry(QRect(530, 671, 191, 71))
        self.SpoolerOpen_RadioButton.setStyleSheet(u"QRadioButton#SpoolerOpen_RadioButton{\n"
"        color: transparent;\n"
"    }\n"
"\n"
"QRadioButton#SpoolerOpen_RadioButton::indicator {\n"
"        width: 0px;\n"
"        height: 0px;\n"
"        border: none;\n"
"        background: transparent;\n"
"    }")
        self.SpoolerClosed_RadioButton = QRadioButton(self.A_MainPage)
        self.SpoolerClosed_RadioButton.setObjectName(u"SpoolerClosed_RadioButton")
        self.SpoolerClosed_RadioButton.setGeometry(QRect(727, 672, 191, 71))
        self.SpoolerClosed_RadioButton.setStyleSheet(u"QRadioButton#SpoolerClosed_RadioButton{\n"
"        color: transparent;\n"
"    }\n"
"\n"
"QRadioButton#SpoolerClosed_RadioButton::indicator {\n"
"        width: 0px;\n"
"        height: 0px;\n"
"        border: none;\n"
"        background: transparent;\n"
"    }")
        self.SpoolerClosed_Label = QLabel(self.A_MainPage)
        self.SpoolerClosed_Label.setObjectName(u"SpoolerClosed_Label")
        self.SpoolerClosed_Label.setGeometry(QRect(725, 676, 190, 64))
        sizePolicy.setHeightForWidth(self.SpoolerClosed_Label.sizePolicy().hasHeightForWidth())
        self.SpoolerClosed_Label.setSizePolicy(sizePolicy)
        self.SpoolerClosed_Label.setStyleSheet(u"QLabel#SpoolerClosed_Label {\n"
"    border-image: url(IMAGE_PATH/ClosedLoop_Inactive.png) 0 0 0 0 stretch stretch;\n"
"}")
        self.SpoolerOpen_Label = QLabel(self.A_MainPage)
        self.SpoolerOpen_Label.setObjectName(u"SpoolerOpen_Label")
        self.SpoolerOpen_Label.setGeometry(QRect(534, 676, 190, 64))
        sizePolicy.setHeightForWidth(self.SpoolerOpen_Label.sizePolicy().hasHeightForWidth())
        self.SpoolerOpen_Label.setSizePolicy(sizePolicy)
        self.SpoolerOpen_Label.setStyleSheet(u"QLabel#SpoolerOpen_Label {\n"
"    border-image: url(IMAGE_PATH/OpenLoop_Active.png) 0 0 0 0 stretch stretch;\n"
"}")
        self.RawCam_Label = QLabel(self.A_MainPage)
        self.RawCam_Label.setObjectName(u"RawCam_Label")
        self.RawCam_Label.setGeometry(QRect(972, 110, 455, 285))
        sizePolicy.setHeightForWidth(self.RawCam_Label.sizePolicy().hasHeightForWidth())
        self.RawCam_Label.setSizePolicy(sizePolicy)
        self.RawCam_Label.setStyleSheet(u"QLabel#RawCam_Label {\n"
"    border-image: url(IMAGE_PATH/ConnectCam.png) 0 0 0 0 stretch stretch;\n"
"}")
        self.RawCamText_Label = QLabel(self.A_MainPage)
        self.RawCamText_Label.setObjectName(u"RawCamText_Label")
        self.RawCamText_Label.setGeometry(QRect(971, 110, 131, 41))
        sizePolicy.setHeightForWidth(self.RawCamText_Label.sizePolicy().hasHeightForWidth())
        self.RawCamText_Label.setSizePolicy(sizePolicy)
        self.RawCamText_Label.setFont(font)
        self.RawCamText_Label.setStyleSheet(u"QLabel#RawCamText_Label {\n"
"font-family: \"Agency FB\";      /* Change text type */\n"
"        font-size: 21.5px;           /* Change text size */\n"
" font-weight: bold;         /* Optional: Bold text */\n"
"color: white;\n"
"background-color: black;\n"
"}")
        self.RawCamText_Label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.GaussianCamText_Label = QLabel(self.A_MainPage)
        self.GaussianCamText_Label.setObjectName(u"GaussianCamText_Label")
        self.GaussianCamText_Label.setGeometry(QRect(1441, 109, 131, 41))
        sizePolicy.setHeightForWidth(self.GaussianCamText_Label.sizePolicy().hasHeightForWidth())
        self.GaussianCamText_Label.setSizePolicy(sizePolicy)
        self.GaussianCamText_Label.setFont(font)
        self.GaussianCamText_Label.setStyleSheet(u"QLabel#GaussianCamText_Label {\n"
"font-family: \"Agency FB\";      /* Change text type */\n"
"        font-size: 21.5px;           /* Change text size */\n"
" font-weight: bold;         /* Optional: Bold text */\n"
"color: white;\n"
"background-color: black;\n"
"}")
        self.GaussianCamText_Label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.GaussianCam_Label = QLabel(self.A_MainPage)
        self.GaussianCam_Label.setObjectName(u"GaussianCam_Label")
        self.GaussianCam_Label.setGeometry(QRect(1442, 109, 455, 285))
        sizePolicy.setHeightForWidth(self.GaussianCam_Label.sizePolicy().hasHeightForWidth())
        self.GaussianCam_Label.setSizePolicy(sizePolicy)
        self.GaussianCam_Label.setStyleSheet(u"QLabel#GaussianCam_Label {\n"
"    border-image: url(IMAGE_PATH/ConnectCam.png) 0 0 0 0 stretch stretch;\n"
"}")
        self.ScanCamText_Label = QLabel(self.A_MainPage)
        self.ScanCamText_Label.setObjectName(u"ScanCamText_Label")
        self.ScanCamText_Label.setGeometry(QRect(1441, 410, 131, 41))
        sizePolicy.setHeightForWidth(self.ScanCamText_Label.sizePolicy().hasHeightForWidth())
        self.ScanCamText_Label.setSizePolicy(sizePolicy)
        self.ScanCamText_Label.setFont(font)
        self.ScanCamText_Label.setStyleSheet(u"QLabel#ScanCamText_Label {\n"
"font-family: \"Agency FB\";      /* Change text type */\n"
"        font-size: 21.5px;           /* Change text size */\n"
" font-weight: bold;         /* Optional: Bold text */\n"
"color: white;\n"
"background-color: black;\n"
"}")
        self.ScanCamText_Label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.BinaryCamText_Label = QLabel(self.A_MainPage)
        self.BinaryCamText_Label.setObjectName(u"BinaryCamText_Label")
        self.BinaryCamText_Label.setGeometry(QRect(971, 411, 131, 41))
        sizePolicy.setHeightForWidth(self.BinaryCamText_Label.sizePolicy().hasHeightForWidth())
        self.BinaryCamText_Label.setSizePolicy(sizePolicy)
        self.BinaryCamText_Label.setFont(font)
        self.BinaryCamText_Label.setStyleSheet(u"QLabel#BinaryCamText_Label {\n"
"font-family: \"Agency FB\";      /* Change text type */\n"
"        font-size: 21.5px;           /* Change text size */\n"
" font-weight: bold;         /* Optional: Bold text */\n"
"color: white;\n"
"background-color: black;\n"
"}")
        self.BinaryCamText_Label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.ScanCam_Label = QLabel(self.A_MainPage)
        self.ScanCam_Label.setObjectName(u"ScanCam_Label")
        self.ScanCam_Label.setGeometry(QRect(1442, 410, 455, 285))
        sizePolicy.setHeightForWidth(self.ScanCam_Label.sizePolicy().hasHeightForWidth())
        self.ScanCam_Label.setSizePolicy(sizePolicy)
        self.ScanCam_Label.setStyleSheet(u"QLabel#ScanCam_Label {\n"
"    border-image: url(IMAGE_PATH/ConnectCam.png) 0 0 0 0 stretch stretch;\n"
"}")
        self.BinaryCam_Label = QLabel(self.A_MainPage)
        self.BinaryCam_Label.setObjectName(u"BinaryCam_Label")
        self.BinaryCam_Label.setGeometry(QRect(972, 411, 455, 285))
        sizePolicy.setHeightForWidth(self.BinaryCam_Label.sizePolicy().hasHeightForWidth())
        self.BinaryCam_Label.setSizePolicy(sizePolicy)
        self.BinaryCam_Label.setStyleSheet(u"QLabel#BinaryCam_Label {\n"
"    border-image: url(IMAGE_PATH/ConnectCam.png)\n"
"                  0 0 0 0 stretch stretch;\n"
"}")
        self.DiameterGraph_Widget = QWidget(self.A_MainPage)
        self.DiameterGraph_Widget.setObjectName(u"DiameterGraph_Widget")
        self.DiameterGraph_Widget.setGeometry(QRect(999, 789, 231, 211))
        self.TempGraph_Widget = QWidget(self.A_MainPage)
        self.TempGraph_Widget.setObjectName(u"TempGraph_Widget")
        self.TempGraph_Widget.setGeometry(QRect(1319, 789, 231, 211))
        self.SpoolerGraph_Widget = QWidget(self.A_MainPage)
        self.SpoolerGraph_Widget.setObjectName(u"SpoolerGraph_Widget")
        self.SpoolerGraph_Widget.setGeometry(QRect(1629, 779, 241, 231))
        self.Info_PushButton = QPushButton(self.A_MainPage)
        self.Info_PushButton.setObjectName(u"Info_PushButton")
        self.Info_PushButton.setGeometry(QRect(1830, 0, 91, 91))
        self.Info_PushButton.setStyleSheet(u"QPushButton#Info_PushButton {\n"
"    border-radius: 10px;\n"
"}")
        self.MainPageBG_Label = QLabel(self.A_MainPage)
        self.MainPageBG_Label.setObjectName(u"MainPageBG_Label")
        self.MainPageBG_Label.setGeometry(QRect(0, 0, 1920, 1080))
        self.MainPageBG_Label.setStyleSheet(u"QWidget#MainPageBG_Label {\n"
"    border-image: url(IMAGE_PATH/Background.png) 0 0 0 0 stretch stretch;\n"
"}")
        self.stackedWidget.addWidget(self.A_MainPage)
        self.MainPageBG_Label.raise_()
        self.ScanCam_Label.raise_()
        self.BinaryCam_Label.raise_()
        self.RawCam_Label.raise_()
        self.GaussianCam_Label.raise_()
        self.SpoolerClosed_Label.raise_()
        self.SpoolerOpen_Label.raise_()
        self.SpoolerPlay_Label.raise_()
        self.SpoolerPWMPlay_Label.raise_()
        self.TempClosed_Label.raise_()
        self.TempOpen_Label.raise_()
        self.DiameterOpen_Label.raise_()
        self.DiameterClosed_Label.raise_()
        self.SystemStatus_Label.raise_()
        self.StatusCamera_Label.raise_()
        self.StatusESP32_Label.raise_()
        self.Calibration_PushButton.raise_()
        self.SaveCSV_PushButton.raise_()
        self.ExtruderPlay_Label.raise_()
        self.FansPlay_Label.raise_()
        self.Extruder_DoubleSpinBox.raise_()
        self.ExtruderPlay_PushButton.raise_()
        self.FansPlay_PushButton.raise_()
        self.ExtruderText_Label.raise_()
        self.Fans_SpinBox.raise_()
        self.FansText_Label.raise_()
        self.DiameterPlay_Label.raise_()
        self.DiameterPlay_PushButton.raise_()
        self.Diameter_DoubleSpinBox.raise_()
        self.DiameterText_Label.raise_()
        self.DiameterKp_DoubleSpinBox.raise_()
        self.DiameterKpText_Label.raise_()
        self.DiameterKi_DoubleSpinBox.raise_()
        self.DiameterKiText_Label.raise_()
        self.DiameterKd_DoubleSpinBox.raise_()
        self.DiameterKdText_Label.raise_()
        self.TempText_Label.raise_()
        self.Temp_SpinBox.raise_()
        self.TempPlay_Label.raise_()
        self.TempPlay_PushButton.raise_()
        self.TempPWMText_Label.raise_()
        self.TempPWM_SpinBox.raise_()
        self.TempPWMPlay_Label.raise_()
        self.TempPWMPlay_PushButton.raise_()
        self.TempKi_DoubleSpinBox.raise_()
        self.TempKdText_Label.raise_()
        self.TempKiText_Label.raise_()
        self.TempKp_DoubleSpinBox.raise_()
        self.TempKd_DoubleSpinBox.raise_()
        self.TempKpText_Label.raise_()
        self.SpoolerKi_DoubleSpinBox.raise_()
        self.SpoolerKd_DoubleSpinBox.raise_()
        self.SpoolerKpText_Label.raise_()
        self.SpoolerKp_DoubleSpinBox.raise_()
        self.SpoolerKiText_Label.raise_()
        self.SpoolerKdText_Label.raise_()
        self.SpoolerPWMText_Label.raise_()
        self.SpoolerPWMPlay_PushButton.raise_()
        self.SpoolerPWM_SpinBox.raise_()
        self.SpoolerText_Label.raise_()
        self.SpoolerPlay_PushButton.raise_()
        self.Spooler_DoubleSpinBox.raise_()
        self.DiameterOpen_RadioButton.raise_()
        self.DiameterClosed_RadioButton.raise_()
        self.TempClosed_RadioButton.raise_()
        self.TempOpen_RadioButton.raise_()
        self.SpoolerOpen_RadioButton.raise_()
        self.SpoolerClosed_RadioButton.raise_()
        self.RawCamText_Label.raise_()
        self.GaussianCamText_Label.raise_()
        self.ScanCamText_Label.raise_()
        self.BinaryCamText_Label.raise_()
        self.DiameterGraph_Widget.raise_()
        self.TempGraph_Widget.raise_()
        self.SpoolerGraph_Widget.raise_()
        self.Info_PushButton.raise_()
        self.C_InfoPage = QWidget()
        self.C_InfoPage.setObjectName(u"C_InfoPage")
        sizePolicy.setHeightForWidth(self.C_InfoPage.sizePolicy().hasHeightForWidth())
        self.C_InfoPage.setSizePolicy(sizePolicy)
        self.C_InfoPage.setMinimumSize(QSize(960, 540))
        self.C_InfoPage.setMaximumSize(QSize(3840, 1080))
        self.C_InfoPage.setStyleSheet(u"")
        self.InfoBack_PushButton = QPushButton(self.C_InfoPage)
        self.InfoBack_PushButton.setObjectName(u"InfoBack_PushButton")
        self.InfoBack_PushButton.setGeometry(QRect(1680, -5, 241, 91))
        self.InfoBack_PushButton.setStyleSheet(u"QPushButton#InfoBack_PushButton {\n"
"    border-radius: 10px;\n"
"}")
        self.InfoPageBG_Label = QLabel(self.C_InfoPage)
        self.InfoPageBG_Label.setObjectName(u"InfoPageBG_Label")
        self.InfoPageBG_Label.setGeometry(QRect(0, 0, 1920, 1080))
        self.InfoPageBG_Label.setStyleSheet(u"QWidget#InfoPageBG_Label {\n"
"    border-image: url(IMAGE_PATH/Info_Background.png) 0 0 0 0 stretch stretch;\n"
"}")
        self.stackedWidget.addWidget(self.C_InfoPage)
        self.InfoPageBG_Label.raise_()
        self.InfoBack_PushButton.raise_()
        self.B_CalibrationPage = QWidget()
        self.B_CalibrationPage.setObjectName(u"B_CalibrationPage")
        sizePolicy.setHeightForWidth(self.B_CalibrationPage.sizePolicy().hasHeightForWidth())
        self.B_CalibrationPage.setSizePolicy(sizePolicy)
        self.B_CalibrationPage.setMinimumSize(QSize(960, 540))
        self.B_CalibrationPage.setMaximumSize(QSize(1920, 1080))
        self.B_CalibrationPage.setStyleSheet(u"")
        self.Calibration_ProgressBar = QProgressBar(self.B_CalibrationPage)
        self.Calibration_ProgressBar.setObjectName(u"Calibration_ProgressBar")
        self.Calibration_ProgressBar.setGeometry(QRect(1180, 712, 711, 131))
        sizePolicy.setHeightForWidth(self.Calibration_ProgressBar.sizePolicy().hasHeightForWidth())
        self.Calibration_ProgressBar.setSizePolicy(sizePolicy)
        self.Calibration_ProgressBar.setStyleSheet(u"\n"
"            QProgressBar {\n"
"                font-family: \"Agency FB\";\n"
"                font-size: 24px;\n"
"                color: #33383D;\n"
"                text-align: center;\n"
"            }\n"
"\n"
"            QProgressBar::chunk {\n"
"                background-color: #750014;\n"
"            }\n"
"")
        self.Calibration_ProgressBar.setValue(0)
        self.CalibrationText_Label = QLabel(self.B_CalibrationPage)
        self.CalibrationText_Label.setObjectName(u"CalibrationText_Label")
        self.CalibrationText_Label.setGeometry(QRect(990, 740, 231, 71))
        sizePolicy.setHeightForWidth(self.CalibrationText_Label.sizePolicy().hasHeightForWidth())
        self.CalibrationText_Label.setSizePolicy(sizePolicy)
        self.CalibrationText_Label.setFont(font)
        self.CalibrationText_Label.setStyleSheet(u"QLabel#CalibrationText_Label {\n"
"font-family: \"Agency FB\";      /* Change text type */\n"
"        font-size: 40px;           /* Change text size */\n"
" font-weight: bold;         /* Optional: Bold text */\n"
"color: black;\n"
"}")
        self.CalibrationStart_PushButton = QPushButton(self.B_CalibrationPage)
        self.CalibrationStart_PushButton.setObjectName(u"CalibrationStart_PushButton")
        self.CalibrationStart_PushButton.setGeometry(QRect(1410, 925, 491, 131))
        self.CalibrationStart_PushButton.setStyleSheet(u"QPushButton#CalibrationStart_PushButton {\n"
"    border-radius: 10px;\n"
"}")
        self.CalibrationBack_PushButton = QPushButton(self.B_CalibrationPage)
        self.CalibrationBack_PushButton.setObjectName(u"CalibrationBack_PushButton")
        self.CalibrationBack_PushButton.setGeometry(QRect(1681, -3, 241, 91))
        self.CalibrationBack_PushButton.setStyleSheet(u"QPushButton#CalibrationBack_PushButton {\n"
"    border-radius: 10px;\n"
"}")
        self.Calibration_DoubleSpinBox = QDoubleSpinBox(self.B_CalibrationPage)
        self.Calibration_DoubleSpinBox.setObjectName(u"Calibration_DoubleSpinBox")
        self.Calibration_DoubleSpinBox.setGeometry(QRect(970, 980, 401, 81))
        sizePolicy.setHeightForWidth(self.Calibration_DoubleSpinBox.sizePolicy().hasHeightForWidth())
        self.Calibration_DoubleSpinBox.setSizePolicy(sizePolicy)
        self.Calibration_DoubleSpinBox.setFont(font)
        self.Calibration_DoubleSpinBox.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.Calibration_DoubleSpinBox.setStyleSheet(u"QDoubleSpinBox#Calibration_DoubleSpinBox {\n"
"     color: white;\n"
"        background-color: #33383D;\n"
"\n"
"font-family: \"Agency FB\";      /* Change text type */\n"
"        font-size: 40px;           /* Change text size */\n"
" font-weight: bold;         /* Optional: Bold text */\n"
"padding: 0px;}\n"
"\n"
"QDoubleSpinBox#Calibration_DoubleSpinBox::up-button,\n"
"QDoubleSpinBox#Calibration_DoubleSpinBox::down-button {\n"
"    width: 35px;\n"
"   \n"
"}")
        self.Calibration_DoubleSpinBox.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.Calibration_DoubleSpinBox.setSpecialValueText(u"")
        self.Calibration_DoubleSpinBox.setCorrectionMode(QAbstractSpinBox.CorrectionMode.CorrectToNearestValue)
        self.Calibration_DoubleSpinBox.setDecimals(2)
        self.Calibration_DoubleSpinBox.setMaximum(10.000000000000000)
        self.Calibration_DoubleSpinBox.setSingleStep(0.010000000000000)
        self.Calibration_DoubleSpinBox.setValue(1.750000000000000)
        self.BinaryCam_Label_2 = QLabel(self.B_CalibrationPage)
        self.BinaryCam_Label_2.setObjectName(u"BinaryCam_Label_2")
        self.BinaryCam_Label_2.setGeometry(QRect(972, 412, 455, 285))
        sizePolicy.setHeightForWidth(self.BinaryCam_Label_2.sizePolicy().hasHeightForWidth())
        self.BinaryCam_Label_2.setSizePolicy(sizePolicy)
        self.BinaryCam_Label_2.setStyleSheet(u"QLabel#BinaryCam_Label_2 {\n"
"    border-image: url(IMAGE_PATH/ConnectCam.png) 0 0 0 0 stretch stretch;\n"
"}")
        self.GaussianCamText_Label_2 = QLabel(self.B_CalibrationPage)
        self.GaussianCamText_Label_2.setObjectName(u"GaussianCamText_Label_2")
        self.GaussianCamText_Label_2.setGeometry(QRect(1441, 110, 131, 41))
        sizePolicy.setHeightForWidth(self.GaussianCamText_Label_2.sizePolicy().hasHeightForWidth())
        self.GaussianCamText_Label_2.setSizePolicy(sizePolicy)
        self.GaussianCamText_Label_2.setFont(font)
        self.GaussianCamText_Label_2.setStyleSheet(u"QLabel#GaussianCamText_Label_2{\n"
"font-family: \"Agency FB\";      /* Change text type */\n"
"        font-size: 21.5px;           /* Change text size */\n"
" font-weight: bold;         /* Optional: Bold text */\n"
"color: white;\n"
"background-color: black;\n"
"}")
        self.GaussianCamText_Label_2.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.BinaryCamText_Label_2 = QLabel(self.B_CalibrationPage)
        self.BinaryCamText_Label_2.setObjectName(u"BinaryCamText_Label_2")
        self.BinaryCamText_Label_2.setGeometry(QRect(971, 412, 131, 41))
        sizePolicy.setHeightForWidth(self.BinaryCamText_Label_2.sizePolicy().hasHeightForWidth())
        self.BinaryCamText_Label_2.setSizePolicy(sizePolicy)
        self.BinaryCamText_Label_2.setFont(font)
        self.BinaryCamText_Label_2.setStyleSheet(u"QLabel#BinaryCamText_Label_2 {\n"
"font-family: \"Agency FB\";      /* Change text type */\n"
"        font-size: 21.5px;           /* Change text size */\n"
" font-weight: bold;         /* Optional: Bold text */\n"
"color: white;\n"
"background-color: black;\n"
"}")
        self.BinaryCamText_Label_2.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.ScanCamText_Label_2 = QLabel(self.B_CalibrationPage)
        self.ScanCamText_Label_2.setObjectName(u"ScanCamText_Label_2")
        self.ScanCamText_Label_2.setGeometry(QRect(1441, 411, 131, 41))
        sizePolicy.setHeightForWidth(self.ScanCamText_Label_2.sizePolicy().hasHeightForWidth())
        self.ScanCamText_Label_2.setSizePolicy(sizePolicy)
        self.ScanCamText_Label_2.setFont(font)
        self.ScanCamText_Label_2.setStyleSheet(u"QLabel#ScanCamText_Label_2 {\n"
"font-family: \"Agency FB\";      /* Change text type */\n"
"        font-size: 21.5px;           /* Change text size */\n"
" font-weight: bold;         /* Optional: Bold text */\n"
"color: white;\n"
"background-color: black;\n"
"}")
        self.ScanCamText_Label_2.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.RawCamText_Label_2 = QLabel(self.B_CalibrationPage)
        self.RawCamText_Label_2.setObjectName(u"RawCamText_Label_2")
        self.RawCamText_Label_2.setGeometry(QRect(971, 111, 131, 41))
        sizePolicy.setHeightForWidth(self.RawCamText_Label_2.sizePolicy().hasHeightForWidth())
        self.RawCamText_Label_2.setSizePolicy(sizePolicy)
        self.RawCamText_Label_2.setFont(font)
        self.RawCamText_Label_2.setStyleSheet(u"QLabel#RawCamText_Label_2 {\n"
"font-family: \"Agency FB\";      /* Change text type */\n"
"        font-size: 21.5px;           /* Change text size */\n"
" font-weight: bold;         /* Optional: Bold text */\n"
"color: white;\n"
"background-color: black;\n"
"}")
        self.RawCamText_Label_2.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.GaussianCam_Label_2 = QLabel(self.B_CalibrationPage)
        self.GaussianCam_Label_2.setObjectName(u"GaussianCam_Label_2")
        self.GaussianCam_Label_2.setGeometry(QRect(1442, 110, 455, 285))
        sizePolicy.setHeightForWidth(self.GaussianCam_Label_2.sizePolicy().hasHeightForWidth())
        self.GaussianCam_Label_2.setSizePolicy(sizePolicy)
        self.GaussianCam_Label_2.setStyleSheet(u"QLabel#GaussianCam_Label_2 {\n"
"    border-image: url(IMAGE_PATH/ConnectCam.png) 0 0 0 0 stretch stretch;\n"
"}")
        self.ScanCam_Label_2 = QLabel(self.B_CalibrationPage)
        self.ScanCam_Label_2.setObjectName(u"ScanCam_Label_2")
        self.ScanCam_Label_2.setGeometry(QRect(1442, 411, 455, 285))
        sizePolicy.setHeightForWidth(self.ScanCam_Label_2.sizePolicy().hasHeightForWidth())
        self.ScanCam_Label_2.setSizePolicy(sizePolicy)
        self.ScanCam_Label_2.setStyleSheet(u"QLabel#ScanCam_Label_2 {\n"
"    border-image: url(IMAGE_PATH/ConnectCam.png) 0 0 0 0 stretch stretch;\n"
"}")
        self.RawCam_Label_2 = QLabel(self.B_CalibrationPage)
        self.RawCam_Label_2.setObjectName(u"RawCam_Label_2")
        self.RawCam_Label_2.setGeometry(QRect(972, 111, 455, 285))
        sizePolicy.setHeightForWidth(self.RawCam_Label_2.sizePolicy().hasHeightForWidth())
        self.RawCam_Label_2.setSizePolicy(sizePolicy)
        self.RawCam_Label_2.setStyleSheet(u"QLabel#RawCam_Label_2{\n"
"    border-image: url(IMAGE_PATH/ConnectCam.png) 0 0 0 0 stretch stretch;\n"
"}")
        self.CalibrationPageBG_Label = QLabel(self.B_CalibrationPage)
        self.CalibrationPageBG_Label.setObjectName(u"CalibrationPageBG_Label")
        self.CalibrationPageBG_Label.setGeometry(QRect(0, 0, 1920, 1080))
        self.CalibrationPageBG_Label.setStyleSheet(u"QWidget#CalibrationPageBG_Label {\n"
"    border-image: url(IMAGE_PATH/Calibration_Background.png) 0 0 0 0 stretch stretch;\n"
"}")
        self.stackedWidget.addWidget(self.B_CalibrationPage)
        self.CalibrationPageBG_Label.raise_()
        self.ScanCam_Label_2.raise_()
        self.BinaryCam_Label_2.raise_()
        self.GaussianCam_Label_2.raise_()
        self.RawCam_Label_2.raise_()
        self.Calibration_ProgressBar.raise_()
        self.CalibrationText_Label.raise_()
        self.CalibrationStart_PushButton.raise_()
        self.CalibrationBack_PushButton.raise_()
        self.Calibration_DoubleSpinBox.raise_()
        self.GaussianCamText_Label_2.raise_()
        self.BinaryCamText_Label_2.raise_()
        self.ScanCamText_Label_2.raise_()
        self.RawCamText_Label_2.raise_()
        MainWindow.setCentralWidget(self.centralwidget)
        self.menubar = QMenuBar(MainWindow)
        self.menubar.setObjectName(u"menubar")
        self.menubar.setGeometry(QRect(0, 0, 1920, 33))
        MainWindow.setMenuBar(self.menubar)
        self.statusbar = QStatusBar(MainWindow)
        self.statusbar.setObjectName(u"statusbar")
        self.statusbar.setSizeGripEnabled(False)
        MainWindow.setStatusBar(self.statusbar)

        self.retranslateUi(MainWindow)

        self.stackedWidget.setCurrentIndex(2)


        QMetaObject.connectSlotsByName(MainWindow)
    # setupUi

    def retranslateUi(self, MainWindow):
        MainWindow.setWindowTitle(QCoreApplication.translate("MainWindow", u"FrED", None))
        self.SystemStatus_Label.setText("")
        self.StatusCamera_Label.setText("")
        self.StatusESP32_Label.setText("")
        self.Calibration_PushButton.setText("")
        self.SaveCSV_PushButton.setText("")
        self.ExtruderPlay_Label.setText("")
        self.FansPlay_Label.setText("")
        self.ExtruderPlay_PushButton.setText("")
        self.FansPlay_PushButton.setText("")
        self.ExtruderText_Label.setText(QCoreApplication.translate("MainWindow", u"Extruder Motor (RPM)", None))
        self.FansText_Label.setText(QCoreApplication.translate("MainWindow", u"Fans (PWM %)", None))
        self.DiameterPlay_Label.setText("")
        self.DiameterPlay_PushButton.setText("")
        self.DiameterText_Label.setText(QCoreApplication.translate("MainWindow", u"Target Diameter (mm)", None))
        self.DiameterKpText_Label.setText(QCoreApplication.translate("MainWindow", u"PID - Kp", None))
        self.DiameterKiText_Label.setText(QCoreApplication.translate("MainWindow", u"PID - Ki", None))
        self.DiameterKdText_Label.setText(QCoreApplication.translate("MainWindow", u"PID - Kd", None))
        self.DiameterOpen_Label.setText("")
        self.DiameterClosed_Label.setText("")
        self.TempClosed_Label.setText("")
        self.TempOpen_Label.setText("")
        self.TempText_Label.setText(QCoreApplication.translate("MainWindow", u"Target Temperature (Celsius)", None))
        self.TempPlay_Label.setText("")
        self.TempPlay_PushButton.setText("")
        self.TempPWMText_Label.setText(QCoreApplication.translate("MainWindow", u"Cartridge Heater (PWM %)", None))
        self.TempPWMPlay_Label.setText("")
        self.TempPWMPlay_PushButton.setText("")
        self.TempKdText_Label.setText(QCoreApplication.translate("MainWindow", u"PID - Kd", None))
        self.TempKiText_Label.setText(QCoreApplication.translate("MainWindow", u"PID - Ki", None))
        self.TempKpText_Label.setText(QCoreApplication.translate("MainWindow", u"PID - Kp", None))
        self.SpoolerKpText_Label.setText(QCoreApplication.translate("MainWindow", u"PID - Kp", None))
        self.SpoolerKiText_Label.setText(QCoreApplication.translate("MainWindow", u"PID - Ki", None))
        self.SpoolerKdText_Label.setText(QCoreApplication.translate("MainWindow", u"PID - Kd", None))
        self.SpoolerPWMText_Label.setText(QCoreApplication.translate("MainWindow", u"Spooler Motor (PWM %)", None))
        self.SpoolerPWMPlay_PushButton.setText("")
        self.SpoolerPWMPlay_Label.setText("")
        self.SpoolerText_Label.setText(QCoreApplication.translate("MainWindow", u"Target RPM (RPM)", None))
        self.SpoolerPlay_PushButton.setText("")
        self.SpoolerPlay_Label.setText("")
        self.DiameterOpen_RadioButton.setText("")
        self.DiameterClosed_RadioButton.setText("")
        self.TempClosed_RadioButton.setText("")
        self.TempOpen_RadioButton.setText("")
        self.SpoolerOpen_RadioButton.setText("")
        self.SpoolerClosed_RadioButton.setText("")
        self.SpoolerClosed_Label.setText("")
        self.SpoolerOpen_Label.setText("")
        self.RawCam_Label.setText("")
        self.RawCamText_Label.setText(QCoreApplication.translate("MainWindow", u"RAW", None))
        self.GaussianCamText_Label.setText(QCoreApplication.translate("MainWindow", u"GAUSSIAN", None))
        self.GaussianCam_Label.setText("")
        self.ScanCamText_Label.setText(QCoreApplication.translate("MainWindow", u"SCAN", None))
        self.BinaryCamText_Label.setText(QCoreApplication.translate("MainWindow", u"BINARY", None))
        self.ScanCam_Label.setText("")
        self.BinaryCam_Label.setText("")
        self.Info_PushButton.setText("")
        self.MainPageBG_Label.setText("")
        self.InfoBack_PushButton.setText("")
        self.InfoPageBG_Label.setText("")
        self.CalibrationText_Label.setText(QCoreApplication.translate("MainWindow", u"Calibrating...", None))
        self.CalibrationStart_PushButton.setText("")
        self.CalibrationBack_PushButton.setText("")
        self.BinaryCam_Label_2.setText("")
        self.GaussianCamText_Label_2.setText(QCoreApplication.translate("MainWindow", u"GAUSSIAN", None))
        self.BinaryCamText_Label_2.setText(QCoreApplication.translate("MainWindow", u"BINARY", None))
        self.ScanCamText_Label_2.setText(QCoreApplication.translate("MainWindow", u"SCAN", None))
        self.RawCamText_Label_2.setText(QCoreApplication.translate("MainWindow", u"RAW", None))
        self.GaussianCam_Label_2.setText("")
        self.ScanCam_Label_2.setText("")
        self.RawCam_Label_2.setText("")
        self.CalibrationPageBG_Label.setText("")
    # retranslateUi

