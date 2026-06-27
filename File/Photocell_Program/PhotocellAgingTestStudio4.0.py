import datetime
import os
import shutil
import sys
import time
import openpyxl
import pandas as pd
from PyQt5.QtCore import QTimer, QThread, pyqtSignal, QBuffer, QByteArray, Qt
from PyQt5.QtGui import QPixmap, QImage, QStandardItemModel, QStandardItem, QIcon
import matplotlib
import matplotlib
matplotlib.use('Agg')  # 强制使用非GUI后端，解决子线程绘图报错
from matplotlib import pyplot as plt
from openpyxl import load_workbook, Workbook
from openpyxl.drawing.image import Image
from PyQt5 import uic
from io import BytesIO
import pyvisa as visa
from pyvisa.resources import serial
import serial
import serial.tools.list_ports
import io
import numpy as np
from PyQt5.QtWidgets import QApplication, QWidget, QLineEdit, QMainWindow, QVBoxLayout, QMessageBox, QHBoxLayout, \
    QTableWidgetItem, QLabel, QTabWidget, QFileDialog
from PyQt5.QtGui import QFont
from matplotlib.backends.backend_agg import FigureCanvasAgg as FigureCanvas
import time
from scipy.interpolate import CubicSpline
from threading import Lock
import warnings
from numpy.polynomial import Polynomial
from numpy import RankWarning
global valid_ports

def resource_path(relative_path):
    """ Get absolute path to resource, works for dev and for PyInstaller """
    # 自动判断当前是在开发环境还是打包后的环境，并返回正确的文件绝对路径
    # 让程序在打包成 .exe 文件后能够正确找到资源文件（如 .ui 文件、图标等）
    try:
        # PyInstaller creates a temp folder and stores path in _MEIPASS
        base_path = sys._MEIPASS
    except Exception:
        base_path = os.path.abspath(".")

    return os.path.join(base_path, relative_path)


class IT8500():

    def __init__(self, port, elecload_baudrate=38400, address=0):
        # 电子负载初始化
        self.ser = serial.Serial(
                port=port,
                baudrate=elecload_baudrate,
                bytesize=serial.EIGHTBITS,
                parity=serial.PARITY_NONE,
                stopbits=serial.STOPBITS_ONE,
                timeout=1
            )
        self.address = address
        self.frame_length = 26
        self.measurements = []
        # self.max_current = 0.0
        self.data_elecload = {}
        self.lock = Lock()

    # 构建命令帧（26字节）
    def send_Frame(self, command, data=None, read_reply=True):

        with self.lock:
            self.ser.reset_input_buffer()  # 清除残留响应帧
            frame = bytearray(26)
            frame[0] = 0xAA  # 同步头
            frame[1] = self.address  # 设备地址
            frame[2] = command  # 命令字
            if data:
                frame[3:3+len(data)] = bytes(data)
                # 将data块数据构建到frame列表,逻辑同下：
                # for i, byte in enumerate(data):
                #     if i < 22:  # 确保不超出数据区范围
                #         frame[3 + i] = byte

            # 计算校验码（前25字节的和）
            frame[25] = self.calculate_Checksum(frame)
            # 发送帧
            self.ser.write(frame)
            # 新加的read_reply是收帧命令，即IT8500对每一条设置命令都会立即回送一帧26字节的应答；
            # 如果你发出去的帧对应的还是上一条收到的应答帧，那就会出现报错————通信错误: Checksum error in received frame.
            # 所以会出现校验和的错误。
            if read_reply:
                # time.sleep(0.5)
                return self.receive_Frame()

    # 计算校验和
    def calculate_Checksum(self, frame):

        return sum(frame[:25]) & 0xFF

    # 读取响应帧
    def receive_Frame(self):

        self.response = b''
        max_attempts = 26

        # for _ in range(max_attempts):
        #     buffer = self.ser.read(self.frame_length)
        #     if len(buffer) == self.frame_length and buffer[0] == 0xAA:
        #         # 进一步校验校验码等
        #         self.response = buffer
        #         break
        #     else:
        #         print(f"异常帧（len={len(buffer)}）：{buffer.hex()}")
        #         self.ser.reset_input_buffer()
        #         time.sleep(0.01)

        for _ in range(max_attempts):
            chunk = self.ser.read(self.frame_length - len(self.response))
            self.response += chunk
            if len(self.response) == self.frame_length:
                break
            # 保护机制(解决“got 1 bytes”问题)：如果只读到1字节，很可能是错误残帧，立即丢弃并重启
            if len(self.response) == 1:
                print(f"收到的帧长度不完整:只有{len(self.response)} 字节")
                self.ser.reset_input_buffer()
                self.response = b''  # 清除无效内容，准备下一次重试
                time.sleep(0.05)
            # if len(self.response) == 2:
            #     print("再收一个字节")
            # if len(self.response) == 3:
            #     print("第三个字节!")
            # if len(self.response) == 15:
            #     print(f"现在应该是第15个字节{len(self.response)}")
        # else:
        #     print(f"完成循环,应该是{len(self.response)}个字节")

        if len(self.response) != self.frame_length:
            print(f"收到的帧长度不完整，已忽略")
            # self.sin_Out("收到的帧长度不完整: {len(self.response)} 字节，已忽略")
            return None  # 返回 None 表示读取失败，调用者应当检查
            # raise ValueError(f"Invalid frame length received: got {len(self.response)} bytes")

        if sum(self.response[:25]) & 0xFF != self.response[25]:
            # print("[⚠通信警告] 校验和错误，已忽略该帧")
            # return None
            raise ValueError("Checksum error in received frame")

        return self.response

    # 设置设备为远程控制模式 (命令字 20H)
    def set_remote_mode(self, enable=True):

        mode = 0x01 if enable else 0x00
        self.send_Frame(0x20, [mode])

    # """设置工作模式 (命令字 5DH)"""
    # 0: FIXED (固定模式)  1: SHORT (短路模式)      2: TRANSITION (动态模式)
    # 3: LIST (列表模式)   4: BATTERY (电池测试模式)
    def set_operation_mode(self, mode):

        self.send_Frame(0x5D, [mode])

    #  """控制负载输入状态 (命令字 21H)"""
    #  state: 0=OFF, 1=ON
    def set_input_state(self, state):

        self.send_Frame(0x21, [state])

    # """读取电压、电流和功率值 (命令字 5FH)"""
    def read_Measurements(self):

        for _ in range(3):  # 最多重试3次
            self.send_Frame(0x5F, read_reply=False)
            time.sleep(0.1)
            response = self.receive_Frame()
            if response is not None:
                voltage = self.parse_Value(response[3:7]) / 1000.0  # 单位: V (1mV/LSB)
                current = self.parse_Value(response[7:11]) / 10000.0  # 单位: A (0.1mA/LSB)
                power = self.parse_Value(response[11:15]) / 1000.0  # 单位: W (1mW/LSB)
                return voltage, current, power
            else:
                print("测量过程中发生收帧错误！")
            time.sleep(0.05)  # 延迟后重试
        # 一般事不过三！
        print("三次尝试均失败，返回默认值！")
        # raise RuntimeError("读取测量数据失败")  # 彻底失败时报错

    # def read_Measurements(self):

    #     response = self.send_Frame(0x5F)
    #     if response is None:
    #         print("[通信失败] 无法读取测量数据，返回默认值")
    #         # self.sin_Out.emit("[通信失败] 无法读取测量数据，返回默认值")
    #         return 0.0, 0.0, 0.0
    #
    #     # 解析测量值（小端格式）
    #     voltage = self.parse_Value(response[3:7]) / 1000.0  # 单位: V (1mV/LSB)
    #     current = self.parse_Value(response[7:11]) / 10000.0  # 单位: A (0.1mA/LSB)
    #     power = self.parse_Value(response[11:15]) / 1000.0  # 单位: W (1mW/LSB)
    #     return voltage, current, power
        #
        # status_15 = list(format(response[15], '08b'))
        # status_16 = list(format(response[16], '08b'))
        # status_17 = list(format(response[17], '08b'))
        # list是将8位2进制的一个字符串转换为列表； format（a，"08b"）将16进制直接转化为8位2进制
        # print(bin(response[15])[2:].zfill(8))  # 将16进制转化为2进制并去掉前缀0b然后补齐为8位二进制

        # 解析状态寄存器
        # status = {
        #     # 注意这里应为倒着来的，如第十六字节response[15]为00011100，那第三位、第四位应为1、1；而非0、1.
        #     # 即：从右往左数，最低位是第 1 位
        #     # 比如    28:  00011100
        #     #  0x02: & 00000010
        #     #     -------------这是校验第二位是否为1，但仪器手册的第二个bit(远程控制模式)是二进制数的第5位，而非第2位！
        #     # Result:  00000000
        #     # 可以有两种算法：1、计算校验；2、字符串转列表校验（可读性强）
        #     # 1、例如以下代码是计算第三位是否为1：
        #     # 'sense': bool(response[15] & 0x04),  # 远程测量模式状态
        #     #     28:  00011100
        #     #  0x04: & 00000100
        #     #     -------------
        #     # Result:  00000100  （即 `4`） bool（4）= True
        #     # ==============================
        #     # 我们选择第二种算法：
        #     # bit          位值               对应的列表地址
        #     # 0         第七位 ...               [1]
        #     # 1         第六位 ...               [2]
        #     # 2         第五  远程控制            [3]
        #     # 3         第四  输出状态            [4]
        #     # 4         第三  本地键Local         [5]
        #     # 5         第二  远程测量模式         [6]
        #     # 6         第一  ...                [7]
        # #     'remote': bool(int(status_15[3])),  # 远程控制状态
        # #     'output': bool(int(status_15[4])),  # 输出状态
        # #     # 'sense': bool(status_15[5]),  # 远程测量模式状态
        # #     # status_16与status_17不知道对不对...?
        # #     # 'ov': bool(status_16[1]),  # 过压状态
        # #     'oc': bool(int(status_16[2])),  # 过流状态
        # #     # 'op': bool(status_16[3]),  # 过功率状态
        # #     # 'sv': bool(status_16[5]),  # 远程量测端子没接
        # #     'oh': bool(int(status_16[4]))   # 过温度状态
        # # }
        # #
        # # print(f"电压: {voltage:.3f} V")
        # # print(f"电流: {current:.4f} A")
        # # print(f"功率: {power:.3f} W")
        # # print(f"状态: 远程模式={status['remote']}, 输出={status['output']}")
        # # # print(f"保护: OV={status['ov']}, OC={status['oc']}, OP={status['op']}, OH={status['oh']}")
        # # # print(f"量测端子：SV={status['sv']}")
        # #
        # # return voltage, current, power, status

    # 扫描电流 基于I—V曲线原理版本
    def measure_iv_curve_sense(
            self, coarse_pts=25, fine_pts=60,
            settle_small=0.5, settle_big=2, avg_cnt=3):
        """
        I-V 扫描（Kelvin Sense）最终版
        • 远端 Sense 测电压；电流仍由 IT8500 内部测量
        • 自动识别电流方向，所有结果皆为“正向电流”幅值
        • 低照/暗态 (<1 mA) 自动安全退出
        """
        # ---------- 0. Voc ----------
        self.set_input_state(0)
        Voc = self.read_Measurements()[0]
        # voc_arr = [self.read_Measurements()[0] for _ in range(avg_cnt)]
        # Voc = float(np.mean(voc_arr))

        # ---------- 1. Isc ----------
        self.set_operation_mode(0)  # FIXED
        self.send_Frame(0x28, [0])  # CC

        Max_CURRENT = 0x00
        self.send_Frame(0x2B, [Max_CURRENT])
        self.set_operation_mode(1)  # SHORT
        self.set_input_state(1)
        time.sleep(settle_big)
        isc_arr = [self.read_Measurements()[1] for _ in range(avg_cnt)]
        Isc_raw = float(max(isc_arr))
        self.set_input_state(0)

        # 若几乎无光 / 无电流，则直接返回
        if abs(Isc_raw) < 1e-3:  # <1 mA 视作“暗态”
            self.data_elecload = {
                "Voc": round(Voc, 4),
                "Isc": 0.0,
                "Pmax": 0.0,
                "Ipmax": 0.0,
                "Vpmax": 0.0,
                "FF": 0.0,
                "C_v": 0.0
            }
            return self.data_elecload

        # ---------- 2. 电流方向 & 幅值 ----------
        sign_dir = -1 if Isc_raw < 0 else 1  # 电子负载取负值？→ 反向
        Isc = abs(Isc_raw)

        # ---------- 3. 切 CC 模式 ----------
        self.set_operation_mode(0)  # FIXED
        self.send_Frame(0x28, [0])  # CC
        self.set_input_state(1)

        # ---------- 4. 粗扫 ----------
        i_vec1 = np.linspace(0, 0.8 * Isc, coarse_pts)
        v1, i1 = [], []
        for mag in i_vec1:
            code = int(mag / 1e-4)  # 0.1 mA/LSB
            self.send_Frame(0x2A, list(code.to_bytes(4, 'little')))
            time.sleep(settle_small)
            v_meas, i_meas, *_ = self.read_Measurements()
            v1.append(v_meas)
            i1.append(abs(i_meas))  # 取幅值（正）

        # ---------- 5. 细扫 ----------
        i_start = max(1e-6, 0.8 * Isc)
        i_stop = max(1e-5, Isc)
        i_vec2 = np.linspace(i_start, i_stop, fine_pts)
        v2, i2 = [], []
        for mag in i_vec2:
            code = int(mag / 1e-4)
            self.send_Frame(0x2A, list(code.to_bytes(4, 'little')))
            time.sleep(settle_big)
            v_meas, i_meas, *_ = self.read_Measurements()
            v2.append(v_meas)
            i2.append(abs(i_meas))

        self.set_input_state(0)  # 扫描完毕

        # ---------- 6. 数据合并并保证单调 ----------
        currents = np.concatenate([i1, i2])
        voltages = np.concatenate([v1, v2])
        powers = currents * voltages

        # 排序 + 去重
        idx = np.argsort(currents)
        currents, voltages, powers = currents[idx], voltages[idx], powers[idx]
        currents, uniq_idx = np.unique(currents, return_index=True)
        voltages, powers = voltages[uniq_idx], powers[uniq_idx]

        if len(currents) < 5:
            raise RuntimeError("有效扫描点不足 5 个，检查通讯或硬件连接")

        # ---------- 7. CubicSpline 拟合功率曲线 ----------
        cs = CubicSpline(currents, powers)
        dense_i = np.linspace(currents[0], currents[-1], 2000)
        dense_p = cs(dense_i)
        idx_max = int(np.argmax(dense_p))
        Ipmax, Pmax = float(dense_i[idx_max]), float(dense_p[idx_max])
        Vpmax = float(np.interp(Ipmax, currents, voltages))

        # ---------- 8. Voc, Isc 线性外插 ----------
        # IT8500测量电流的量程最高精度为0.1mA，是有硬件限制的！即currents原始电流点。
        # 但经过拟合插值后Isc与Ipmax都能得到0.1mA单位下保留后三位小数点的精确度。即数学运算计算出来的电流值。
        # 所以可以用IT8500来实现SMU2450类似的测量精度与数据，只不过测量速度后者测一轮（12个）是30s前者测一轮（12个）是30mins！
        # 拘泥于硬件苦痛，那就算法飞升！
        with warnings.catch_warnings():  # 忽略红字报错：RankWarning: Polyfit may be poorly conditioned
            warnings.simplefilter('ignore', RankWarning)
            Voc_lin = float(np.polyval(np.polyfit(currents[:5], voltages[:5], 1), 0))
            Isc_lin = float(np.polyval(np.polyfit(voltages[-5:], currents[-5:], 1), 0))
            FF = Pmax / (Voc_lin * Isc_lin) * 100.0

        self.data_elecload = {
            "Voc": round(Voc_lin, 4),
            "Isc": round(Isc_lin * 1000, 3),
            "Pmax": round(Pmax * 1000, 3),
            "Ipmax": round(Ipmax * 1000, 3),
            "Vpmax": round(Vpmax, 4),
            "FF": round(FF, 2),
            "C_v":round(Voc_lin, 4)
        }

        return self.data_elecload

    # 将4字节小端数据转换为整数
    def parse_Value(self, bytes_data):
        """将4字节小端数据转换为整数"""
        return int.from_bytes(bytes_data, byteorder='little', signed=False)

    def close_Elecload(self):
        try:
            self.set_input_state(0)  # 确保负载关闭
            self.set_remote_mode(False)  # 返回本地控制
        except:
            pass
        self.ser.close()

class SMU2450():

    def __init__(self):
        # 定义测量的参数名
        self.Voc = None
        self.Isc = None
        self.Pmax = None
        self.b = None
        self.Ipmax = None
        self.Vpmax = None
        self.FF = None
        self.C_v = None

        self.rm = visa.ResourceManager()
        print(self.rm.list_resources())
        try:
            # self.B2450 = self.rm.open_resource("GPIB1::18::INSTR")
            self.B2450 = self.rm.open_resource("GPIB0::15::INSTR")  # 光电池专用内部参数改
        except:
            mbox = QMessageBox.about(self, u'警告', u"\nB2450连接错误")

        # try:
        #     self.A2651 = self.rm.open_resource("GPIB3::26::INSTR")
        # except:
        #     mbox = QMessageBox.about(self, u'警告', u"\nA2651连接错误")
        #     self.sin_Out.emit(u'警告', u"\nA2651连接错误")

    # 循环扫描测试逻辑
    def make_excel_control_A_BIG_loop(self):

        # self.A2651.write("smua.source.output = smua.OUTPUT_ON")
        # time.sleep(0.5)
        time.sleep(1)
        self.B2450.write("reset()")
        self.B2450.write("smu.measure.func = smu.FUNC_DC_CURRENT")
        self.B2450.write("smu.source.func = smu.FUNC_DC_VOLTAGE")
        self.B2450.write("smu.source.ilimit.level = 1")
        self.B2450.write("smu.source.output = smu.ON")
        a = self.B2450.query("print(smu.measure.read())")
        a_1 = round(float(a.strip()), 3)
        # print(a_1)
        cur_end = a_1 - 0.02
        # print(cur_end)
        self.B2450.write("smu.source.output = smu.OFF")
        # self.A2651.write("smua.source.output = smua.OUTPUT_OFF")

        path_jb = 'D:/Photocell/PhotocellAging_Data/脚本.txt'
        list_1 = [] # 配置文件参数的列表
        with open(path_jb, 'r', encoding='utf-8') as test:
            for line in test:
                line_1 = line.rstrip()
                list_mode_1 = line_1.split(' ')
                list_1.append(list_mode_1[1])
        # print(list_1)
        point_1 = int(list_1[14])
        mea_delay = float(list_1[16])
        test.close()

        # self.A2651.write("smua.source.output = smua.OUTPUT_ON")
        self.B2450.write("reset()")
        self.B2450.write(
            "smu.measure.configlist.set('active', 1, smu.FUNC_DC_CURRENT, smu.ATTR_MEAS_RANGE, 1.000000e-06)")
        self.B2450.write("smu.measure.func = smu.FUNC_DC_VOLTAGE")
        self.B2450.write("smu.source.func = smu.FUNC_DC_CURRENT")

        self.B2450.write("smu.source.range = 1.000000e+00")
        self.B2450.write("smu.source.autorange = smu.OFF")

        self.B2450.write("smu.measure.range = 2.000000e+01")
        self.B2450.write("smu.measure.autorange = smu.OFF")
        self.B2450.write("smu.source.level = 1.00000e-01")
        self.B2450.write("smu.measure.autozero.enable = smu.OFF")
        self.B2450.write("smu.source.readback = smu.ON")
        self.B2450.write("smu.measure.displaydigits = smu.DIGITS_6_5")
        self.B2450.write("smu.measure.nplc = 1.000000e-02")
        self.B2450.write("smu.source.autodelay = smu.OFF")
        self.B2450.write("smu.source.delay = 1.000000e-02")
        self.B2450.write("smu.source.sweeplinear('LinearSweep', -0.000000, " + str(cur_end) + "," + str(
            point_1) + ", smu.DELAY_AUTO , 1, smu.RANGE_FIXED, smu.ON, smu.OFF, defbuffer1)")
        # 50微秒至1000s
        self.B2450.write("trigger.model.load('Empty')")

        self.B2450.write("trigger.model.setblock(1, trigger.BLOCK_BUFFER_CLEAR)")

        self.B2450.write("trigger.model.setblock(2, trigger.BLOCK_CONFIG_RECALL, 'LinearSweep', 1)")
        self.B2450.write("trigger.model.setblock(3, trigger.BLOCK_SOURCE_OUTPUT, smu.ON)")
        self.B2450.write("trigger.model.setblock(4, trigger.BLOCK_BRANCH_ALWAYS, 6)")
        self.B2450.write("trigger.model.setblock(5, trigger.BLOCK_CONFIG_NEXT, 'LinearSweep')")
        self.B2450.write("trigger.model.setblock(6, trigger.BLOCK_BRANCH_ON_EVENT, trigger.EVENT_SOURCE_LIMIT, 13)")
        self.B2450.write("trigger.model.setblock(7, trigger.BLOCK_DELAY_CONSTANT," + str(mea_delay) + ")")
        self.B2450.write("trigger.model.setblock(8, trigger.BLOCK_MEASURE_DIGITIZE, defbuffer1, 1)")
        self.B2450.write(
            "trigger.model.setblock(9, trigger.BLOCK_BRANCH_LIMIT_CONSTANT, trigger.LIMIT_BELOW, 0, 15, 11, 0)")
        # self.B2450.write(
        #     "trigger.model.setblock(9, trigger.BLOCK_BRANCH_LIMIT_CONSTANT, trigger.LIMIT_BELOW, 0, 15, 11, 0)")
        self.B2450.write("trigger.model.setblock(10, trigger.BLOCK_BRANCH_COUNTER," + str(point_1) + ", 5)")
        self.B2450.write("trigger.model.setblock(11, trigger.BLOCK_SOURCE_OUTPUT, smu.OFF)")
        self.B2450.write("trigger.model.setblock(12, trigger.BLOCK_BRANCH_ALWAYS, 0)")
        self.B2450.write("trigger.model.setblock(13, trigger.BLOCK_SOURCE_OUTPUT, smu.OFF)")
        self.B2450.write("trigger.model.setblock(14, trigger.BLOCK_LOG_EVENT, 2733, 'source limit exceeded')")
        self.B2450.write("trigger.model.initiate()")
        self.B2450.write("waitcomplete()")

        time.sleep(2)

        self.B2450.write("print(defbuffer1.n)")
        m = self.B2450.read()
        n = m.rstrip()
        # print(n)
        self.B2450.write("printbuffer(1," + str(n) + ", defbuffer1.sourcevalues, defbuffer1.readings)")
        # 读出原始数据保存到s
        s = self.B2450.read()
        # self.A2651.write("smua.source.output = smua.OUTPUT_OFF"
        self.B2450.write("defbuffer1.clear()")
        strlist = s.split(",")
        # 创建列表存放采集到原数据
        list1 = []
        for i in range(len(strlist)):
            list1.append(round(float(strlist[i]), 9))
        # 将原数据分割为电流列表和电压列表
        ilist = list1[::2].copy()
        vlist = list1[1::2].copy()
        for i in range(0, len(vlist)):
            if vlist[i] < 0:
                vlist[i] = 0
        # print(len(ilist))
        # print(len(vlist))

        for i in range(0, len(vlist)):
            ilist[i] = ilist[i] * -1000
        plist = []
        for i in range(0, len(vlist)):
            plist.append((ilist[i] * vlist[i]))

        self.B2450.write("smu.measure.func = smu.FUNC_DC_VOLTAGE")
        self.B2450.write("smu.measure.autorange = smu.ON")
        self.B2450.write("smu.measure.count = 1")
        self.B2450.write("smu.source.func = smu.FUNC_DC_CURRENT")
        self.B2450.write("smu.source.level = -0.8e-7")
        self.B2450.write("smu.source.vlimit.level = 21")

        self.B2450.write("smu.source.output = smu.ON")
        self.B2450.write("smu.measure.read(defbuffer1)")

        self.B2450.write("print(defbuffer1[1])")
        s = self.B2450.read()
        self.B2450.write("smu.source.output = smu.OFF")
        C_v_1 = s.rstrip()
        self.C_v = round(float(C_v_1), 3)
        self.Voc = round(vlist[0], 3)
        self.Isc = round(ilist[len(ilist) - 1], 3)
        self.Pmax = round(max(plist), 3)
        self.b = plist.index(max(plist))
        self.Ipmax = round(ilist[self.b], 3)
        self.Vpmax = round(vlist[self.b], 3)
        self.FF = round(self.Pmax / (self.Voc * self.Isc) * 100, 3)

class MyThread(QThread):
    # 定义主线程与子线程通信的信号
    sin_Out = pyqtSignal(str)
    sin_lineEdit = pyqtSignal(str)
    number_define = pyqtSignal(str)
    trigger_PDtest = pyqtSignal()  # 执行信号
    MK_rebuild = pyqtSignal(str)  # 传递给子线程手动录入的编码值信号
    parameter_list = pyqtSignal(list)  # 传到主线程的参数(列表)信号
    MK_show = pyqtSignal(list)  # 传到主线程的编码值(列表)信号
    export_period_signal = pyqtSignal(str)

    def __init__(self):

        super().__init__()
        # # 创建电子负载对象 # #
        self.elecload = IT8500(port='COM5', elecload_baudrate=38400)
        # # 创建2450源表对象 # #
        # self.smu = SMU2450()
        self.sweep_command = False
        self.read_command = False
        self.run_command = False
        self.stop_command = False
        # self.save_excel_500command = False

        self.ser = serial.Serial()  # 扫码枪串口
        self.ser_PDtest = serial.Serial()
        self.wb = openpyxl.Workbook()  # 初始化新的Workbook对象
        self.rm = visa.ResourceManager()
        print(self.rm.list_resources())

        self.data_txt = 'D:/Photocell/PhotocellAging_Data/data.txt'  # 存入数据的txt
        # self.data_txt = 'D:/Photocell/PhotocellAging_Data/data_test.txt'  # 调试时存入数据的txt
        self.export_period_value = 500
        self.local_time = None
        self.data_all_txt = []
        self.MK_code_list = []
        self.excel_path_list = []
        self.ye = 1  # 循环测试的次数
        self.codetin_list = []

    # 子线程中传递主线程赋予光电池数目的槽函数
    def number_battery(self,u):

        self.number_define_true = u
        print(f'光电池的数目为：{u}')

    # 子线程中传递主线程手动写入编码值与历史电池编号的槽函数
    def MK_codetin(self, MK):

        self.codetin_list.append(MK)

    def set_export_period(self, period):
        try:
            val = int(period)
            if val > 0:
                self.export_period_value = val
                print(f"Export period set to: {self.export_period_value}")
        except ValueError:
            print("Invalid export period")

    # 恭喜你！找到了子线程的运行逻辑！
    def run(self):

        while True:
            if self.sweep_command or self.codetin_list:
                self.MK_receive()
            if self.read_command:
                if self.check_elecload() and self.connect_PDtest():
                    self.initialize_PDtest()
                else:
                    self.read_command = False
            if self.run_command:
                try:
                    if self.check_elecload():
                    # 设置远程模式
                        self.elecload.set_remote_mode()
                        self.send_PDtest()
                except Exception as e:
                    self.sin_Out.emit(f"运行异常: {e}")
                    self.run_command = False
                    # 发生异常时尝试关闭负载连接，避免状态不一致
                    try:
                        self.elecload.close_Elecload()
                    except:
                        pass

            if self.stop_command:
                # self.A2651.write("smua.source.output = smua.OUTPUT_OFF")
                self.elecload.close_Elecload()
                self.sin_Out.emit("正在生成Excel文件...")
                self.preprocess_data()
                self.txt_to_sheets()
                self.generate_plots()
                self.sheets_to_files()
                self.backup_to_nas()
                self.sin_Out.emit("Excel文件生成完毕！")
                self.stop_command = False
            time.sleep(0.001)

    # 扫码生成excel前的判断工作：新电池是扫码录入还是手动录入编码，旧电池是检索历史编号
    def MK_receive(self):

        if self.codetin_list:
            data = self.codetin_list.pop(0)
            self.make_excels(data)
            return

        if self.sweep_command:
            try:
                num = self.ser.inWaiting()
            except Exception as e:
                # print(f"Error reading from serial port: {e}")
                # self.ser.close()
                return None

            if num > 0:
                data = self.ser.read(num).decode('utf-8').replace(" ", "").replace("\r", "")
                self.make_excels(data)


    # 生成包含光电池编码(sheet)的Excel
    def make_excels(self, data):

        # 查重，避免重复编码录入
        if data in self.MK_code_list:
            self.sin_Out.emit(f'重复录入编码{data}，已忽略！')
            return

        self.MK_code_list.append(data)
        # 将编码列表发给子线程显示
        self.sin_Out.emit(f'编码：{data}')
        # self.sin_Out.emit(str(data))
        self.sin_lineEdit.emit(str(data))  # 写入设置
        base_path = 'D:/Photocell/PhotocellAging_Data/模版表单'
        folder_path = os.path.join(base_path, data[:12])
        self.sheet_name = data  # sheet名为扫到的编号
        if not os.path.exists(folder_path):
            os.makedirs(folder_path)
            self.sin_Out.emit("文件夹已创建")
        # Excel文件路径
        self.excel_path = os.path.join(folder_path, f"{self.sheet_name}.xlsx")  # 每个光电池对应一个数据表
        modelexcel = 'D:/Photocell/PhotocellAging_Data/Agingmodel.xlsx'
        if not os.path.exists(self.excel_path):
            shutil.copy(modelexcel, self.excel_path)
            self.sin_Out.emit("Excel模板文件已复制")
        self.excel_path_list.append(self.excel_path)

    # 检查电子负载是否连接
    def check_elecload(self):

        if self.elecload.ser.is_open:
            # self.sin_Out.emit("电子负载已连接")
            return True
        else:
            try:
                self.elecload.ser.open()
                self.sin_Out.emit("电子负载已重新连接！")
                return True
            except Exception as e:
                self.sin_Out.emit(f"电子负载连接失败: {e}")
                return False

    # 创建一个串口连接对象，用于PD老化测试模块通信
    def connect_PDtest(self):

        self.ser_PDtest.port = str(valid_ports)
        # self.ser_PDtest.port = 'COM17'
        self.ser_PDtest.baudrate = 115200
        self.ser_PDtest.bytesize = 8
        self.ser_PDtest.stopbits = 1
        self.ser_PDtest.parity = "N"  # 奇偶校验位
        self.ser_PDtest.timeout = 0.1

        if self.ser_PDtest.is_open:
            return True
        try:
            self.ser_PDtest.open()
            return True
        except Exception as e:  # 捕获所有继承自 Exception 的异常（不包括 SystemExit, KeyboardInterrupt 等）
            if "Port is already open" in str(e):
                print(f"提示: {e}")
                return True
            print(f'An unexpected error occurred: {e}')
            return False

    # 打开串口以及设定待发送的数据
    def initialize_PDtest(self):
        #  梦想开始的地方
        if self.ser_PDtest.is_open:
            print(f"串口 {self.ser_PDtest.port} 已成功打开")
        else:
            print(f"无法打开串口 {self.ser_PDtest.port}")
            return
        #  十六进制
        self.data_init = "00 01 02 03 04 05 06 07 08 09 0A 0B " \
                         "0C 0D 0E 0F 10 11 12 13 14 15 16 17 " \
                         "18 19 1A 1B 1C 1D 1E 1F 20 21 22 23 " \
                         "24 25 26 27 28 29 2A 2B 2C 2D 2E 2F " \
                         "30 31 32 33 34 35 36 37 38 39 3A 3B " \
                         "3C 3D 3E 3F 40 41 42 43 44 45 46 47"
        self.values_init = self.data_init.split()
        self.values = [[int(value, 16)] for value in self.values_init]
        # self.number_define = int(input('请输入接入光电池的个数'))
        self.values_define = self.values[0:int(self.number_define_true)]
        print(self.values_define)
        self.read_command = False
        self.MK_show.emit(list(self.MK_code_list))  # 在ui界面展示编码值
        self.run_command = True

    # 定时器触发！读取周期触发！
    def flag_Turn(self):

        # if self.run_command or self.save_excel_500command:
        if self.run_command or self.stop_command:
            self.sin_Out.emit(f"定时器触发异常，请检查读取周期是否太短！")
            return

        self.ye += 1
        self.sin_Out.emit(f'正在连续执行第{self.ye}轮扫描...')
        self.run_command = True

        # 设定每测试500轮数据后进行Excel提取
        if self.ye % self.export_period_value == 0:
            # self.save_excel_500command = True
            self.stop_command = True
            self.sin_Out.emit(f"本轮测试后将txt生成xlsx文件并导入到Nas(每{self.export_period_value}轮扫描触发)...")

    # 发送数据到串口，并将测得的数据实时记录在Txt文本中
    def send_PDtest(self):

    # while True:
        for byte in self.values_define:
            self.ser_PDtest.write(byte)  # 将字符串编码为字节并发送 PD测试平台必须接收字节！
            print(f"已发送数据: {byte}")
            time.sleep(0.1)  # 增加延迟确保硬件响应
            # 采用电子负载IT8500测量时的函数：
            self.elecload.measure_iv_curve_sense()
            # 采用smu测量时的函数：
            # self.smu.make_excel_control_A_BIG_loop()
            self.txt_generator() # 测一个记录一个
            time.sleep(1)
        self.txt_write()
        self.sin_Out.emit("已写入txt文件！")
        self.run_command = False
        # self.stop_command = True

    # 将老化测试数据迭代在一个列表中
    def txt_generator(self):

        self.local_time = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime())
        # 采用smu测量时的数据：
        # self.data_all = [self.local_time, self.smu.Voc, self.smu.Isc, self.smu.Pmax, self.smu.Ipmax, self.smu.Vpmax, self.smu.FF, self.smu.C_v]
        self.data_all = [self.local_time,
                         self.elecload.data_elecload['Voc'],
                         self.elecload.data_elecload['Isc'],
                         self.elecload.data_elecload['Pmax'],
                         self.elecload.data_elecload['Ipmax'],
                         self.elecload.data_elecload['Vpmax'],
                         self.elecload.data_elecload['FF'],
                         self.elecload.data_elecload['C_v']]
        print(self.data_all)
        self.data_all_txt.append(self.data_all)
        return self.data_all_txt

    # 以每隔设定光电池的数量间隔写入数据
    def txt_write(self):

        self.parameter_list.emit(self.data_all_txt)  # 向主线程发送实时显示ui的数据
        # 之前调试的时候没有设置时停，数据会累加，需要每隔XX个光电池换行。加入时停后已经不需要这个分割了！每一轮都会写入，然后清空。
        # self.chunks = [self.data_all_txt] 这行可以代替下面的列表推导式！
        self.chunks = [self.data_all_txt[i:i + int(self.number_define_true)] for i in
                       range(0, len(self.data_all_txt), int(self.number_define_true))]
        #  [[[1],[2],[3]]]
        with open(self.data_txt, "a", encoding='utf-8') as data_txt:
            for chunk in self.chunks:
                #  [[1],[2],[3]]
                # 将每个chunk中的元素转换为字符串并用逗号分隔
                chunk_str = ','.join(map(str, chunk))
                #  [1],[2],[3]
                # 写入文件并换行
                data_txt.write('{}\n'.format(chunk_str))
        data_txt.close()
        self.data_all_txt = []

    # 将data.txt里的数据预处理，方便写入Excel
    def preprocess_data(self):

        self.scans = []
        if not os.path.exists(self.data_txt):
            return []

        with open(self.data_txt, 'r') as file:
            raw_data = file.read().strip()

        if not raw_data:
            return []

        # 修复数据格式：将数据按行分组
        groups = raw_data.split('\n')
        for group in groups:
            scan_data = []
            # group代表一次扫描中所有电池的数据
            # 格式如: [time,v,i...],[time,v,i...]
            group = group.strip().replace('],[', ']~[').replace('[', '').replace(']', '')
            rows = group.split('~')  # 分隔每行数据
            for row in rows:
                elements = row.split(',')
                if len(elements) < 2: continue
                timestamp = elements[0].strip().strip("'")  # Extract timestamp
                data = [
                    float(el) if el.replace('.', '', 1).isdigit() else el.strip().strip("'")
                    for el in elements[1:]
                ]
                data_list = [timestamp] + data
                scan_data.append(data_list)
            self.scans.append(scan_data)
        return self.scans  # 返回按扫描轮次分组的数据

    # 将处理好的数据输出到指定数量(光电池数量)的sheet中
    def txt_to_sheets(self):
        # 重置Workbook对象，防止复用导致图像流关闭错误
        self.wb = openpyxl.Workbook()
        self.worksheets = []
        headers = ['Time','Voc', 'Isc', 'Pmax', 'Ipmax', 'Vpmax', 'FF', 'C_V']  # 设置表头

        # 根据当前的MK_code_list创建对应数量的sheet
        for i in range(len(self.MK_code_list)):
            self.ws = self.wb.create_sheet(title = self.MK_code_list[i])
            self.ws.append(headers) # 写入表头
            self.worksheets.append(self.ws)

        # 删除默认生成的第一个空工作表（"Sheet"）
        if 'Sheet' in self.wb.sheetnames:
            del self.wb['Sheet']

        # 将数据按顺序分发到各个工作表
        # self.scans 是一个列表，每个元素是一次扫描的所有电池数据列表
        for scan in self.scans:
            for idx, battery_data in enumerate(scan):
                # 确保索引不超过当前sheet数量（应对电池数量增加的情况）
                if idx < len(self.worksheets):
                    self.worksheets[idx].append(battery_data)
                else:
                    # 如果数据比sheet多（比如中途增加了电池但没更新MK_code_list），这里可以选择忽略
                    # 所以电池的数目在一个data.txt中要只增不减，否则会有多的数据无法写入
                    pass

        # 保存 Excel 文件
        self.wb.save(r"D:/Photocell/PhotocellAging_Data/testdata/photocell_data.xlsx")
        print("数据已成功写入 Excel 文件！")

    # 将sheet分解成多个光电池性能指标的excel
    def sheets_to_files(self):

        # wb = load_workbook('W:/15 光电池老化测试数据/testdata/photocell_data.xlsx')
        # sheet_names = wb.sheetnames

        output_dir = 'D:/Photocell/PhotocellAging_Data/battery_excel'  # 输出目录

        if not os.path.exists(output_dir):
            os.makedirs(output_dir)

        # for idx, sheet_name in enumerate(sheet_names):
        for idx, sheet_name in enumerate(self.wb.sheetnames):
            # 获取对应的模板文件路径（假设模板文件数量与sheet数量相匹配）
            template_path = self.excel_path_list[idx]  # 使用取余操作以循环使用模板

            # 加载模板文件
            template_wb = load_workbook(template_path)
            # 获取模板中的第一个工作表（或根据需要选择其他工作表）
            self.template_ws = template_wb.active

            original_sheet = self.wb[sheet_name]
            # original_sheet = wb[sheet_name]
            # min_row = 2:是从第二行开始写进去模版文件中，因为sheet表们第一行是表头
            for r_idx, row in enumerate(original_sheet.iter_rows(min_row=2,values_only=True), 4):
                for c_idx, value in enumerate(row, 1):
                    self.template_ws.cell(row=r_idx, column=c_idx, value=value)

            # 保存新的Excel文件到输出目录
            output_file = os.path.join(output_dir, f"{sheet_name}.xlsx")
            template_wb.save(output_file)
            print('ye！')

    #  在对应的sheets里生成曲线图
    def generate_plots(self):
        # wb = load_workbook(r"W:/15 光电池老化测试数据/testdata/photocell_data.xlsx")
        # sheet = wb.active  # 默认第一个工作表
        # fig, ax = plt.subplots()

        for sheet in self.wb.sheetnames:
            idx = 0  # 生成图片位置索引
            # 获取所有行数据 (假设数据从第二行开始，第一行是标题)
            time_data = []
            data_dict = {
                'Voc': [], 'Isc': [], 'Pmax': [], 'Ipmax': [], 'Vpmax': [], 'FF': [], 'C_V': []
            }
            for row in self.wb[sheet].iter_rows(min_row=2, values_only=True):  # 从第二行开始读取数据
                time_data.append(row[0])
                for key, value in zip(data_dict.keys(), row[1:]):
                    data_dict[key].append(value)

                # 为每个参数创建图表并保存为图片
            for param, data in data_dict.items():  # 遍历字典中的键与参数
                fig, ax = plt.subplots()  # 为每个参数创建一个新的图形和轴对象
                float_list = [float(data_array) for data_array in data]
                ymin, ymax = np.min(float_list), np.max(float_list)
                ax.set_ylim(ymin, ymax + (0.01 * ymin))
                ax.plot(range(len(time_data)), float_list, label=param)
                ax.set_title(f'{param}-time')
                ax.set_xlabel('Time')
                ax.set_ylabel(param)
                ax.legend()

                # 将图表保存为图片
                img_buf = io.BytesIO()
                plt.savefig(img_buf, format='png')
                plt.close(fig)  # 关闭图形以避免内存泄漏
                img_buf.seek(0)

                # 插入图表图片到Excel中
                img = Image(img_buf)
                img.anchor = f'I{2 + idx * 25}' # 这里可以设置一个固定的位置，或者根据参数动态设置位置
                self.wb[sheet].add_image(img)
                idx += 1
        # 保存含图表的Excel文件
        self.wb.save(r"D:/Photocell/PhotocellAging_Data/testdata/photocell_data_with_plots.xlsx")
        print("图表已成功插入并保存到 Excel 文件！")

    def backup_to_nas(self):
        # nas_base_path = "W:/15 光电池老化测试数据"
        nas_base_path = "W:/"
        local_testdata_path = "D:/Photocell/PhotocellAging_Data/testdata"
        local_battery_excel_path = "D:/Photocell/PhotocellAging_Data/battery_excel"

        try:
            # 检查NAS根目录是否可访问
            if not os.path.exists(nas_base_path):
                self.sin_Out.emit("NAS路径不可达，跳过备份！")
                return

            nas_testdata_path = os.path.join(nas_base_path, "testdata")
            nas_battery_excel_path = os.path.join(nas_base_path, "battery_excel")

            if not os.path.exists(nas_testdata_path):
                os.makedirs(nas_testdata_path)

            if not os.path.exists(nas_battery_excel_path):
                os.makedirs(nas_battery_excel_path)

            # 1. 备份 photocell_data.xlsx
            src_file1 = os.path.join(local_testdata_path, "photocell_data.xlsx")
            dst_file1 = os.path.join(nas_testdata_path, "photocell_data.xlsx")
            if os.path.exists(src_file1):
                shutil.copy2(src_file1, dst_file1)

            # 2. 备份 photocell_data_with_plots.xlsx
            src_file2 = os.path.join(local_testdata_path, "photocell_data_with_plots.xlsx")
            dst_file2 = os.path.join(nas_testdata_path, "photocell_data_with_plots.xlsx")
            if os.path.exists(src_file2):
                shutil.copy2(src_file2, dst_file2)

            # 3. 备份 battery_excel 文件夹下的所有文件
            if os.path.exists(local_battery_excel_path):
                for item in os.listdir(local_battery_excel_path):
                    s = os.path.join(local_battery_excel_path, item)
                    d = os.path.join(nas_battery_excel_path, item)
                    if os.path.isfile(s):
                        shutil.copy2(s, d)

            self.sin_Out.emit("Excel文件已同步到Nas！")

        except Exception as e:
            # 捕获所有异常，确保不影响主程序运行
            print(f"NAS备份失败: {e}")
            self.sin_Out.emit(f"NAS备份失败(已忽略): {e}")

class MyWindow(QMainWindow):

    def __init__(self):
        super().__init__()
        self.time_seconds = 0
        self.time_minutes = 0
        self.time_hours = 0
        self.time_days = 0
        self.time_counter = 0
        # self.ui = uic.loadUi("PhotocellAgingTestStudio.ui")
        self.ui = uic.loadUi(resource_path("PhotocellAgingTestStudio.ui"))
        self.setWindowIcon(QIcon(resource_path("Photo.ico")))
        self.init_ui()

    def init_ui(self):

        self.time_sample = self.ui.timeEdit_1
        # self.layout_Code = self.ui.findChild(QVBoxLayout, 'verticalLayout_MK')  # 编码值
        # self.layout_Channel = self.ui.findChild(QVBoxLayout,'verticalLayout_CH')  # 通道标签
        # self.layout_Main = self.ui.findChild(QVBoxLayout, 'verticalLayout_Para')  # 测得数据

        self.tab = self.ui.tableWidget_show
        self.plot = self.ui.findChild(QTabWidget,'tabWidget_pic')
        self.myThread = MyThread()

        self.myThread.sin_lineEdit.connect(self.sin_lineEdit)
        self.ui.open_sweep.clicked.connect(self.sweep_code)
        self.ui.close_sweep.clicked.connect(self.port_close)
        self.ui.open_txt.clicked.connect(self.openConfigFile)
        self.ui.howtouse.clicked.connect(self.openREADME)
        self.ui.openfolder.clicked.connect(self.open_Folder)
        # 检索历史表单
        self.ui.search_battery.clicked.connect(self.loadBatteryExcel)

        self.ui.data_load_botton.clicked.connect(self.select_data_txt)
        self.ui.data_load.setText(self.myThread.data_txt)
        self.ui.export_period.setText(str(self.myThread.export_period_value))
        self.myThread.export_period_signal.connect(self.myThread.set_export_period)

        self.ui.start_button.clicked.connect(self.open)
        self.ui.stop_button.clicked.connect(self.pause)

        self.ui.pushButton_MK.clicked.connect(self.rebuild_MK)
        self.myThread.MK_rebuild.connect(self.myThread.MK_codetin)

        self.myThread.number_define.connect(self.myThread.number_battery)  # 光电池的数量，与子线程中的槽函数连接

        self.myThread.sin_Out.connect(self.my_slot)

        self.myThread.MK_show.connect(self.add_MK_auto)

        self.myThread.parameter_list.connect(self.sin_all)
        self.myThread.start()

        self.myThread.trigger_PDtest.connect(self.myThread.flag_Turn)
        self.sample_interval_timer = QTimer(self)  # 定时器1：间隔循环测试
        self.sample_interval_timer.timeout.connect(self.trigger_thread)

        self.read_timer = QTimer(self)  # 定时器2：整体运行时间
        self.read_timer.timeout.connect(self.set_timer)

        global valid_ports  # PD老化测试的串口，定义为全局变量
        valid_ports = self.find_serial_ports()
        self.ui.ser_port_PD.setText(valid_ports)

        self.Pmax_list = []  # 装Pmax的列表
        self.Time_list = []  # 装Time的列表

        # 设置实时显示的字体(暂时还没用到，用于优化UI)
        self.font = QFont()
        self.font.setFamily("Microsoft Yahei")  # 设置字体族
        self.font.setPointSize(12)  # 设置字体大小
        self.font.setBold(True)  # 设置字体为粗体（可选）
        self.font.setItalic(False)  # 设置字体不为斜体（可选）

    # UI更新每轮的数据值(输出到表格)
    def sin_all(self, parameter_list):

        self.Paras = parameter_list

        print(self.Paras)
        for i in range(len(self.Paras)):
            for j in range(len(self.Paras[i])):
                self.tab.setItem(i, j + 2 , QTableWidgetItem(str(self.Paras[i][j])))  # 第一列和第二列是CH和MK

        self.plot_display()

    # 初始化UI表格，将前两列数据(信道、编码值)显示出来
    def add_MK_auto(self, data):

        self.MKcode = data
        self.tab.clearContents()  # 清空QTableWidget
        self.tab.setRowCount(len(self.MKcode))  # 设置行数
        self.tab.setColumnCount(10)  # 设置列数
        
        self.tab.setHorizontalHeaderLabels(['Channel', 'Code', '测试时间', 'Voc', 'Isc',
                                            'Pmax', 'Ipmax', 'Vpmax', 'FF', 'C_v'])  # 设置列标题

        self.tab.resize(self.size().width(), self.size().height())

        for i in range(len(self.MKcode)):
            self.tab.setItem(i, 0, QTableWidgetItem(str(f'CH{i + 1}')))
            self.tab.setItem(i, 1, QTableWidgetItem(str(self.MKcode[i])))

    # 动态更新Pmax——Time曲线图
    def plot_display(self):

        self.plot.clear()

        # 为UI绘图提前初始化两个数据字典
        self.list_y = {str(i): [] for i in range(len(self.Paras))}
        self.list_x = {str(i): [] for i in range(len(self.Paras))}

        # 还有一种思路即从已经写入的txt文件里提取数据：时间与功率值
        for idx, para in enumerate(self.Paras):
            Pmax = para[3]
            Time = para[0]
            self.Pmax_list.append(Pmax)
            self.Time_list.append(Time)

        # 调试时你会需要他们四个print来帮助理解：
        # print(self.Time_list)
        # print(self.Pmax_list)

        for idx, data in enumerate(self.Time_list):
            num = idx % int(len(self.Paras))
            self.list_x[str(num)].append(data)
        # print(self.list_x['0'])

        for idx, data in enumerate(self.Pmax_list):
            num = idx % int(len(self.Paras))
            self.list_y[str(num)].append(data)
        # print(self.list_y['0'])

        # 绘制每个通道的功率随时间变化的图
        for channel in self.list_x:

            self.plot.addTab(QWidget(), f'CH {int(channel) + 1}')  # 动态添加Tab
            tab = self.plot.widget(int(channel))
            if tab.layout() is None:
                tab.setLayout(QVBoxLayout())
            label = QLabel(tab)
            label.setObjectName(f'label_{int(channel) + 1}')
            tab.layout().addWidget(label)
            # 这一行屁用没有，老子一下把他注释掉就调出来了，遇到喜欢报错的代码，直接铲除！
            # 遇见爱情也是一样
            # 更新：其实不是这行有错，只是我忽略了细节

            fig, ax = plt.subplots()
            ax.plot(range(len(self.list_x[channel])), self.list_y[channel], label=f'CH {int(channel) + 1 }')
            ax.set_xlabel('Time')
            ax.set_ylabel('Power')
            ax.set_title(f'Power——Time for Channel {int(channel) +1}')
            ax.legend()
            ax.grid(True)

            # 将matplotlib图保存到内存
            image_stream = io.BytesIO()
            canvas = FigureCanvas(fig)
            canvas.print_png(image_stream)
            image_stream.seek(0)

            # 将内存中的图像转换为QPixmap并设置到QLabel中
            pixmap = QPixmap()
            pixmap.loadFromData(image_stream.read())

            label.setPixmap(pixmap)

            # 清理matplotlib图形
            plt.close(fig)

    # 打开扫码枪串口
    def sweep_code(self):

        self.myThread.ser.port = self.ui.comboBox_sweep.currentText()  # 1月17日 511搭建测试平台：扫码枪串口为COM3
        self.myThread.ser.baudrate = 115200
        self.myThread.ser.bytesize = 8
        self.myThread.ser.stopbits = 1
        self.myThread.ser.parity = "N"
        try:
            self.myThread.ser.open()
        except:
            print('error')
            return None
        if self.myThread.ser.isOpen():
            self.ui.open_sweep.setEnabled(False)
        # self.timer.start(2)
        self.myThread.sweep_command = True

    # 关闭扫码枪串口
    def port_close(self):

        self.ui.open_sweep.setEnabled(True)
        try:
            self.myThread.ser.close()
        except:
            pass

    # 从文件夹中加载历史电池Excel文件，提取文件名作为电池编号
    def loadBatteryExcel(self):

        base_path = 'D:/Photocell/PhotocellAging_Data/battery_excel'
        if not os.path.exists(base_path):
            os.makedirs(base_path)

        # 打开文件选择对话框，支持多选
        files, _ = QFileDialog.getOpenFileNames(
            self,
            "选择电池Excel文件 (请按电池顺序进行选择)",
            base_path,
            "Excel Files (*.xlsx)"
        )

        if not files:
            return

        self.myThread.sin_Out.emit(f"正在导入 {len(files)} 个电池编码...")

        # 这里的files列表通常是按文件名排序的
        for file_path in files:
            # 获取文件名（不含路径）
            file_name = os.path.basename(file_path)
            # 去除扩展名，得到电池编码
            battery_code = os.path.splitext(file_name)[0]

            # 发送信号给子线程，添加到列表并处理
            self.myThread.MK_rebuild.emit(battery_code)

    # 扫描PD老化测试平台的串口并返回有效的串口号列表(其实就一个)
    def find_serial_ports(self):

        self.PDtest_ports = []
        self.ports = serial.tools.list_ports.comports()
        for port in self.ports:
            if self.test_serial_port(port.device):
                self.PDtest_ports.append(port.device)
                print(f"Valid port found: {port.device}")
            else:
                print(f"Port {port.device} did not respond.")
        return self.PDtest_ports[0]

    # 寻找PD老化测试平台的逻辑
    def test_serial_port(self, port, baudrate=115200, timeout=2):

        try:
            # 打开串口
            self.ser = serial.Serial(port, baudrate, timeout=timeout)
            # 发送一个字节的数据
            test_byte = 0x00  # 可以选择一个特定的字节来测试
            self.ser.write(test_byte.to_bytes(1, 'big'))
            # 读取返回的字节
            self.response = self.ser.read(1)
            # 关闭串口
            self.ser.close()
            # 检查是否收到相同的字节
            if len(self.response) == 1 and self.response[0] == test_byte:
                return True
        except serial.SerialException as e:
            print(f"Error accessing {port}: {e}")
        return False

    # 点击即传递给子线程手动录入的编码值
    def rebuild_MK(self):

        self.myThread.MK_rebuild.emit(self.ui.lineEdit.text())

    def select_data_txt(self):
        file_path, _ = QFileDialog.getOpenFileName(self, "选择数据保存文件", "D:/Photocell/PhotocellAging_Data", "Text Files (*.txt)")
        if file_path:
            self.ui.data_load.setText(file_path)
            self.myThread.data_txt = file_path

    # 打开配置文件
    def openConfigFile(self):

        os.startfile('D:/Photocell/PhotocellAging_Data/脚本.txt')

    def openREADME(self):

        os.startfile('D:/Photocell/PhotocellAging_Data/README.txt')

    # 打开测试文件夹
    def open_Folder(self):

        os.startfile('D:/Photocell/File/Photocell_Program')

    # 开启定时器
    def open(self):

        # 光电池的数量确定！
        self.myThread.number_define.emit(self.ui.battery_num.text())
        self.myThread.export_period_signal.emit(self.ui.export_period.text())

        # 主线程中的定时器通过self.sample_interval_timer控制触发时间间隔，用户可以在UI上动态调整定时。
        time_list = str(self.time_sample.time())[19:-1].split(", ")
        time_sample_hours = int(time_list[0])
        time_sample_minutes = int(time_list[1])
        time_sample_seconds = int(time_list[2])
        interval_ms = (time_sample_hours * 3600 + time_sample_minutes * 60 + time_sample_seconds) * 1000
        self.sample_interval_timer.start(interval_ms) # 开始触发定时器

        # 读取时长计时单位：1s，即每秒更新一次时间显示
        self.read_timer.start(1000)

        # self.open执行后就要开始初始化并连接串口了！
        self.myThread.read_command = True

        self.ui.start_button.setEnabled(False)
        self.ui.stop_button.setEnabled(True)

    # 关闭定时器
    def pause(self):

        self.sample_interval_timer.stop()
        self.read_timer.stop()
        self.myThread.stop_command = True
        self.myThread.time_days = 0
        self.myThread.time_hours = 0
        self.myThread.time_minutes = 0
        self.myThread.time_seconds = 0

        self.ui.start_button.setEnabled(True)
        self.ui.stop_button.setEnabled(False)

    # 该函数用于触发子线程的 self.flag_Turn
    def trigger_thread(self):

        # trigger_PDtest是用于子线程、定义在子线程的信号
        self.myThread.trigger_PDtest.emit()

    # 函数：读取时长
    def set_timer(self):

        if self.time_seconds >= 60:
            self.time_minutes += 1
            self.time_seconds = 0
        if self.time_minutes >= 60:
            self.time_hours += 1
            self.time_minutes = 0
        if self.time_hours >= 24:
            self.time_days += 1
            self.time_hours = 0

        times_show = str(self.time_days) + "天" + self.length_limit(str(self.time_hours), 2) + "时" + \
                     self.length_limit(str(self.time_minutes), 2) + "分" + self.length_limit(str(self.time_seconds), 2) \
                     + "秒"
        self.ui.timer_show.setText(times_show)

        self.time_seconds += 1
        self.time_counter += 1

    # 将待发送数据位调整为指定长度
    def length_limit(self, str_data, length):

        for i in range(len(str_data), length):
            str_data = "0" + str_data
        return str_data

    # 写入设置
    def sin_lineEdit(self, msg):

        self.ui.lineEdit.setText(msg)

    # 信息框
    def my_slot(self, msg):

        self.ui.textBrowser.append(msg)

if __name__ == '__main__':
    app = QApplication(sys.argv)

    w = MyWindow()
    w.ui.show()

    app.exec()
