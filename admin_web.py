from datetime import datetime, timedelta
from functools import wraps
import glob
import os
import sqlite3
from flask import (
    Flask,
    flash,
    redirect,
    render_template_string,
    request,
    send_from_directory,
    session,
    url_for,
)
from PIL import Image, ImageOps
from werkzeug.utils import secure_filename

import re  # 상단 import 영역에 추가
def safe_korean_filename(name):
    """한글, 영문, 숫자, 공백, 하이픈(-), 언더스코어(_)만 허용하고 경로 탐색 문자를 제거"""
    # 경로 구분자 및 상위 디렉토리 이동 문자 제거
    name = os.path.basename(name)
    # 한글(가-힣, ㄱ-ㅎ, ㅏ-ㅣ), 영문, 숫자, 공백, 점(.), 하이픈(-), 언더스코어(_) 외 특수문자 제거
    name = re.sub(r"[^\w\s.\-가-힣ㄱ-ㅎㅏ-ㅣ]", "", name)
    return name.strip()

app = Flask(__name__)

# --- 보안 및 시스템 설정 ---
from dotenv import load_dotenv
load_dotenv()

app.secret_key = os.getenv("SECRET_KEY")  # 세션 암호화 키
ADMIN_ID = os.getenv("ADMIN_ID")  # 관리자 아이디
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD")  # 관리자 비밀번호 (운영 전 반드시 변경)

DB_PATH = "known_faces"
LOG_DB_FILE = "access_logs.db"
LOG_IMG_DIR = "logs_images"
RETENTION_DAYS = 30  # 출입 기록 및 스냅샷 보존 기간 (일)
# --------------------------

os.makedirs(DB_PATH, exist_ok=True)
os.makedirs(LOG_IMG_DIR, exist_ok=True)

last_cleanup_date = None

def init_db():
    """DB 파일 및 필수 테이블(access_logs, remote_commands)이 없으면 자동 생성"""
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
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS remote_commands (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            command TEXT NOT NULL,
            processed INTEGER DEFAULT 0
        )
    """)
    conn.commit()
    conn.close()

def login_required(f):
  """로그인 여부 검증 데코레이터"""

  @wraps(f)
  def decorated_function(*args, **kwargs):
    if not session.get("logged_in"):
      return redirect(url_for("login"))
    return f(*args, **kwargs)

  return decorated_function


def clear_deepface_cache():
  """인물 추가/삭제 시 DeepFace가 새 데이터를 즉시 반영하도록 .pkl 캐시 삭제"""
  for pkl_file in glob.glob(os.path.join(DB_PATH, "*.pkl")):
    try:
      os.remove(pkl_file)
    except OSError:
      pass


def process_and_save_image(file_stream, save_path, max_size=800, quality=85):
  """업로드된 이미지를 회전 보정, 리사이즈(최대 800px), JPEG 압축하여 저장"""
  img = Image.open(file_stream)
  img = ImageOps.exif_transpose(img)  # 스마트폰 촬영 회전 정보 자동 보정

  if img.mode != "RGB":
    img = img.convert("RGB")

  img.thumbnail((max_size, max_size), Image.Resampling.LANCZOS)
  img.save(save_path, format="JPEG", quality=quality, optimize=True)


def cleanup_old_logs(days=RETENTION_DAYS):
  """보존 기간(기본 30일)이 지난 스냅샷 이미지 및 DB 레코드 자동 삭제"""
  cutoff_date = (datetime.now() - timedelta(days=days)).strftime(
      "%Y-%m-%d %H:%M:%S"
  )
  deleted_count = 0

  if os.path.exists(LOG_DB_FILE):
    conn = sqlite3.connect(LOG_DB_FILE)
    cursor = conn.cursor()

    # 삭제 대상 스냅샷 경로 조회
    cursor.execute(
        "SELECT id, image_path FROM access_logs WHERE timestamp < ?",
        (cutoff_date,),
    )
    old_rows = cursor.fetchall()

    for row_id, img_path in old_rows:
      if img_path and os.path.exists(img_path):
        try:
          os.remove(img_path)
        except OSError:
          pass
      deleted_count += 1

    # DB에서 오래된 레코드 삭제
    cursor.execute(
        "DELETE FROM access_logs WHERE timestamp < ?", (cutoff_date,)
    )
    conn.commit()
    conn.close()

  return deleted_count


LOGIN_TEMPLATE = """
<!DOCTYPE html>
<html lang="ko">
<head>
    <meta charset="UTF-8">
    <title>관리자 로그인</title>
    <style>
        body { font-family: 'Malgun Gothic', sans-serif; background: #1a237e; display: flex; justify-content: center; align-items: center; height: 100vh; margin: 0; }
        .login-box { background: white; padding: 35px; border-radius: 10px; box-shadow: 0 4px 15px rgba(0,0,0,0.3); width: 320px; text-align: center; }
        h2 { margin-bottom: 20px; color: #1a237e; }
        input { width: 90%; padding: 10px; margin-bottom: 12px; border: 1px solid #ccc; border-radius: 5px; font-size: 14px; }
        button { width: 97%; padding: 10px; background: #1976d2; color: white; border: none; border-radius: 5px; font-size: 15px; font-weight: bold; cursor: pointer; }
        .error { color: #d32f2f; font-size: 13px; margin-bottom: 10px; }
    </style>
</head>
<body>
    <div class="login-box">
        <h2>🔒 출입통제 관리자 인증</h2>
        {% if error %}<div class="error">{{ error }}</div>{% endif %}
        <form method="post">
            <input type="text" name="username" placeholder="관리자 아이디" required autofocus>
            <input type="password" name="password" placeholder="비밀번호" required>
            <button type="submit">로그인</button>
        </form>
    </div>
</body>
</html>
"""

# 파이썬 일반 삼중 따옴표(""") 안에서 \\가 단일 역슬래시(\)로 해석되어, Jinja2 템플릿 문법 오류(TemplateSyntaxError: unexpected char '\\')가 발생했기 때문입니다.
# 파이썬 일반 문자열(""")에서는 \\를 쓰면 실제 문자열에는 \ 하나만 들어가고, Jinja2는 replace('\', '/')를 문법 오류로 인식해 500 Internal Server Error를 띄웁니다.
# 해결 방법 (2가지 중 선택)
# 방법 1: DASHBOARD_TEMPLATE을 Raw 문자열(r""")로 변경 (가장 깔끔함)
# DASHBOARD_TEMPLATE이 시작하는 줄의 삼중 따옴표 앞에 r을 붙여주세요.
# • 수정 전:python
# DASHBOARD_TEMPLATE = """
# 코드를 사용할 때는 주의가 필요합니다.
# • 수정 후:python
# DASHBOARD_TEMPLATE = r"""
# 코드를 사용할 때는 주의가 필요합니다.
# 방법 2: 파이썬 함수(os.path.basename)로 분리해 전달 (더 안전한 방식)
# HTML 템플릿 안에서 복잡한 문자열 처리를 하지 않고, index() 함수에서 미리 순수 파일명만 뽑아서 템플릿에 넘겨주면 이스케이프 문제를 원천 차단할 수 있습니다.


DASHBOARD_TEMPLATE = r"""
<!DOCTYPE html>
<html lang="ko">
<head>
    <meta charset="UTF-8">
    <title>안면인식 출입통제 관리자</title>
    <style>
        body { font-family: 'Malgun Gothic', sans-serif; margin: 30px; background: #f4f6f9; color: #333; }
        .header { display: flex; justify-content: space-between; align-items: center; margin-bottom: 20px; flex-wrap: wrap; gap: 10px; }
        h1 { color: #1a237e; margin: 0; }
        .header-actions { display: flex; gap: 10px; align-items: center; flex-wrap: wrap; }
        .alert { background: #e8f5e9; color: #2e7d32; padding: 12px 18px; border-radius: 6px; margin-bottom: 20px; border-left: 5px solid #2e7d32; font-weight: bold; }
        .container { display: flex; gap: 30px; flex-wrap: wrap; }
        .card { background: white; padding: 20px; border-radius: 8px; box-shadow: 0 2px 6px rgba(0,0,0,0.1); }
        .left { flex: 1; min-width: 320px; }
        .right { flex: 2; min-width: 500px; }
        table { width: 100%; border-collapse: collapse; margin-top: 15px; }
        th, td { border-bottom: 1px solid #ddd; padding: 10px; text-align: center; }
        th { background: #eef1f6; }
        .face-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(120px, 1fr)); gap: 15px; margin-top: 15px; }
        .face-item { border: 1px solid #ddd; border-radius: 6px; padding: 8px; text-align: center; background: #fafafa; }
        .face-item img { width: 100%; height: 110px; object-fit: cover; border-radius: 4px; }
        .badge-granted { background: #e8f5e9; color: #2e7d32; padding: 4px 8px; border-radius: 4px; font-weight: bold; }
        .badge-remote { background: #e3f2fd; color: #1565c0; padding: 4px 8px; border-radius: 4px; font-weight: bold; }
        .badge-denied { background: #ffebee; color: #c62828; padding: 4px 8px; border-radius: 4px; font-weight: bold; }
        .btn { padding: 8px 14px; border: none; border-radius: 5px; cursor: pointer; font-weight: bold; text-decoration: none; font-size: 14px; }
        .btn-primary { background: #1976d2; color: white; }
        .btn-unlock { background: #2e7d32; color: white; font-size: 15px; padding: 10px 18px; }
        .btn-unlock:hover { background: #1b5e20; }
        .btn-cleanup { background: #f57c00; color: white; }
        .btn-logout { background: #607d8b; color: white; }
        .btn-danger { background: #d32f2f; color: white; font-size: 12px; margin-top: 5px; padding: 5px 10px; }
        input[type="text"], input[type="file"] { width: 92%; padding: 8px; margin-bottom: 10px; border: 1px solid #ccc; border-radius: 4px; }
        .sub-info { font-size: 12px; color: #666; margin-top: 5px; }
    </style>
</head>
<body>
    <div class="header">
        <h1>🛡️ 안면인식 출입통제 관리자 대시보드</h1>
        <div class="header-actions">
            <form action="/unlock" method="post" style="margin:0;">
                <button type="submit" class="btn btn-unlock" onclick="return confirm('출입문을 원격으로 개방하시겠습니까?');">🔓 원격 문 열림</button>
            </form>
            <form action="/cleanup" method="post" style="margin:0;">
                <button type="submit" class="btn btn-cleanup" onclick="return confirm('{{ retention_days }}일 이상 지난 출입 기록과 스냅샷을 정리하시겠습니까?');">🧹 오래된 기록 정리</button>
            </form>
            <a href="/logout" class="btn btn-logout">로그아웃</a>
        </div>
    </div>

    {% with messages = get_flashed_messages() %}
      {% if messages %}
        {% for msg in messages %}
          <div class="alert">{{ msg }}</div>
        {% endfor %}
      {% endif %}
    {% endwith %}

    <div class="container">
        <!-- 좌측: 등록 인물 관리 -->
        <div class="card left">
            <h2>👤 신규 인물 등록</h2>
            <form action="/register" method="post" enctype="multipart/form-data">
                <input type="text" name="name" placeholder="이름 (한글 가능, 예: 홍길동)" required>
                <input type="file" name="photo" accept="image/*" required>
                <button type="submit" class="btn btn-primary" style="width:100%;">등록하기</button>
            </form>
            <div class="sub-info">* 업로드 사진은 자동으로 최대 800px 크기로 최적화됩니다.</div>

            <h2 style="margin-top: 30px;">📋 등록된 인물 ({{ users|length }}명)</h2>
            <div class="face-grid">
                {% for user in users %}
                <div class="face-item">
                    <img src="/known_faces/{{ user.filename }}" alt="{{ user.name }}">
                    <div style="margin-top: 5px; font-weight: bold;">{{ user.name }}</div>
                    <form action="/delete/{{ user.filename }}" method="post">
                        <button type="submit" class="btn btn-danger" onclick="return confirm('삭제하시겠습니까?');">삭제</button>
                    </form>
                </div>
                {% endfor %}
            </div>
        </div>

        <!-- 우측: 출입 기록 조회 -->
        <div class="card right">
            <h2>🕒 최근 출입 기록 (최신 50건 / {{ retention_days }}일 자동보관)</h2>
            <table>
                <thead>
                    <tr>
                        <th>ID</th>
                        <th>출입 시각</th>
                        <th>이름</th>
                        <th>상태</th>
                        <th>당시 스냅샷</th>
                    </tr>
                </thead>
                <tbody>
                    {% for log in logs %}
                    <tr>
                        <td>{{ log[0] }}</td>
                        <td>{{ log[1] }}</td>
                        <td><strong>{{ log[2] }}</strong></td>
                        <td>
                            {% if log[3] == 'GRANTED' %}
                                <span class="badge-granted">승인</span>
                            {% elif log[3] == 'REMOTE_OPEN' %}
                                <span class="badge-remote">원격개방</span>
                            {% else %}
                                <span class="badge-denied">거부</span>
                            {% endif %}
                        </td>
                        <td>
                            {% if log[4] %}
                                <a href="{{ url_for('serve_log_image', filename=log[4].replace('\\', '/').split('/')[-1]) }}" target="_blank">보기</a>
                            {% else %}
                                -
                            {% endif %}
                        </td>
                    </tr>
                    {% endfor %}
                </tbody>
            </table>
        </div>
    </div>
</body>
</html>
"""


@app.route("/login", methods=["GET", "POST"])
def login():
    error = None
    if request.method == "POST":
        if (
            request.form.get("username") == ADMIN_ID
            and request.form.get("password") == ADMIN_PASSWORD
        ):
            session["logged_in"] = True
            return redirect(url_for("index"))
        error = "아이디 또는 비밀번호가 일치하지 않습니다."
    return render_template_string(LOGIN_TEMPLATE, error=error)


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


@app.route("/")
@login_required
def index():
    global last_cleanup_date
    today_str = datetime.now().strftime("%Y-%m-%d")

    # 하루 1회 자동 스냅샷 정리 실행
    if last_cleanup_date != today_str:
        cleanup_old_logs(RETENTION_DAYS)
        last_cleanup_date = today_str

    users = []
    for fname in sorted(os.listdir(DB_PATH)):
        if fname.lower().endswith((".jpg", ".jpeg", ".png")):
            users.append({"name": os.path.splitext(fname)[0], "filename": fname})

    logs = []
    if os.path.exists(LOG_DB_FILE):
        conn = sqlite3.connect(LOG_DB_FILE)
        cursor = conn.cursor()
        cursor.execute(
            "SELECT id, timestamp, name, status, image_path FROM access_logs ORDER"
            " BY id DESC LIMIT 50"
        )
        logs = cursor.fetchall()
        conn.close()
        
        # for test start
        #print(logs[0], logs[-1])
        # for test end

    return render_template_string(
        DASHBOARD_TEMPLATE,
        users=users,
        logs=logs,
        retention_days=RETENTION_DAYS,
    )


@app.route("/unlock", methods=["POST"])
@login_required
def remote_unlock():
    conn = sqlite3.connect(LOG_DB_FILE)
    cursor = conn.cursor()
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS remote_commands (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            command TEXT NOT NULL,
            processed INTEGER DEFAULT 0
        )
    """)
    cursor.execute("INSERT INTO remote_commands (command) VALUES ('OPEN')")
    conn.commit()
    conn.close()
    flash("✅ 원격 문 열림 신호를 전송했습니다.")
    return redirect(url_for("index"))


@app.route("/cleanup", methods=["POST"])
@login_required
def manual_cleanup():
    deleted = cleanup_old_logs(RETENTION_DAYS)
    flash(
        f"🧹 {RETENTION_DAYS}일이 지난 오래된 출입 기록 및 스냅샷 {deleted}건을"
        " 정리했습니다."
    )
    return redirect(url_for("index"))


@app.route("/register", methods=["POST"])
@login_required
def register():
    name = safe_korean_filename(request.form.get("name", "").strip())
    photo = request.files.get("photo")
    if name and photo:
        save_path = os.path.join(DB_PATH, f"{name}.jpg")
        try:
            process_and_save_image(photo.stream, save_path, max_size=800, quality=85)
            clear_deepface_cache()
            flash(f"👤 '{name}'님이 등록되었습니다. (이미지 자동 최적화 완료)")
        except Exception as e:
            flash(f"❌ 이미지 처리 중 오류가 발생했습니다: {e}")
    return redirect(url_for("index"))


@app.route("/delete/<filename>", methods=["POST"])
@login_required
def delete(filename):
    target = os.path.join(DB_PATH, safe_korean_filename(filename))
    if os.path.exists(target):
        os.remove(target)
        clear_deepface_cache()
        flash("🗑️ 선택한 인물이 삭제되었습니다.")
    return redirect(url_for("index"))


@app.route("/known_faces/<path:filename>")
@login_required
def serve_known_face(filename):
    return send_from_directory(DB_PATH, filename)


@app.route("/logs_images/<path:filename>")
@login_required
def serve_log_image(filename):
    return send_from_directory(LOG_IMG_DIR, filename)


if __name__ == "__main__":
    init_db()  # 테이블이 없을 경우 자동 생성
    cleanup_old_logs(RETENTION_DAYS)  # 서버 시작 시 1회 정리
    app.run(host="0.0.0.0", port=5000, debug=False)
