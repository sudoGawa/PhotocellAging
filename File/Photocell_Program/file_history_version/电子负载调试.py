import serial
import time
import numpy as np
from scipy.interpolate import CubicSpline

class IT8500():

    def __init__(self, port, elecload_baudrate=38400, address=0):

        self.local_time = None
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
        self.max_current = 0.0
        # PDtest初始化
        self.ser_PDtest = serial.Serial(
            port='COM4',
            baudrate=115200,
            bytesize=8,
            stopbits=1,
            parity="N",  # 奇偶校验位
            timeout=0.1
        )

    def connect_PDtest(self):
        # 创建一个串口连接对象，用于PD老化测试模块通信
        try:
            self.ser_PDtest.open()
        except Exception as e:  # 捕获所有继承自 Exception 的异常（不包括 SystemExit, KeyboardInterrupt 等）
            print(f'An unexpected error occurred: {e}')
            return None

    def initialize_PDtest(self):
        #  梦想开始的地方
        if self.ser_PDtest.is_open:
            print(f"串口 {self.ser_PDtest.port} 已成功打开")
        else:
            print(f"无法打开串口 {self.ser_PDtest.port}")
            exit()

        self.data_init = "00 01 02 03 04 05 06 07 08 09 0A 0B " \
                         "0C 0D 0E 0F 10 11 12 13 14 15 16 17 " \
                         "18 19 1A 1B 1C 1D 1E 1F 20 21 22 23 " \
                         "24 25 26 27 28 29 2A 2B 2C 2D 2E 2F " \
                         "30 31 32 33 34 35 36 37 38 39 3A 3B " \
                         "3C 3D 3E 3F 40 41 42 43 44 45 46 47"
        self.values_init = self.data_init.split()
        self.values = [[int(value, 16)] for value in self.values_init]
        # self.number_define = int(input('请输入接入光电池的个数'))
        # self.values_define = self.values[0:int(self.number_define_true)]
        self.values_define = self.values[0:12]
        print(self.values_define)
        self.read_command = False
        # self.MK_show.emit(list(self.MK_code_list))  # 在ui界面展示编码值
        self.run_command = True

    # 发送数据到串口，并将测得的数据实时记录在Txt文本中

    def send_PDtest(self):

    # while True:
        for byte in self.values_define:
            self.ser_PDtest.write(bytes(byte))  # 将字符串编码为字节并发送 PD测试平台必须接收字节！
            print(f"已发送数据: {byte}")
            # self.measure_short_circuit_current(duration=0.5,
            # sample_interval=0.01)
            # we = self.measure_iv_curve(points=80, settle=1)
            we = self.measure_iv_curve_sense()
            print(we)
            time.sleep(3)

    def send_Frame(self, command, data=None, read_reply=True):
        # 构建帧（26字节）
        frame = bytearray(26)
        frame[0] = 0xAA  # 同步头
        frame[1] = self.address  # 设备地址
        frame[2] = command  # 命令字
        if data:
            frame[3:3+len(data)] = bytes(data)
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
            return self.receive_Frame()


    def calculate_Checksum(self, frame):

        return sum(frame[:25]) & 0xFF

    def receive_Frame(self):
        # 读取响应帧
        self.response = self.ser.read(self.frame_length)
        if len(self.response) != self.frame_length:
            raise ValueError("Invalid frame length received")

        # 验证校验和
        if sum(self.response[:25]) & 0xFF != self.response[25]:
            raise ValueError("Checksum error in received frame")

        return self.response

    def set_remote_mode(self, enable=True):
        """设置设备为远程控制模式 (命令字 20H)"""
        mode = 0x01 if enable else 0x00
        self.send_Frame(0x20, [mode])
        # return self.receive_Frame()

    def set_current_range(self, max_current):
        """设置最大输入电流值 (命令字 24H)"""
        # 单位: 0.1mA, 例如 3A = 30000 * 0.1mA
        value = int(max_current * 10000)  # 转换为0.1mA单位
        #  也可以直接data_bytes = list（value.to_bytes(4, 'little')） 注意发送给仪器的应该是字节或list
        data_bytes = value.to_bytes(4, 'little')
        data = [int(x) for x in data_bytes]
        self.send_Frame(0x24, data)
        return self.receive_Frame()

    def set_operation_mode(self, mode):
        """设置工作模式 (命令字 5DH)"""
        """
        0: FIXED (固定模式)
        1: SHORT (短路模式)
        2: TRANSITION (动态模式)
        3: LIST (列表模式)
        4: BATTERY (电池测试模式)
        """
        self.send_Frame(0x5D, [mode])
        # return self.receive_Frame()

    def set_input_state(self, state):
        """控制负载输入状态 (命令字 21H)"""
        # state: 0=OFF, 1=ON
        self.send_Frame(0x21, [state])
        # return self.receive_Frame()

    def read_Measurements(self):
        """读取电压、电流和功率值 (命令字 5FH)"""
        self.send_Frame(0x5F, read_reply=False)
        response = self.receive_Frame()

        # 解析测量值（小端格式）
        voltage = self.parse_Value(response[3:7]) / 1000.0  # 单位: V (1mV/LSB)
        current = self.parse_Value(response[7:11]) / 10000.0  # 单位: A (0.1mA/LSB)
        power = self.parse_Value(response[11:15]) / 1000.0  # 单位: W (1mW/LSB)
        return voltage, current, power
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

    def measure_iv_curve_sense(
            self, coarse_pts=25, fine_pts=60,
            settle_small=0.5, settle_big=2, avg_cnt=3):
        """
        I-V 扫描（Kelvin Sense）最终版
        • 仅需远端 Sense 测电压；电流仍由 IT8500 内部测量
        • 自动识别电流方向，所有结果皆为“正向电流”幅值
        • 低照/暗态 (<1 mA) 自动安全退出
        """
        # ---------- 0. Voc ----------
        self.set_input_state(0)
        voc_arr = [self.read_Measurements()[0] for _ in range(avg_cnt)]
        Voc = float(np.mean(voc_arr))

        # ---------- 1. Isc ----------
        self.set_operation_mode(0)  # FIXED
        self.send_Frame(0x28, [0])  # CC

        Max_CURRENT = 0x00
        self.send_Frame(0x2B, [Max_CURRENT])
        self.set_operation_mode(1)  # SHORT
        self.set_input_state(1)
        time.sleep(settle_big)
        isc_arr = [self.read_Measurements()[1] for _ in range(avg_cnt)]
        # Isc_raw = float(np.mean(isc_arr))
        Isc_raw = float(max(isc_arr))
        self.set_input_state(0)

        # 若几乎无光 / 无电流，则直接返回
        if abs(Isc_raw) < 1e-3:  # <1 mA 视作“暗态”
            return {"Voc": round(Voc, 4), "Isc": 0.0,
                    "Vpmax": 0.0, "Ipmax": 0.0,
                    "Pmax": 0.0, "FF(%)": 0.0, "points": 0}

        # ---------- 2. 电流方向 & 幅值 ----------
        sign_dir = -1 if Isc_raw < 0 else 1  # 电子负载取负值？→ 反向
        Isc = abs(Isc_raw)

        # ---------- 3. 切 CC 模式 ----------
        self.set_operation_mode(0)  # FIXED
        self.send_Frame(0x28, [0])
        # self.receive_Frame()  # CC
        self.set_input_state(1)

        # ---------- 4. 粗扫 ----------
        i_vec1 = np.linspace(0, 0.8 * Isc, coarse_pts)
        v1, i1 = [], []
        for mag in i_vec1:
            code = int(mag / 1e-4)  # 0.1 mA/LSB
            self.send_Frame(0x2A, list(code.to_bytes(4, 'little')))
            # self.receive_Frame()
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
            # self.receive_Frame()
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
        Voc_lin = float(np.polyval(np.polyfit(currents[:5], voltages[:5], 1), 0))
        Isc_lin = float(np.polyval(np.polyfit(voltages[-5:], currents[-5:], 1), 0))

        FF = Pmax / (Voc_lin * Isc_lin) * 100.0

        return {
            "Voc": round(Voc_lin, 4),
            "Isc": round(Isc_lin, 4),
            "Vpmax": round(Vpmax, 4),
            "Ipmax": round(Ipmax, 4),
            "Pmax": round(Pmax, 4),
            "FF(%)": round(FF, 2),
            "points": len(currents)
        }

    def parse_Value(self, bytes_data):
        """将4字节小端数据转换为整数"""
        return int.from_bytes(bytes_data, byteorder='little', signed=False)

    def close(self):
        try:
            self.set_input_state(0)  # 确保负载关闭
            self.set_remote_mode(False)  # 返回本地控制
        except:
            pass
        self.ser.close()


# 使用示例

if __name__ == "__main__":

    load = IT8500(port='COM5', elecload_baudrate=38400)
    # DURATION = 0.5  # 测试持续时间(秒) - 短路测试不宜过长
    # SAMPLE_INTERVAL = 0.01  # 采样间隔(秒)
    load.connect_PDtest()
    load.initialize_PDtest()
    if load.run_command:
        try:
            # 设置远程模式
            load.set_remote_mode()
            # 读取测量值
            load.send_PDtest()
        except Exception as e:
            print(f"通信错误: {str(e)}")
        finally:
            load.close()