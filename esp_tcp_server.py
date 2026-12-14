import uasyncio as asyncio
from machine import Pin
import network

SSID = "jangs"
PASSWORD = "aaaaaaaa"
PORT = 8080

# 제어할 GPIO 핀 정의 (예: 내장 LED 2번, 외부 제어 4번, 5번)
PINS = {
    "LED": Pin(2, Pin.OUT, value=0),
    "RELAY1": Pin(4, Pin.OUT, value=0),
    "RELAY2": Pin(5, Pin.OUT, value=0),
}

clients = set()


def connect_wifi():
    wlan = network.WLAN(network.STA_IF)
    wlan.active(True)
    if not wlan.isconnected():
        wlan.connect(SSID, PASSWORD)
        while not wlan.isconnected():
            pass
    print("ESP32 IP:", wlan.ifconfig()[0])


async def broadcast(message):
    """핀 상태 변경 시 접속한 모든 PC에 알림"""
    dead = set()
    for writer in clients:
        try:
            writer.write(message.encode("utf-8"))
            await writer.drain()
        except Exception:
            dead.add(writer)
    for writer in dead:
        clients.discard(writer)
        writer.close()


def process_command(cmd_text):
    """수신된 텍스트 파싱 및 GPIO 제어"""
    parts = cmd_text.strip().upper().split()
    if not parts:
        return None, False

    # 전체 핀 상태 조회 명령
    if parts[0] == "STATUS":
        status_list = [f"{name}:{pin.value()}" for name, pin in PINS.items()]
        return "STATUS " + ", ".join(status_list) + "\n", False

    # 핀 제어 명령 형식: <핀이름> <동작> (예: RELAY1 ON)
    if len(parts) != 2:
        return "ERR: Use '<PIN> <ON|OFF|TOGGLE>' or 'STATUS'\n", False

    pin_name, action = parts[0], parts[1]
    if pin_name not in PINS:
        return f"ERR: Unknown pin '{pin_name}'\n", False

    pin = PINS[pin_name]
    if action == "ON":
        pin.value(1)
    elif action == "OFF":
        pin.value(0)
    elif action == "TOGGLE":
        pin.value(1 - pin.value())
    else:
        return f"ERR: Invalid action '{action}'\n", False

    return f"OK: {pin_name} -> {pin.value()}\n", True


async def handle_client(reader, writer):
    addr = writer.get_extra_info("peername")
    print(f"[접속] {addr}")
    clients.add(writer)

    writer.write(b"ESP32 Pin Controller Ready. Commands: <PIN> <ON|OFF|TOGGLE>, STATUS\n")
    await writer.drain()

    try:
        while True:
            data = await reader.readline()
            if not data:
                break

            cmd = data.decode("utf-8").strip()
            print(f"[명령 {addr[0]}] {cmd}")

            response, state_changed = process_command(cmd)
            if response:
                if state_changed:
                    # 핀 상태가 바뀌었으면 모든 PC에 동기화 알림 전송
                    await broadcast(f"[{addr[0]}] {response}")
                else:
                    # 단순 조회나 에러는 요청한 PC에만 응답
                    writer.write(response.encode("utf-8"))
                    await writer.drain()

    except Exception as e:
        print(f"[오류 {addr}] {e}")
    finally:
        print(f"[해제] {addr}")
        clients.discard(writer)
        writer.close()
        await writer.wait_closed()


async def main():
    connect_wifi()
    server = await asyncio.start_server(handle_client, "0.0.0.0", PORT)
    print(f"핀 제어 TCP 서버 가동 중 (Port {PORT})")
    while True:
        await asyncio.sleep(3600)


try:
    asyncio.run(main())
except KeyboardInterrupt:
    print("서버 종료")

