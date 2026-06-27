import datetime
import os
import shutil
import sys
import time
import openpyxl
import pandas as pd
from PyQt5.QtCore import QTimer, QThread, pyqtSignal, QBuffer, QByteArray, Qt
from PyQt5.QtGui import QPixmap, QImage, QStandardItemModel, QStandardItem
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
    QTableWidgetItem, QLabel, QTabWidget
from PyQt5.QtGui import QFont
from matplotlib.backends.backend_agg import FigureCanvasAgg as FigureCanvas

global valid_ports


class MyThread(QThread):
    # 定义主线程与子线程通信的信号
    sin_Out = pyqtSignal(str)
    sin_lineEdit = pyqtSignal(str)
    number_define = pyqtSignal(str)
    trigger_PDtest = pyqtSignal()  # 执行信号
    MK_rebuild = pyqtSignal(str)  # 传递给子线程手动录入的编码值信号
    parameter_list = pyqtSignal(list)  # 传到主线程的参数(列表)信号
    MK_show = pyqtSignal(list)  # 传到主线程的编码值(列表)信号

    def __init__(self):
        super().__init__()

        self.sweep_command = False
        self.read_command = False
        self.run_command = False
        self.stop_command = False

        self.ser = serial.Serial()  # 扫码枪串口
        self.ser_PDtest = serial.Serial()
        self.wb = openpyxl.Workbook()  # 初始化新的Workbook对象
        self.rm = visa.ResourceManager()
        print(self.rm.list_resources())

        try:
            # self.B2450 = self.rm.open_resource("GPIB1::18::INSTR")
            self.B2450 = self.rm.open_resource("GPIB0::15::INSTR")  # 光电池专用内部参数改
        except:
            mbox = QMessageBox.about(self, u'警告', u"\nB2450连接错误")
            # self.sin_Out.emit(u'警告', "\nB2450连接错误")

        # try:
        #     self.A2651 = self.rm.open_resource("GPIB3::26::INSTR")
        # except:
        #     mbox = QMessageBox.about(self, u'警告', u"\nA2651连接错误")
        #     self.sin_Out.emit(u'警告', u"\nA2651连接错误")

        self.data_txt = 'D:/PhotocellAging_Data/data.txt'  # 存入数据的txt

        self.Voc = None
        self.Isc = None
        self.Pmax = None
        self.b = None
        self.Ipmax = None
        self.Vpmax = None
        self.FF = None
        self.C_v = None
        self.local_time = None
        self.data_all_txt = []
        self.MK_code_list = []
        self.excel_path_list = []
        self.ye = 1  # 循环测试的次数
        self.codetin = ''

    # 子线程中传递主线程赋予光电池数目的槽函数
    def number_battery(self,u):

        self.number_define_true = u
        print(f'光电池的数目为：{u}')

    # 子线程中传递主线程手动写入编码值的槽函数
    def MK_codetin(self, MK):

        self.codetin = MK

    # 恭喜你！找到了子线程的运行逻辑！
    def run(self):

        while True:
            if self.sweep_command:
                self.MK_receive()
            if self.read_command:
                self.connect_PDtest()
                self.initialize_PDtest()
            if self.run_command:
                self.send_PDtest()
            if self.stop_command:
                # self.A2651.write("smua.source.output = smua.OUTPUT_OFF")
                self.sin_Out.emit("正在生成Excel文件...")
                self.preprocess_data()
                self.txt_to_sheets()
                self.generate_plots()
                self.sheets_to_files()
                self.sin_Out.emit("Excel文件生成完毕")
                self.stop_command = False
            time.sleep(0.001)

    # 扫码生成excel前的判断工作：扫码录入还是手动录入编码
    def MK_receive(self):

        try:
            num = self.ser.inWaiting()
        except Exception as e:
            print(f"Error reading from serial port: {e}")
            self.ser.close()
            return None

        if num > 0:
            data = self.ser.read(num).decode('utf-8').replace(" ", "").replace("\r", "")
            self.make_excels(data)

        elif not self.codetin == '':
            self.sin_Out.emit("正在重新录入编码...")
            data = self.codetin
            self.sin_Out.emit(f'修改后的编码为：{data}')
            self.make_excels(data)
            self.codetin = ''  # 重置修改后的编码，避免进入死循环

    # 生成包含光电池编码(sheet)的Excel
    def make_excels(self, data):

        self.MK_code_list.append(data)
        # 将编码列表发给子线程显示
        self.sin_Out.emit(str(data))
        self.sin_lineEdit.emit(str(data))  # 写入设置
        base_path = 'D:/PhotocellAging_Data/模版表单'
        folder_path = os.path.join(base_path, data[:12])
        self.sheet_name = data  # sheet名为扫到的编号
        if not os.path.exists(folder_path):
            os.makedirs(folder_path)
            self.sin_Out.emit("文件夹已创建")
        # Excel文件路径
        self.excel_path = os.path.join(folder_path, f"{self.sheet_name}.xlsx")  # 每个光电池对应一个数据表
        modelexcel = 'D:/PhotocellAging_Data/Agingmodel.xlsx'
        if not os.path.exists(self.excel_path):
            shutil.copy(modelexcel, self.excel_path)
            self.sin_Out.emit("Excel模板文件已复制")
        self.excel_path_list.append(self.excel_path)

    # 创建一个串口连接对象，用于PD老化测试模块通信
    def connect_PDtest(self):

        self.ser_PDtest.port = str(valid_ports)
        # self.ser_PDtest.port = 'COM17'
        self.ser_PDtest.baudrate = 115200
        self.ser_PDtest.bytesize = 8
        self.ser_PDtest.stopbits = 1
        self.ser_PDtest.parity = "N"  # 奇偶校验位
        self.ser_PDtest.timeout = 0.1

        try:
            self.ser_PDtest.open()
        except Exception as e:  # 捕获所有继承自 Exception 的异常（不包括 SystemExit, KeyboardInterrupt 等）
            print(f'An unexpected error occurred: {e}')
            return None

    # 打开串口以及设定待发送的数据
    def initialize_PDtest(self):
        #  梦想开始的地方
        if self.ser_PDtest.is_open:
            print(f"串口 {self.ser_PDtest.port} 已成功打开")
        else:
            print(f"无法打开串口 {self.ser_PDtest.port}")
            exit()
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

    # 触发！狠狠触发！
    def flag_Turn(self):

        self.run_command = True
        self.ye += 1
        self.sin_Out.emit(f'正在执行第{self.ye}轮扫描！')

    # 发送数据到串口，并将测得的数据实时记录在Txt文本中
    def send_PDtest(self):

    # while True:
        for byte in self.values_define:
            self.ser_PDtest.write(byte)  # 将字符串编码为字节并发送 PD测试平台必须接收字节！
            print(f"已发送数据: {byte}")
            self.make_excel_control_A_BIG_loop()
            self.txt_generator() # 测一个记录一个
            time.sleep(1)
        self.txt_write()
        self.sin_Out.emit("已写入txt文件")
        self.run_command = False
        # self.stop_command = True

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

        path_jb = 'D:/PhotocellAging_Data/脚本.txt'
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

    # 将老化测试数据迭代在一个列表中
    def txt_generator(self):

        self.local_time = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime())
        self.data_all = [self.local_time, self.Voc, self.Isc, self.Pmax, self.Ipmax, self.Vpmax, self.FF, self.C_v]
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

        self.structured_data = []
        with open(self.data_txt, 'r') as file:
            raw_data = file.read().strip()
        # 修复数据格式：将数据按行分组
        groups = raw_data.split('\n')
        for group in groups:
            group = group.strip().replace('],[', ']~[').replace('[', '').replace(']', '')
            rows = group.split('~')  # 分隔每行数据
            for row in rows:
                elements = row.split(',')
                timestamp = elements[0].strip().strip("'")  # Extract timestamp
                data = [
                    float(el) if el.replace('.', '', 1).isdigit() else el.strip().strip("'")
                    for el in elements[1:]
                ]
                data_list = [timestamp] + data
                # self.structured_data是一个包含txt文件所有数据的列表
                self.structured_data.append(data_list)
        return self.structured_data  # 返回所有组的数据

    # 将处理好的数据输出到指定数量(光电池数量)的sheet中
    def txt_to_sheets(self):

        self.worksheets = []
        headers = ['Time','Voc', 'Isc', 'Pmax', 'Ipmax', 'Vpmax', 'FF', 'C_V']  # 设置表头
        for i in range(len(self.MK_code_list)):
            self.ws = self.wb.create_sheet(title = self.MK_code_list[i])
            for col_num, header in enumerate(headers, 1):  # 将表头写入第一行
                self.ws.cell(row=1, column=col_num, value=header)
        self.worksheets.append(self.ws)

        # 将数据间隔存储到不同的工作表
        for idx, row_data in enumerate(self.structured_data):

            self.target_sheet = self.wb.worksheets[(idx % int(self.number_define_true)) + 1]  # 根据索引取模决定存入哪个工作表
            self.target_sheet.append(row_data)

        # 删除默认生成的第一个空工作表（"Sheet"）
        if 'Sheet' in self.wb.sheetnames:
            del self.wb['Sheet']

        # 保存 Excel 文件
        self.wb.save(r"D:/PhotocellAging_Data/testdata/photocell_data.xlsx")
        print("数据已成功写入 Excel 文件！")

    # 将sheet分解成多个光电池性能指标的excel
    def sheets_to_files(self):

        # wb = load_workbook('W:/15 光电池老化测试数据/testdata/photocell_data.xlsx')
        # sheet_names = wb.sheetnames

        output_dir = 'D:/PhotocellAging_Data/battery_excel'  # 输出目录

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
        self.wb.save(r"D:/PhotocellAging_Data/testdata/photocell_data_with_plots.xlsx")
        print("图表已成功插入并保存到 Excel 文件！")

class MyWindow(QMainWindow):

    def __init__(self):
        super().__init__()
        self.time_seconds = 0
        self.time_minutes = 0
        self.time_hours = 0
        self.time_days = 0
        self.time_counter = 0
        self.ui = uic.loadUi("./循环扫描电流_光电池.ui")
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
        self.ui.openfolder.clicked.connect(self.open_Folder)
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
        self.font.setFamily("Arial")  # 设置字体族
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

    # 打开配置文件
    def openConfigFile(self):

        os.startfile('D:/PhotocellAging_Data/脚本.txt')

    # 打开测试文件夹
    def open_Folder(self):

        os.startfile('D:/File/Photocell_Program')

    # 开启定时器
    def open(self):

        # 光电池的数量确定！
        self.myThread.number_define.emit(self.ui.battery_num.text())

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