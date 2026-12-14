'''
지정된 시간(예: 10초) 동안 Wi-Fi 연결이 되지 않으면 machine.reset()을 호출해 ESP32를 자동으로 재부팅하고 다시 연결을 시도하도록 수정한 MicroPython 코드입니다.

ESP32 MicroPython 코드 (연결 실패 시 자동 리셋)

이 코드를 보드에 main.py로 저장해야 리셋 후에도 자동으로 다시 실행됩니다.

통신 중 Wi-Fi 끊김 감지를 위한 소켓 타임아웃(Timeout) 처리와 메시지 수신 시 GPIO 4번 핀 LED를 3초간 켜는 제어 로직을 결합한 최종 MicroPython 코드입니다.
소켓에 타임아웃을 설정하면 PC의 연결을 기다리는 도중에도 주기적으로 wlan.isconnected()를 검사하여, 공유기 재부팅 등으로 Wi-Fi가 끊어졌을 때 즉시 감지하고 보드를 리셋할 수 있습니다.'

비동기 변경의 핵심 이점

• 완전 논블로킹 수신: await asyncio.sleep(3)을 사용하므로 LED가 켜져 있는 3초 동안 CPU가 멈추지 않고 다음 메시지를 곧바로 처리합니다.
• 타이머 갱신(Retrigger) 처리: LED가 켜진 지 1초 만에 다음 메시지가 또 들어오면, 기존에 돌던 3초 타이머를 취소(led_task.cancel())하고 그 시점부터 다시 3초간 켜짐을 유지합니다.
• 다중 클라이언트 동시 접속 지원: asyncio.start_server 구조 덕분에 여러 PC나 프로그램에서 동시에 접속해 명령을 내려도 충돌 없이 처리됩니다.
• 백그라운드 Wi-Fi 감시: 소켓 타임아웃을 수동으로 잡을 필요 없이 monitor_wifi() 태스크가 2초마다 독립적으로 네트워크 상태를 감시해 끊김 시 즉시 리셋합니다.
필요에 따라 아래 기능을 추가로 맞춤 수정해 드릴 수 있습니다.
• 리셋 후 IP 주소 고정을 위한 Static IP 설정 추가
• 특정 메시지(ON, OFF, BLINK 등)에 따른 다중 GPIO 핀 제어 분기 추가
• 연속 메시지 수신 시 타이머 무시 vs 시간 연장 동작 방식 변경
'''



import network
import time
import machine
import uasyncio as asyncio  

# 1. 설정값
SSID = "jangs"
PASSWORD = "aaaaaaaa"
WIFI_TIMEOUT = 10  # 초기 Wi-Fi 연결 대기 시간(초)
PORT = 8080

# GPIO 4번 핀 출력 설정
led = machine.Pin(4, machine.Pin.OUT)
led.value(0)
led_task = None  # 실행 중인 LED 타이머 태스크 추적용

# 2. 초기 Wi-Fi 연결 및 실패 시 리셋
wlan = network.WLAN(network.STA_IF)
wlan.active(True)

if not wlan.isconnected():
    print(f"Wi-Fi({SSID}) 연결 시도 중...")
    wlan.connect(SSID, PASSWORD)
    
    start_time = time.time()
    while not wlan.isconnected():
        if time.time() - start_time > WIFI_TIMEOUT:
            print("Wi-Fi 연결 실패(시간 초과). 2초 후 리셋합니다...")
            time.sleep(2)
            machine.reset()
        time.sleep(0.5)

print("Wi-Fi 연결 성공! ESP32 IP:", wlan.ifconfig()[0])

# 3. 비동기 LED 제어 코루틴 (3초 후 자동 소등)
async def pulse_led(duration=3):
    try:
        led.value(1)
        print("GPIO 4 ON (비동기 3초 타이머 시작)")
        await asyncio.sleep(duration)
        led.value(0)
        print("GPIO 4 OFF")
    except asyncio.CancelledError:
        # 3초가 지나기 전에 새 메시지가 오면 기존 타이머 취소 후 재시작됨
        pass

# 4. 비동기 Wi-Fi 상태 감시 코루틴
async def monitor_wifi():
    while True:
        if not wlan.isconnected():
            print("통신 중 Wi-Fi 끊김 감지! 2초 후 리셋합니다...")
            await asyncio.sleep(2)
            machine.reset()
        await asyncio.sleep(2)  # 2초마다 백그라운드에서 연결 상태 확인

# 5. 비동기 TCP 클라이언트 처리 핸들러
async def handle_client(reader, writer):
    global led_task
    addr = writer.get_extra_info('peername')
    print("PC 연결됨:", addr)
    
    try:
        while True:
            data = await reader.read(1024)
            if not data:
                break
                
            msg = data.decode('utf-8').strip()
            print("수신 메시지:", msg)
            
            # 1) 즉시 ACK 응답 전송
            writer.write(f"ACK: {msg}\n".encode('utf-8'))
            await writer.drain()
            
            # 2) 기존에 켜진 LED 타이머가 있다면 취소 후 3초 타이머 새로 시작
            if led_task is not None:
                led_task.cancel()
            led_task = asyncio.create_task(pulse_led(3))
            
    except Exception as e:
        print("통신 예외 발생:", e)
    finally:
        writer.close()
        await writer.wait_closed()
        print("PC 연결 종료:", addr)

# 6. 메인 비동기 이벤트 루프 실행
async def main():
    # Wi-Fi 감시 백그라운드 태스크 시작
    asyncio.create_task(monitor_wifi())
    
    # 비동기 TCP 서버 시작
    server = await asyncio.start_server(handle_client, '0.0.0.0', PORT)
    print(f"비동기 TCP 서버 대기 중 (포트: {PORT})...")
    
    while True:
        await asyncio.sleep(3600)

# 이벤트 루프 시작
try:
    asyncio.run(main())
except KeyboardInterrupt:
    print("프로그램 종료")
    led.value(0)
