import sys
import uselect
import time
from machine import Pin, Timer

# GPIO 4번 출력 설정 (초기 상태: OFF)
led = Pin(4, Pin.OUT)
led.value(0)

# 비동기 제어를 위한 타이머 객체 생성
led_timer = Timer(0)

# USB 시리얼 입력 감지 설정
spoll = uselect.poll()
spoll.register(sys.stdin, uselect.POLLIN)

def turn_off_led(timer):
    """3초 후 타이머에 의해 자동 호출되는 콜백 함수"""
    led.value(0)

def read_serial():
    if spoll.poll(0):
        line = sys.stdin.readline()
        if line:
            return line.strip()
    return None

while True:
    msg = read_serial()
    
    if msg:  # 빈 문자열이 아닌 유효한 메시지 수신 시
        # 1. 즉시 ACK 응답 전송
        print(f"ACK:{msg}")
        
        # 2. LED 켜기
        led.value(1)
        
        # 3. 3초(3000ms) 뒤 turn_off_led 함수를 한 번(ONE_SHOT) 실행하도록 타이머 시작
        # (3초 이내에 새 메시지가 또 오면 타이머가 자동 초기화되어 다시 3초간 유지됨)
        led_timer.init(period=3000, mode=Timer.ONE_SHOT, callback=turn_off_led)
        
    time.sleep_ms(10)

