import serial
import pyvisa as visa
from PyQt5.QtWidgets import QApplication, QWidget, QMessageBox


class MyThread(object):
    def __init__(self):
        super().__init__()

        self.rm = visa.ResourceManager()
        print(self.rm.list_resources())

    def make_excel_control_A_BIG(self):
        try:
            self.B2450 = self.rm.open_resource("GPIB1::18::INSTR")
            # self.B2450 = self.rm.open_resource("GPIB0::18::INSTR")
        except:
            mbox = QMessageBox.about(self, u'警告', u"\nB2450连接错误")
        self.B2450.write("reset()")
        # self.B2450.write(
        #     "smu.measure.configlist.set('active', 1, smu.FUNC_DC_CURRENT, smu.ATTR_MEAS_RANGE, 1.000000e-06)")
        # self.B2450.write("smu.measure.func = smu.FUNC_DC_VOLTAGE")
        # self.B2450.write("smu.source.func = smu.FUNC_DC_CURRENT")
        #
        # self.B2450.write("smu.source.range = 1.000000e+00")
        # self.B2450.write("smu.source.autorange = smu.OFF")
        #
        # self.B2450.write("smu.measure.range = 2.000000e+01")
        # self.B2450.write("smu.measure.autorange = smu.OFF")
        # self.B2450.write("smu.source.level = 1.00000e-01")
        # self.B2450.write("smu.measure.autozero.enable = smu.OFF")
        # self.B2450.write("smu.source.readback = smu.ON")
        # self.B2450.write("smu.measure.displaydigits = smu.DIGITS_6_5")
        # self.B2450.write("smu.measure.nplc = 1.000000e-02")
        # self.B2450.write("smu.source.autodelay = smu.OFF")
        # self.B2450.write("smu.source.delay = 1.000000e-02")
        # self.B2450.write("smu.source.sweeplinear('LinearSweep', -0.000000, " + str(cur_end) + "," + str(
        #     point_1) + ", smu.DELAY_AUTO , 1, smu.RANGE_FIXED, smu.ON, smu.OFF, defbuffer1)")
        # 50微秒至1000s
        self.B2450.write("trigger.model.load('Empty')")

        # self.B2450.write("trigger.model.setblock(1, trigger.BLOCK_BUFFER_CLEAR)")
        #
        # self.B2450.write("trigger.model.setblock(2, trigger.BLOCK_CONFIG_RECALL, 'LinearSweep', 1)")
        # self.B2450.write("trigger.model.setblock(3, trigger.BLOCK_SOURCE_OUTPUT, smu.ON)")
        # self.B2450.write("trigger.model.setblock(4, trigger.BLOCK_BRANCH_ALWAYS, 6)")
        # self.B2450.write("trigger.model.setblock(5, trigger.BLOCK_CONFIG_NEXT, 'LinearSweep')")
        self.B2450.write("trigger.model.setblock(6, trigger.BLOCK_BRANCH_ON_EVENT, trigger.EVENT_SOURCE_LIMIT, 13)")
        # self.B2450.write("trigger.model.setblock(7, trigger.BLOCK_DELAY_CONSTANT," + str(mea_delay) + ")")
        self.B2450.write("trigger.model.setblock(8, trigger.BLOCK_MEASURE, defbuffer1, 1)")
        # self.B2450.write(
        #     "trigger.model.setblock(9, trigger.BLOCK_BRANCH_LIMIT_CONSTANT, trigger.LIMIT_BELOW, 0, 15, 11, 0)")
        # self.B2450.write("trigger.model.setblock(10, trigger.BLOCK_BRANCH_COUNTER," + str(point_1) + ", 5)")
        # self.B2450.write("trigger.model.setblock(11, trigger.BLOCK_SOURCE_OUTPUT, smu.OFF)")
        # self.B2450.write("trigger.model.setblock(12, trigger.BLOCK_BRANCH_ALWAYS, 0)")
        self.B2450.write("trigger.model.setblock(13, trigger.BLOCK_SOURCE_OUTPUT, smu.OFF)")
        # self.B2450.write("trigger.model.setblock(14, trigger.BLOCK_LOG_EVENT, 2733, 'source limit exceeded')")
        # self.B2450.write("trigger.model.initiate()")
        # self.B2450.write("waitcomplete()")


if __name__ == '__main__':
    my_thread_instance = MyThread()

    # 通过实例调用方法
    my_thread_instance.make_excel_control_A_BIG()

