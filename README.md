# ChatGPT AI 问答 Demo

这是一个基于 Flask + SQLite + OpenAI API 的可运行 Web App demo，覆盖注册登录、多轮 AI 问答、历史会话留存、继续历史会话、用户画像生成与查看。

## 运行

```bash
python3 -m pip install -r requirements.txt
cp .env.example .env
python3 app.py
```

浏览器打开:

```text
http://127.0.0.1:5000
```

如果没有配置 `OPENAI_API_KEY`，系统会进入 mock 回复模式，注册、登录、会话保存、画像提取仍然可以完整演示。

## OpenAI 配置

后端通过 `/chat/completions` 请求 OpenAI ChatGPT 模型:

```text
POST https://api.openai.com/v1/chat/completions
Authorization: Bearer <OPENAI_API_KEY>
```

可通过 `.env` 调整:

- `OPENAI_API_KEY`: OpenAI API Key
- `OPENAI_BASE_URL`: API Base URL，默认 `https://api.openai.com/v1`
- `OPENAI_MODEL`: 模型名，默认 `chat-latest`

## 实现逻辑

1. 用户认证
   - `users` 表保存邮箱和哈希后的密码。
   - Flask session 保存当前登录用户 ID。
   - 所有会话和消息 API 都会校验登录状态。

2. 数据隔离
   - `conversations.user_id` 绑定用户。
   - 查询、切换、发送消息时都用 `conversation_id + user_id` 校验归属。
   - 用户只能看到自己的历史会话。

3. 多轮问答
   - 用户发送消息后，后端先把用户消息写入 `messages`。
   - 后端读取该会话最近 20 条消息，拼成 OpenAI `messages`。
   - AI 回复成功后再写入 assistant 消息。
   - 前端在等待时展示 loading 状态，失败时展示错误提示。

4. 历史会话
   - `conversations` 表保存会话标题、创建时间、更新时间。
   - 侧边栏按更新时间倒序展示历史会话。
   - 点击历史会话会加载该会话完整消息，并继续在同一个会话中发送新消息。

5. 用户画像
   - 后端在每次用户发言后，用规则从文本中提取长期信息。
   - 目前 demo 提取职业、兴趣、偏好、语言习惯、项目背景和其他长期事实。
   - 画像写入 `profiles` 表，并在后续请求 ChatGPT 模型时放入 system prompt。
   - 用户可点击“查看画像”看到摘要和 JSON 数据。

## 主要文件

- `app.py`: Flask 后端、SQLite 表结构、认证、会话 API、OpenAI 调用、画像提取。
- `templates/index.html`: 单页应用 HTML。
- `static/app.js`: 登录注册、会话切换、消息发送、loading/error、画像弹窗。
- `static/app.css`: 页面样式。
