'''
bash
pip install pyserial
(주의: 라이브러리 이름은 pyserial이지만, 코드에서 import 할 때는 serial을 사용합니다.)
아래는 메시지를 전송하고 ESP32의 응답을 즉시 받아 출력하는 파이썬 코드입니다.
'''

import serial
import time

PORT = 'COM3'      # 환경에 맞게 수정 (예: '/dev/ttyUSB0')
BAUDRATE = 115200

try:
    ser = serial.Serial(PORT, BAUDRATE, timeout=1)
    time.sleep(2)
    ser.reset_input_buffer()  # 부팅 시 잔여 데이터 비우기
    print(f"[{PORT}] 연결 완료. 메시지를 입력하면 즉시 ACK 수신 및 LED가 3초간 켜집니다. (종료: exit)")

    while True:
        msg = input("PC -> ESP32 전송: ")
        if msg.lower() == 'exit':
            break
        if not msg.strip():
            continue

        # 메시지 전송
        ser.write((msg + '\n').encode('utf-8'))

        # 즉시 날아오는 ACK 수신 (readline은 \n이 올 때까지 즉시 대기 후 반환)
        ack = ser.readline().decode('utf-8').strip()
        if ack:
            print(f"ESP32 -> PC 응답: {ack}\n")
        else:
            print("응답 시간 초과 (ACK 미수신)\n")

except serial.SerialException as e:
    print(f"시리얼 포트 오류: {e}")
except KeyboardInterrupt:
    print("\n프로그램을 종료합니다.")
finally:
    if 'ser' in locals() and ser.is_open:
        ser.close()

