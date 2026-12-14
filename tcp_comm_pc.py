import socket

ESP_IP = "10.92.252.244"  # ESP32에서 출력된 IP 주소로 변경
PORT = 8080

with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
    s.connect((ESP_IP, PORT))
    print(f"ESP32({ESP_IP}:{PORT})에 연결되었습니다.")
    
    while True:
        msg = input("보낼 메시지 (종료: q): ")
        if msg.lower() == 'q':
            break
            
        s.sendall(msg.encode('utf-8'))
        
        # ESP32 응답 수신
        reply = s.recv(1024).decode('utf-8')
        print("ESP32 응답:", reply.strip())
