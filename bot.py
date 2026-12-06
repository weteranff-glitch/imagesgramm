# Telegram-бот регистрации мессенджера. Только стандартная библиотека Python (pip ничего ставить не нужно).
# Работает через webhook: Telegram стучится на твой адрес Render, поэтому бесплатный сервис может спать между сообщениями.
import json, os, sys, threading, urllib.request, urllib.error
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

TOKEN = os.environ.get("TG_TOKEN", "9262399573:AAHDrnvAix5XLwyYvr0-403TIMxwXK5zmrs")
SB_URL = os.environ.get("SB_URL", "https://dmbsmvubmcqcmizikuwr.supabase.co")
SB_KEY = os.environ.get("SB_KEY", "sb_publishable_BMV2UT_G6mImmHx7RcWRmg_pD4zxKLS")
BOT_SECRET = os.environ.get("BOT_SECRET", "7a7b176012ad595f7c38480eb8e744ef")
PORT = int(os.environ.get("PORT", "8080"))
BASE = os.environ.get("RENDER_EXTERNAL_URL") or os.environ.get("PUBLIC_URL", "")
HOOK_PATH = "/hook/" + TOKEN.split(":")[1][:16]

KB = {"keyboard": [[{"text": "Получить код регистрации"}], [{"text": "Сбросить пароль"}, {"text": "Мой аккаунт"}]], "resize_keyboard": True}


def http(url, data=None, headers=None, timeout=20):
    req = urllib.request.Request(url, data=json.dumps(data).encode() if data is not None else None,
                                 headers=dict({"Content-Type": "application/json"}, **(headers or {})))
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read() or b"null")
    except urllib.error.HTTPError as e:
        try:
            return json.loads(e.read())
        except Exception:
            return {"ok": False, "err": "http %s" % e.code}
    except Exception as e:
        return {"ok": False, "err": str(e)}


def tg(method, **kw):
    return http("https://api.telegram.org/bot%s/%s" % (TOKEN, method), kw)


def rpc(fn, args):
    return http("%s/rest/v1/rpc/%s" % (SB_URL, fn), args, {"apikey": SB_KEY, "Authorization": "Bearer " + SB_KEY})


def say(chat, text):
    tg("sendMessage", chat_id=chat, text=text, parse_mode="HTML", reply_markup=KB)


def handle(msg):
    chat = msg["chat"]["id"]
    if msg["chat"].get("type") != "private":
        return
    user = msg.get("from", {})
    uid = user.get("id", chat)
    uname = user.get("username") or user.get("first_name") or ""
    t = (msg.get("text") or "").strip().lower()

    if t.startswith("/start") or t in ("/help", "помощь"):
        say(chat, "Привет! Я выдаю коды для входа в мессенджер.\n\n"
                  "<b>Получить код регистрации</b> — для создания аккаунта (код действует 10 минут).\n"
                  "<b>Сбросить пароль</b> — если забыл пароль.\n\n"
                  "Один Telegram — один аккаунт.")
    elif t in ("/code", "получить код регистрации"):
        r = rpc("ms_bot_issue", {"p_secret": BOT_SECRET, "p_tg": uid, "p_user": uname, "p_purpose": "reg"})
        reply(chat, r, "reg")
    elif t in ("/reset", "сбросить пароль"):
        r = rpc("ms_bot_issue", {"p_secret": BOT_SECRET, "p_tg": uid, "p_user": uname, "p_purpose": "reset"})
        reply(chat, r, "reset")
    elif t in ("/me", "мой аккаунт"):
        r = rpc("ms_bot_me", {"p_secret": BOT_SECRET, "p_tg": uid})
        if r.get("ok") and r.get("name"):
            say(chat, "Твой аккаунт в мессенджере: <b>%s</b>" % esc(r["name"]))
        elif r.get("ok"):
            say(chat, "Аккаунта пока нет. Нажми «Получить код регистрации».")
        else:
            say(chat, "Сервер недоступен, попробуй позже.")
    else:
        say(chat, "Выбери действие на кнопках ниже.")


def reply(chat, r, purpose):
    if r.get("ok"):
        if purpose == "reg":
            say(chat, "Твой код регистрации: <code>%s</code>\n\nВведи его в мессенджере на экране «Создать аккаунт». Действует 10 минут." % r["code"])
        else:
            say(chat, "Код для смены пароля (аккаунт <b>%s</b>): <code>%s</code>\n\nВведи его в мессенджере на экране «Забыл пароль». Действует 10 минут." % (esc(r.get("name") or ""), r["code"]))
        return
    e = r.get("err")
    if e == "already":
        say(chat, "На этот Telegram уже есть аккаунт: <b>%s</b>. Если забыл пароль, нажми «Сбросить пароль»." % esc(r.get("name") or ""))
    elif e == "noacct":
        say(chat, "Аккаунта ещё нет. Нажми «Получить код регистрации».")
    elif e == "wait":
        say(chat, "Подожди полминуты перед новым кодом.")
    elif e == "secret":
        say(chat, "Ошибка настройки: неверный секрет бота (BOT_SECRET). Сообщи владельцу.")
    else:
        say(chat, "Сервер недоступен или SQL не установлен. Попробуй позже. (%s)" % esc(str(e)))


def esc(s):
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"bot ok")

    def do_POST(self):
        n = int(self.headers.get("Content-Length", 0) or 0)
        body = self.rfile.read(n)
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"ok")
        if self.path != HOOK_PATH:
            return
        try:
            up = json.loads(body)
            if up.get("message"):
                threading.Thread(target=handle, args=(up["message"],), daemon=True).start()
        except Exception as ex:
            print("bad update", ex, file=sys.stderr)


def poll_loop():  # запасной режим для запуска на своём компьютере без публичного адреса
    off = 0
    tg("deleteWebhook")
    while True:
        r = http("https://api.telegram.org/bot%s/getUpdates" % TOKEN, {"offset": off, "timeout": 50}, timeout=65)
        for up in r.get("result", []) if isinstance(r, dict) else []:
            off = up["update_id"] + 1
            if up.get("message"):
                handle(up["message"])


if __name__ == "__main__":
    if "--poll" in sys.argv:
        poll_loop()
    else:
        if BASE:
            print("setWebhook:", tg("setWebhook", url=BASE.rstrip("/") + HOOK_PATH, allowed_updates=["message"]))
        else:
            print("Нет RENDER_EXTERNAL_URL/PUBLIC_URL: webhook не установлен")
        print("listening on", PORT)
        ThreadingHTTPServer(("0.0.0.0", PORT), H).serve_forever()
