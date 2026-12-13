"""
OpenCV에서 얼굴이 감지되었을 때 쿨다운(재전송 대기 시간)을 적용해 한 번만 신호를 보내고, 영상 프레임을 멈추지 않고 ESP32와 통신하는 비동기·별도 스레드 구조가 가장 안정적입니다.
PC와 ESP32의 연결 방식에 따라 아래 두 가지 코드 중 현재 환경에 맞는 쪽을 선택해 연결하면 됩니다.

방법 1. Wi-Fi (TCP/IP 소켓) 연동 코드

ESP32가 TCP 서버로 대기 중일 때, PC에서 얼굴이 감지되면 제어 메시지(OPEN\n 등)를 보내고 ACK 응답을 확인하는 구조입니다.
python

"""

import cv2
import socket
import time
import threading

ESP32_IP = "192.168.0.100"  # ESP32의 실제 IP 주소로 변경
ESP32_PORT = 8080

face_cascade = cv2.CascadeClassifier(cv2.data.haarcascades + 'haarcascade_frontalface_default.xml')
cap = cv2.VideoCapture(0)

last_sent = 0
cooldown = 5.0  # 5초 동안 중복 전송 방지

def send_tcp_command(msg="OPEN\n"):
    """카메라 화면이 멈추지 않도록 별도 스레드에서 소켓 전송"""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.settimeout(2.0)
            s.connect((ESP32_IP, ESP32_PORT))
            s.sendall(msg.encode('utf-8'))
            ack = s.recv(1024).decode('utf-8').strip()
            print(f"[TCP 전송 완료] 응답: {ack}")
    except Exception as e:
        print(f"[TCP 통신 오류] {e}")

while True:
    ret, frame = cap.read()
    if not ret:
        break

    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    faces = face_cascade.detectMultiScale(gray, scaleFactor=1.2, minNeighbors=5, minSize=(80, 80))

    # 얼굴이 1개 이상 감지되었고, 쿨다운 시간이 지났을 때만 전송
    if len(faces) > 0 and (time.time() - last_sent > cooldown):
        last_sent = time.time()
        threading.Thread(target=send_tcp_command, args=("OPEN\n",), daemon=True).start()

    for (x, y, w, h) in faces:
        cv2.rectangle(frame, (x, y), (x + w, y + h), (0, 255, 0), 2)

    cv2.imshow("Face Detection -> ESP32", frame)
    if cv2.waitKey(1) & 0xFF == ord('q'):
        break

cap.release()
cv2.destroyAllWindows()