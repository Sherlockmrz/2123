import json
import os
import re
import sqlite3
import uuid
from datetime import datetime, timezone

import requests
from flask import Flask, jsonify, render_template, request, session
from werkzeug.security import check_password_hash, generate_password_hash


BASE_DIR = os.path.dirname(os.path.abspath(__file__))


def load_local_env():
    env_path = os.path.join(BASE_DIR, ".env")
    if not os.path.exists(env_path):
        return

    with open(env_path, "r", encoding="utf-8") as file:
        for line in file:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


load_local_env()

DB_PATH = os.environ.get("APP_DB_PATH", os.path.join(BASE_DIR, "chatgpt_demo.db"))
DEFAULT_MODEL = os.environ.get("OPENAI_MODEL", "chat-latest")
DEFAULT_BASE_URL = os.environ.get("OPENAI_BASE_URL", "https://api.openai.com/v1")

app = Flask(__name__)
app.secret_key = os.environ.get("FLASK_SECRET_KEY", "dev-secret-change-me")


def now_iso():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db():
    with get_db() as db:
        db.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                email TEXT NOT NULL UNIQUE,
                password_hash TEXT NOT NULL,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS conversations (
                id TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL,
                title TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                conversation_id TEXT NOT NULL,
                role TEXT NOT NULL CHECK(role IN ('user', 'assistant')),
                content TEXT NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY (conversation_id) REFERENCES conversations(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS profiles (
                user_id INTEGER PRIMARY KEY,
                data TEXT NOT NULL,
                summary TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            );
            """
        )


def current_user_id():
    return session.get("user_id")


def require_login():
    if not current_user_id():
        return jsonify({"error": "请先登录"}), 401
    return None


def row_to_dict(row):
    return dict(row) if row else None


def get_current_user():
    user_id = current_user_id()
    if not user_id:
        return None
    with get_db() as db:
        return row_to_dict(db.execute("SELECT id, email, created_at FROM users WHERE id = ?", (user_id,)).fetchone())


def get_profile(user_id):
    with get_db() as db:
        row = db.execute("SELECT data, summary, updated_at FROM profiles WHERE user_id = ?", (user_id,)).fetchone()
    if not row:
        return {"data": {}, "summary": "暂无画像信息。", "updated_at": None}
    return {
        "data": json.loads(row["data"] or "{}"),
        "summary": row["summary"],
        "updated_at": row["updated_at"],
    }


def summarize_profile(data):
    parts = []
    labels = {
        "profession": "职业",
        "interests": "兴趣",
        "preferences": "偏好",
        "language_style": "语言习惯",
        "project_background": "项目背景",
    }

    for key, label in labels.items():
        value = data.get(key)
        if isinstance(value, list) and value:
            parts.append(f"{label}: {'、'.join(value[:5])}")
        elif isinstance(value, str) and value:
            parts.append(f"{label}: {value}")

    facts = data.get("facts") or []
    if facts:
        parts.append(f"其他长期信息: {'、'.join(facts[:5])}")

    return "；".join(parts) if parts else "暂无画像信息。"


def add_unique(target, key, value):
    value = re.sub(r"\s+", " ", value).strip(" ，。,.；;")
    if not value or len(value) < 2:
        return

    target.setdefault(key, [])
    if value not in target[key]:
        target[key].append(value)
    target[key] = target[key][-8:]


def extract_profile_candidates(text):
    found = {}
    normalized = re.sub(r"\s+", " ", text.strip())

    patterns = [
        ("profession", r"(?:我是|我是一名|我现在是|我的职业是|我从事)([^。！？\n，,；;]{2,32})"),
        ("interests", r"(?:我喜欢|我感兴趣的是|我的兴趣是|我平时喜欢)([^。！？\n，,；;]{2,40})"),
        ("preferences", r"(?:我偏好|我希望|我更喜欢|请尽量|以后请)([^。！？\n，,；;]{2,48})"),
        ("language_style", r"(?:用|请用|回答时用)(中文|英文|中英双语|简洁|详细|口语化|专业一点|通俗一点)(?:回答|解释)?"),
        ("project_background", r"(?:我在做|我正在做|我的项目是|项目背景是|这个项目是)([^。！？\n，,；;]{2,60})"),
    ]

    for key, pattern in patterns:
        for match in re.finditer(pattern, normalized):
            add_unique(found, key, match.group(1))

    long_term_markers = ["我叫", "我是", "我在", "我喜欢", "我希望", "我的项目", "我的职业", "以后请"]
    if any(marker in normalized for marker in long_term_markers) and len(normalized) <= 90:
        add_unique(found, "facts", normalized)

    return found


def merge_profile(user_id, user_text):
    old_profile = get_profile(user_id)
    data = old_profile["data"]
    candidates = extract_profile_candidates(user_text)

    if not candidates:
        return old_profile

    for key, values in candidates.items():
        for value in values:
            add_unique(data, key, value)

    summary = summarize_profile(data)
    updated_at = now_iso()
    with get_db() as db:
        db.execute(
            """
            INSERT INTO profiles (user_id, data, summary, updated_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET
                data = excluded.data,
                summary = excluded.summary,
                updated_at = excluded.updated_at
            """,
            (user_id, json.dumps(data, ensure_ascii=False), summary, updated_at),
        )

    return {"data": data, "summary": summary, "updated_at": updated_at}


def get_conversation_for_user(conversation_id, user_id):
    with get_db() as db:
        return db.execute(
            "SELECT * FROM conversations WHERE id = ? AND user_id = ?",
            (conversation_id, user_id),
        ).fetchone()


def get_messages(conversation_id):
    with get_db() as db:
        rows = db.execute(
            """
            SELECT id, role, content, created_at
            FROM messages
            WHERE conversation_id = ?
            ORDER BY id ASC
            """,
            (conversation_id,),
        ).fetchall()
    return [dict(row) for row in rows]


def create_conversation(user_id, title="新的对话"):
    conversation_id = str(uuid.uuid4())
    timestamp = now_iso()
    with get_db() as db:
        db.execute(
            """
            INSERT INTO conversations (id, user_id, title, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (conversation_id, user_id, title, timestamp, timestamp),
        )
    return conversation_id


def add_message(conversation_id, role, content):
    timestamp = now_iso()
    with get_db() as db:
        cursor = db.execute(
            """
            INSERT INTO messages (conversation_id, role, content, created_at)
            VALUES (?, ?, ?, ?)
            """,
            (conversation_id, role, content, timestamp),
        )
        db.execute(
            "UPDATE conversations SET updated_at = ? WHERE id = ?",
            (timestamp, conversation_id),
        )
        return cursor.lastrowid


def maybe_update_title(conversation_id, user_text):
    title = re.sub(r"\s+", " ", user_text).strip()
    if len(title) > 24:
        title = title[:24] + "..."
    if not title:
        return

    with get_db() as db:
        message_count = db.execute(
            "SELECT COUNT(*) AS count FROM messages WHERE conversation_id = ?",
            (conversation_id,),
        ).fetchone()["count"]
        if message_count <= 1:
            db.execute(
                "UPDATE conversations SET title = ?, updated_at = ? WHERE id = ?",
                (title, now_iso(), conversation_id),
            )


def build_openai_messages(user_id, conversation_id):
    profile = get_profile(user_id)
    system_prompt = (
        "你是一个耐心、可靠的 AI 问答助手。"
        "回答时优先解决用户当前问题，必要时结合用户长期画像进行个性化表达。"
        f"当前用户画像: {profile['summary']}"
    )

    messages = [{"role": "system", "content": system_prompt}]
    for message in get_messages(conversation_id)[-20:]:
        messages.append({"role": message["role"], "content": message["content"]})
    return messages


def call_openai(messages):
    api_key = os.environ.get("OPENAI_API_KEY")
    if not api_key:
        last_user = next((message["content"] for message in reversed(messages) if message["role"] == "user"), "")
        profile_line = messages[0]["content"].split("当前用户画像:", 1)[-1].strip()
        return (
            "【Mock 回复】我已经收到你的问题。当前没有配置 OPENAI_API_KEY，所以这里返回本地演示回复。\n\n"
            f"你的问题是: {last_user}\n\n"
            f"我会在真实环境中把用户画像一起传给 ChatGPT 模型，例如: {profile_line}"
        )

    url = DEFAULT_BASE_URL.rstrip("/") + "/chat/completions"
    payload = {
        "model": DEFAULT_MODEL,
        "messages": messages,
        "temperature": 1,
        "stream": False,
    }
    response = requests.post(
        url,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        json=payload,
        timeout=45,
    )

    if response.status_code >= 400:
        detail = response.text[:300]
        raise RuntimeError(f"OpenAI API 请求失败: HTTP {response.status_code} {detail}")

    data = response.json()
    try:
        return data["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError) as exc:
        raise RuntimeError("OpenAI API 返回格式异常") from exc


@app.route("/")
def index():
    return render_template("index.html")


@app.get("/api/me")
def api_me():
    user = get_current_user()
    if not user:
        return jsonify({"user": None})
    return jsonify({"user": user, "profile": get_profile(user["id"])})


@app.post("/api/auth/register")
def api_register():
    payload = request.get_json(force=True, silent=True) or {}
    email = (payload.get("email") or "").strip().lower()
    password = payload.get("password") or ""

    if not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", email):
        return jsonify({"error": "请输入有效邮箱"}), 400
    if len(password) < 6:
        return jsonify({"error": "密码至少 6 位"}), 400

    try:
        with get_db() as db:
            cursor = db.execute(
                "INSERT INTO users (email, password_hash, created_at) VALUES (?, ?, ?)",
                (email, generate_password_hash(password), now_iso()),
            )
            user_id = cursor.lastrowid
    except sqlite3.IntegrityError:
        return jsonify({"error": "该邮箱已注册"}), 409

    session["user_id"] = user_id
    return jsonify({"user": get_current_user(), "profile": get_profile(user_id)}), 201


@app.post("/api/auth/login")
def api_login():
    payload = request.get_json(force=True, silent=True) or {}
    email = (payload.get("email") or "").strip().lower()
    password = payload.get("password") or ""

    with get_db() as db:
        user = db.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()

    if not user or not check_password_hash(user["password_hash"], password):
        return jsonify({"error": "邮箱或密码错误"}), 401

    session["user_id"] = user["id"]
    return jsonify({"user": get_current_user(), "profile": get_profile(user["id"])})


@app.post("/api/auth/logout")
def api_logout():
    session.clear()
    return jsonify({"ok": True})


@app.get("/api/conversations")
def api_conversation_list():
    auth_error = require_login()
    if auth_error:
        return auth_error

    with get_db() as db:
        rows = db.execute(
            """
            SELECT id, title, created_at, updated_at
            FROM conversations
            WHERE user_id = ?
            ORDER BY updated_at DESC
            """,
            (current_user_id(),),
        ).fetchall()
    return jsonify({"conversations": [dict(row) for row in rows]})


@app.post("/api/conversations")
def api_create_conversation():
    auth_error = require_login()
    if auth_error:
        return auth_error

    conversation_id = create_conversation(current_user_id())
    return jsonify({"conversation": row_to_dict(get_conversation_for_user(conversation_id, current_user_id()))}), 201


@app.get("/api/conversations/<conversation_id>")
def api_conversation_detail(conversation_id):
    auth_error = require_login()
    if auth_error:
        return auth_error

    conversation = get_conversation_for_user(conversation_id, current_user_id())
    if not conversation:
        return jsonify({"error": "会话不存在"}), 404

    return jsonify({"conversation": dict(conversation), "messages": get_messages(conversation_id)})


@app.post("/api/conversations/<conversation_id>/messages")
def api_send_message(conversation_id):
    auth_error = require_login()
    if auth_error:
        return auth_error

    user_id = current_user_id()
    conversation = get_conversation_for_user(conversation_id, user_id)
    if not conversation:
        return jsonify({"error": "会话不存在"}), 404

    payload = request.get_json(force=True, silent=True) or {}
    content = (payload.get("content") or "").strip()
    if not content:
        return jsonify({"error": "消息不能为空"}), 400
    if len(content) > 4000:
        return jsonify({"error": "单条消息不能超过 4000 字"}), 400

    add_message(conversation_id, "user", content)
    maybe_update_title(conversation_id, content)
    profile = merge_profile(user_id, content)
    messages_for_ai = build_openai_messages(user_id, conversation_id)

    try:
        assistant_content = call_openai(messages_for_ai)
    except Exception as exc:
        return jsonify({"error": str(exc), "messages": get_messages(conversation_id), "profile": profile}), 502

    add_message(conversation_id, "assistant", assistant_content)
    updated_conversation = row_to_dict(get_conversation_for_user(conversation_id, user_id))
    return jsonify(
        {
            "conversation": updated_conversation,
            "messages": get_messages(conversation_id),
            "profile": get_profile(user_id),
        }
    )


@app.get("/api/profile")
def api_profile():
    auth_error = require_login()
    if auth_error:
        return auth_error
    return jsonify({"profile": get_profile(current_user_id())})


if __name__ == "__main__":
    init_db()
    debug = os.environ.get("FLASK_DEBUG", "1") == "1"
    app.run(host="127.0.0.1", port=int(os.environ.get("PORT", "5000")), debug=debug)
