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

KB = {"keyboard": [[{"text": "Отправить мой номер", "request_contact": True}], [{"text": "Мой аккаунт"}]], "resize_keyboard": True}

CORS = {"Access-Control-Allow-Origin": "*", "Access-Control-Allow-Headers": "Content-Type", "Access-Control-Allow-Methods": "POST, GET, OPTIONS"}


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
    c = msg.get("contact")
    if c:
        if c.get("user_id") != uid:
            say(chat, "Отправь именно свой номер кнопкой «Отправить мой номер».")
            return
        r = rpc("ms_bot_phone", {"p_secret": BOT_SECRET, "p_tg": uid, "p_user": uname, "p_phone": c.get("phone_number", "")})
        if r.get("ok"):
            say(chat, "Номер <b>+%s</b> привязан.\n\nТеперь введи его в мессенджере и нажми «Получить код» — код придёт сюда сам." % esc(r["phone"]))
        else:
            say(chat, "Не получилось сохранить номер. Нужен российский номер +7. (%s)" % esc(str(r.get("err"))))
        return
    t = (msg.get("text") or "").strip().lower()
    if t in ("/me", "мой аккаунт"):
        r = rpc("ms_bot_me", {"p_secret": BOT_SECRET, "p_tg": uid})
        if r.get("ok") and r.get("name"):
            say(chat, "Твой аккаунт в мессенджере: <b>%s</b>" % esc(r["name"]))
        else:
            say(chat, "Аккаунта пока нет. Зарегистрируйся в мессенджере.")
    else:
        say(chat, "Привет! Нажми кнопку «Отправить мой номер» внизу.\nПотом введи номер в мессенджере — код регистрации придёт сюда автоматически.")


def send_code(phone, purpose):
    if purpose not in ("reg", "reset", "phone"):
        return {"ok": False, "err": "Ошибка запроса"}
    r = rpc("ms_bot_issue2", {"p_secret": BOT_SECRET, "p_phone": phone, "p_purpose": purpose})
    if not r.get("ok"):
        e = r.get("err")
        m = {"phone": "Введи номер полностью: +7 xxx xxx xx xx",
             "nophone": "Этот номер не привязан. Открой бота @imagesgramm_bot и нажми «Отправить мой номер».",
             "already": "На этот номер уже есть аккаунт: %s. Войди или нажми «Забыл пароль»." % (r.get("name") or ""),
             "noacct": "Аккаунта на этот номер нет. Создай его.",
             "wait": "Подожди 30 секунд перед новым кодом."}.get(e, "Сервер недоступен или SQL не установлен (%s)" % e)
        return {"ok": False, "err": m}
    text = {"reg": "Твой код регистрации: <code>%s</code>", "reset": "Код для смены пароля: <code>%s</code>", "phone": "Код для привязки номера: <code>%s</code>"}[purpose] % r["code"]
    res = tg("sendMessage", chat_id=r["tg"], text=text + "\nДействует 10 минут. Никому его не говори.", parse_mode="HTML")
    if not (isinstance(res, dict) and res.get("ok")):
        return {"ok": False, "err": "Бот не смог написать тебе. Открой бота и нажми /start"}
    return {"ok": True}


def esc(s):
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def out(self, code, data, ctype="application/json"):
        b = data if isinstance(data, bytes) else json.dumps(data).encode()
        self.send_response(code)
        for k, v in CORS.items():
            self.send_header(k, v)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_OPTIONS(self):
        self.out(204, b"")

    def do_GET(self):
        if self.path.split("?")[0] in ("/", "/index.html"):
            p = os.path.join(os.path.dirname(os.path.abspath(__file__)), "index.html")
            if os.path.exists(p):
                with open(p, "rb") as f:
                    self.out(200, f.read(), "text/html; charset=utf-8")
                return
        st = {"/manifest.json": "application/manifest+json", "/sw.js": "text/javascript",
              "/icon-192.png": "image/png", "/icon-512.png": "image/png", "/icon-maskable.png": "image/png"}
        pth = self.path.split("?")[0]
        if pth in st:
            p = os.path.join(os.path.dirname(os.path.abspath(__file__)), pth[1:])
            if os.path.exists(p):
                with open(p, "rb") as f:
                    self.out(200, f.read(), st[pth])
                return
        self.out(200, b"bot ok", "text/plain")

    def do_POST(self):
        n = int(self.headers.get("Content-Length", 0) or 0)
        body = self.rfile.read(n)
        if self.path == "/code":
            try:
                d = json.loads(body)
                self.out(200, send_code(str(d.get("phone", "")), str(d.get("purpose", ""))))
            except Exception:
                self.out(200, {"ok": False, "err": "Ошибка запроса"})
            return
        self.out(200, b"ok", "text/plain")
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
