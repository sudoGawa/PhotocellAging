import serial
import time
import matplotlib.pyplot as plt


class IT8500:
    def __init__(self, port, baudrate=4800, address=0):
        self.ser = serial.Serial(
            port=port,
            baudrate=baudrate,
            bytesize=serial.EIGHTBITS,
            parity=serial.PARITY_NONE,
            stopbits=serial.STOPBITS_ONE,
            timeout=1
        )
        self.address = address
        self.frame_length = 26
        self.max_current = 0.0
        self.measurements = []

    def _calculate_checksum(self, frame):
        return sum(frame[:25]) & 0xFF

    def _send_frame(self, command, data=None):
        frame = bytearray(26)
        frame[0] = 0xAA
        frame[1] = self.address
        frame[2] = command

        if data:
            for i, byte in enumerate(data):
                if i < 22:
                    frame[3 + i] = byte

        frame[25] = self._calculate_checksum(frame)
        self.ser.write(frame)

    def _receive_frame(self):
        response = self.ser.read(self.frame_length)
        if len(response) != self.frame_length:
            raise ValueError(f"Invalid frame length: {len(response)} bytes")

        if sum(response[:25]) & 0xFF != response[25]:
            raise ValueError("Checksum error")

        return response

    def set_remote_mode(self, enable=True):
        """设置远程控制模式 (命令字 20H)"""
        mode = 0x01 if enable else 0x00
        self._send_frame(0x20, [mode])
        return self._receive_frame()

    def set_input_state(self, state):
        """控制负载输入状态 (命令字 21H)"""
        # state: 0=OFF, 1=ON
        self._send_frame(0x21, [state])
        return self._receive_frame()

    def set_operation_mode(self, mode):
        """设置工作模式 (命令字 5DH)"""
        """
        0: FIXED (固定模式)
        1: SHORT (短路模式)
        2: TRANSITION (动态模式)
        3: LIST (列表模式)
        4: BATTERY (电池测试模式)
        """
        self._send_frame(0x5D, [mode])
        return self._receive_frame()

    def set_current_range(self, max_current):
        """设置最大输入电流值 (命令字 24H)"""
        # 单位: 0.1mA, 例如 3A = 30000 * 0.1mA
        value = int(max_current * 10000)  # 转换为0.1mA单位
        data = list(value.to_bytes(4, 'little'))
        self._send_frame(0x24, data)
        return self._receive_frame()

    def read_measurements(self):
        """读取电压、电流和功率值 (命令字 5FH)"""
        self._send_frame(0x5F)
        response = self._receive_frame()

        # 解析测量值
        voltage = int.from_bytes(response[3:7], 'little') / 1000.0  # V
        current = int.from_bytes(response[7:11], 'little') / 10000.0  # A
        power = int.from_bytes(response[11:15], 'little') / 1000.0  # W

        # 解析状态寄存器
        status = {
            'remote': bool(response[16] & 0x04),  # 远程控制状态
            'output': bool(response[16] & 0x08),  # 输出状态
            'ov': bool(response[17] & 0x02),  # 过压
            'oc': bool(response[17] & 0x04),  # 过流
            'op': bool(response[17] & 0x08),  # 过功率
            'oh': bool(response[17] & 0x10),  # 过温
        }

        return voltage, current, power, status

    def measure_short_circuit_current(self, duration=1.0, sample_interval=0.05):
        """
        测量电池最大短路电流
        :param duration: 测试持续时间(秒)
        :param sample_interval: 采样间隔(秒)
        """
        print("开始短路电流测试...")

        try:
            # 1. 设置远程控制模式
            self.set_remote_mode(True)

            # 2. 设置最大电流保护值（略高于预期短路电流）
            # 注意：必须设置足够高的保护值，否则会触发过流保护
            self.set_current_range(10)  # 设置100A保护值

            # 3. 设置短路模式
            self.set_operation_mode(1)  # 1 = SHORT模式

            # 4. 开启负载输入
            self.set_input_state(1)

            # 5. 采样数据
            self.measurements = []
            self.max_current = 0.0
            start_time = time.time()

            while time.time() - start_time < duration:
                time.sleep(sample_interval)
                v, i, p, status = self.read_measurements()

                # 记录当前测量值
                timestamp = time.time() - start_time
                self.measurements.append((timestamp, v, i, p))

                # 更新最大电流值
                if i > self.max_current:
                    self.max_current = i

                # 检查保护状态
                if status['oc']:
                    print("警告：过流保护触发!")
                    break
                if status['oh']:
                    print("警告：过热保护触发!")
                    break

            # 6. 关闭负载输入
            self.set_input_state(0)

            print(f"测量完成! 最大短路电流: {self.max_current:.3f}A")
            return self.max_current

        except Exception as e:
            print(f"测试错误: {str(e)}")
            # 确保在异常情况下关闭负载
            self.set_input_state(0)
            return 0.0

    # def plot_results(self):
    #     """绘制测试结果图表"""
    #     if not self.measurements:
    #         print("没有可绘制的数据")
    #         return
    #
    #     timestamps = [m[0] for m in self.measurements]
    #     voltages = [m[1] for m in self.measurements]
    #     currents = [m[2] for m in self.measurements]
    #
    #     plt.figure(figsize=(12, 8))
    #
    #     # 电流曲线
    #     plt.subplot(2, 1, 1)
    #     plt.plot(timestamps, currents, 'r-', linewidth=2)
    #     plt.title(f'电池短路电流测试 (最大电流: {self.max_current:.3f}A)')
    #     plt.ylabel('电流 (A)')
    #     plt.grid(True)
    #
    #     # 电压曲线
    #     plt.subplot(2, 1, 2)
    #     plt.plot(timestamps, voltages, 'b-', linewidth=2)
    #     plt.title('电池电压变化')
    #     plt.xlabel('时间 (秒)')
    #     plt.ylabel('电压 (V)')
    #     plt.grid(True)
    #
    #     plt.tight_layout()
    #     plt.show()

    def close(self):
        """关闭连接并恢复安全状态"""
        try:
            self.set_input_state(0)  # 确保负载关闭
            self.set_remote_mode(False)  # 返回本地控制
        except:
            pass
        self.ser.close()


# 使用示例
if __name__ == "__main__":
    # 配置参数 - 根据实际设备调整
    PORT = 'COM5'  # Windows: 'COM3', Linux: '/dev/ttyUSB0'
    DURATION = 0.5  # 测试持续时间(秒) - 短路测试不宜过长
    SAMPLE_INTERVAL = 0.01  # 采样间隔(秒)

    # 安全警告
    print("=" * 60)
    print("电池短路电流测试警告：")
    print("1. 此测试会对电池造成极大应力，可能损坏电池")
    print("2. 确保电池能够承受短路电流")
    print("3. 测试时间应尽可能短(通常<1秒)")
    print("4. 使用适当的保护装置")
    print("=" * 60)

    # 创建电子负载对象
    load = IT8500(port=PORT)

    try:
        # 执行短路测试
        max_current = load.measure_short_circuit_current(
            duration=DURATION,
            sample_interval=SAMPLE_INTERVAL
        )

        # 显示结果
        print(f"\n测试结果:")
        print(f"最大短路电流: {max_current:.3f}A")

        # 绘制图表
        # load.plot_results()

    except Exception as e:
        print(f"测试失败: {str(e)}")
    finally:
        load.close()