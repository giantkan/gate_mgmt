from datetime import datetime
import os
import platform
import sqlite3
import time
import cv2
from deepface import DeepFace
import numpy as np
import serial

# --- 설정 영역 ---
DB_PATH = "known_faces"
LOG_DB_FILE = "access_logs.db"
LOG_IMG_DIR = "logs_images"

MODEL_NAME = "ArcFace"
DETECTOR = "opencv"

SERIAL_PORT = "COM3"
BAUD_RATE = 9600
UNLOCK_COMMAND = b"OPEN\n"
# ----------------

os.makedirs(LOG_IMG_DIR, exist_ok=True)


def init_db():
  conn = sqlite3.connect(LOG_DB_FILE)
  cursor = conn.cursor()
  cursor.execute("""
        CREATE TABLE IF NOT EXISTS access_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp TEXT NOT NULL,
            name TEXT NOT NULL,
            status TEXT NOT NULL,
            image_path TEXT
        )
    """)
  # 웹 관리자 원격 제어 명령 큐 테이블
  cursor.execute("""
        CREATE TABLE IF NOT EXISTS remote_commands (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            command TEXT NOT NULL,
            processed INTEGER DEFAULT 0
        )
    """)
  conn.commit()
  conn.close()


def save_access_log(name, status, frame=None):
  now = datetime.now()
  timestamp_str = now.strftime("%Y-%m-%d %H:%M:%S")
  file_timestamp = now.strftime("%Y%m%d_%H%M%S")

  img_path = ""
  if frame is not None:
    img_filename = f"{file_timestamp}{name}{status}.jpg"
    img_path = os.path.join(LOG_IMG_DIR, img_filename)
    cv2.imwrite(img_path, frame)

  conn = sqlite3.connect(LOG_DB_FILE)
  cursor = conn.cursor()
  cursor.execute(
      "INSERT INTO access_logs (timestamp, name, status, image_path) VALUES (?,"
      " ?, ?, ?)",
      (timestamp_str, name, status, img_path),
  )
  conn.commit()
  conn.close()
  print(f"[DB 기록] {timestamp_str} | {name} | {status}")


def check_remote_unlock():
  """웹 대시보드에서 요청한 원격 문 열림 명령 확인"""
  conn = sqlite3.connect(LOG_DB_FILE)
  cursor = conn.cursor()
  cursor.execute(
      "SELECT id FROM remote_commands WHERE command = 'OPEN' AND processed = 0"
      " LIMIT 1"
  )
  row = cursor.fetchone()
  if row:
    cursor.execute("UPDATE remote_commands SET processed = 1 WHERE id = ?", (row[0],))
    conn.commit()
    conn.close()
    return True
  conn.close()
  return False


ser = None
try:
  ser = serial.Serial(SERIAL_PORT, BAUD_RATE, timeout=1)
  time.sleep(2)
  print(f"[시스템] 시리얼 포트 연결 성공 ({SERIAL_PORT})")
except Exception as e:
  print(f"[경고] 시리얼 장치 미연결 (시뮬레이션 모드): {e}")


def play_access_sound(granted=True):
  if platform.system() == "Windows":
    import winsound

    if granted:
      winsound.Beep(1000, 150)
      winsound.Beep(1500, 200)
    else:
      winsound.Beep(400, 400)
  else:
    print("\a", end="", flush=True)


def send_door_unlock_signal(user_name):
  print(f"[출입 승인] {user_name} -> 문 열림 신호 전송")
  if ser and ser.is_open:
    ser.write(UNLOCK_COMMAND)


init_db()

face_cascade = cv2.CascadeClassifier(
    cv2.data.haarcascades + "haarcascade_frontalface_default.xml"
)
cap = cv2.VideoCapture(0)

state = "WAITING"
matched_img = None
matched_name = ""
no_face_start_time = None

while True:
  ret, frame = cap.read()
  if not ret:
    break

  # [신규] 웹 관리자 원격 문 열림 요청 처리
  if check_remote_unlock():
    play_access_sound(granted=True)
    send_door_unlock_signal("ADMIN (원격 개방)")
    save_access_log("ADMIN", "REMOTE_OPEN", frame)

  display_frame = frame.copy()
  gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
  faces = face_cascade.detectMultiScale(
      gray, scaleFactor=1.2, minNeighbors=5, minSize=(80, 80)
  )

  # 1. 대기모드
  if state == "WAITING":
    cv2.putText(
        display_frame,
        "WAITING FOR FACE...",
        (20, 40),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.8,
        (200, 200, 200),
        2,
    )

    if len(faces) > 0:
      cv2.putText(
          display_frame,
          "CHECKING...",
          (20, 80),
          cv2.FONT_HERSHEY_SIMPLEX,
          0.8,
          (0, 255, 255),
          2,
      )
      cv2.imshow("Face Access System", display_frame)
      cv2.waitKey(1)

      try:
        dfs = DeepFace.find(
            img_path=frame,
            db_path=DB_PATH,
            model_name=MODEL_NAME,
            detector_backend=DETECTOR,
            enforce_detection=False,
            silent=True,
        )

        found = False
        for df in dfs:
          if len(df) > 0:
            top_match = df.iloc[0]
            identity_path = top_match["identity"]
            matched_name = os.path.splitext(os.path.basename(identity_path))[0]
            matched_img = cv2.imread(identity_path)
            found = True
            break

        if found and matched_img is not None:
          play_access_sound(granted=True)
          send_door_unlock_signal(matched_name)
          save_access_log(matched_name, "GRANTED", frame)

          state = "RESULT"
          no_face_start_time = None
        else:
          play_access_sound(granted=False)
          save_access_log("Unknown", "DENIED", frame)

          cv2.putText(
              display_frame,
              "ACCESS DENIED (UNKNOWN)",
              (20, 120),
              cv2.FONT_HERSHEY_SIMPLEX,
              0.8,
              (0, 0, 255),
              2,
          )
          cv2.imshow("Face Access System", display_frame)
          cv2.waitKey(1200)

      except Exception as e:
        print(f"판별 오류: {e}")

  # 2. 결과 확인 모드
  elif state == "RESULT":
    h, w, _ = display_frame.shape
    ref_h, ref_w, _ = matched_img.shape
    new_ref_w = int(ref_w * (h / ref_h))
    resized_ref = cv2.resize(matched_img, (new_ref_w, h))

    cv2.rectangle(display_frame, (0, 0), (w, 55), (0, 180, 0), -1)
    cv2.putText(
        display_frame,
        f"ACCESS GRANTED: {matched_name}",
        (15, 38),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.8,
        (255, 255, 255),
        2,
    )

    cv2.putText(
        resized_ref,
        "REGISTERED PHOTO",
        (15, 38),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.7,
        (0, 255, 0),
        2,
    )
    cv2.putText(
        resized_ref,
        "Press SPACE to reset",
        (15, h - 20),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.6,
        (255, 255, 255),
        2,
    )

    display_frame = np.hstack((display_frame, resized_ref))

    if len(faces) == 0:
      if no_face_start_time is None:
        no_face_start_time = time.time()
      elif time.time() - no_face_start_time > 2.0:
        state = "WAITING"
        matched_img = None
    else:
      no_face_start_time = None

  cv2.imshow("Face Access System", display_frame)

  key = cv2.waitKey(1) & 0xFF
  if state == "RESULT" and key == 32:
    state = "WAITING"
    matched_img = None
  elif key == ord("q"):
    break

if ser and ser.is_open:
  ser.close()
cap.release()
cv2.destroyAllWindows()