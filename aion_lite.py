import urllib.request
import json
import xml.etree.ElementTree as ET
import threading
import time
import datetime
import os
from http.server import HTTPServer, BaseHTTPRequestHandler

TELEGRAM_TOKEN = os.environ.get('TELEGRAM_TOKEN', '')
GROQ_API_KEY   = os.environ.get('GROQ_API_KEY', '')
PORT           = int(os.environ.get('PORT', 8080))
DIGEST_HOUR    = 7
DATA_FILE      = "aion_data.json"

CYBER_FEEDS = [
    ("The Hacker News",  "https://feeds.feedburner.com/TheHackersNews"),
    ("Krebs on Security","https://krebsonsecurity.com/feed/"),
    ("BleepingComputer", "https://www.bleepingcomputer.com/feed/"),
    ("Dark Reading",     "https://www.darkreading.com/rss.xml"),
    ("CISA Alerts",      "https://www.cisa.gov/uscert/ncas/alerts.xml"),
]

class HealthHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"AION LITE running.")
    def log_message(self, format, *args):
        pass

def start_health_server():
    server = HTTPServer(('0.0.0.0', PORT), HealthHandler)
    print(f"[HEALTH] Port {PORT}")
    server.serve_forever()

def load_data():
    if os.path.exists(DATA_FILE):
        with open(DATA_FILE, 'r') as f:
            return json.load(f)
    return {"reminders": []}

def save_data(data):
    with open(DATA_FILE, 'w') as f:
        json.dump(data, f)

def tg(method, params=None):
    url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/{method}"
    data = json.dumps(params).encode() if params else None
    req = urllib.request.Request(
        url, data=data,
        headers={'Content-Type': 'application/json'} if data else {}
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(r.read().decode())
    except Exception as e:
        print(f"[TG ERROR] {e}")
        return None

def send(chat_id, text):
    MAX = 4000
    while text:
        chunk = text[:MAX]
        text  = text[MAX:]
        tg("sendMessage", {
            "chat_id": chat_id,
            "text": chunk,
            "parse_mode": "Markdown",
            "disable_web_page_preview": False
        })
        if text:
            time.sleep(0.5)

def ask_ai(prompt, system=None):
    if not system:
        system = (
            "You are AION, a cybersecurity AI assistant for "
            "John Emmanuel Sani (Emiy De'Crasher), 100-level "
            "Cybersecurity Engineering student at FUASK Nigeria. "
            "Be direct, practical, student-friendly."
        )
    payload = {
        "model": "llama-3.1-8b-instant",
        "messages": [
            {"role": "system", "content": system},
            {"role": "user",   "content": prompt}
        ],
        "max_tokens": 900
    }
    req = urllib.request.Request(
        "https://api.groq.com/openai/v1/chat/completions",
        data=json.dumps(payload).encode(),
        headers={
            "Content-Type":  "application/json",
            "Authorization": f"Bearer {GROQ_API_KEY}"
        }
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            result = json.loads(r.read().decode())
            return result['choices'][0]['message']['content']
    except Exception as e:
        return f"AI error: {e}"

def fetch_rss(source_name, url, max_items=4):
    items = []
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "AION-Bot/1.0"})
        with urllib.request.urlopen(req, timeout=15) as r:
            content = r.read().decode('utf-8', errors='ignore')
        root = ET.fromstring(content)
        for item in root.findall('.//item')[:max_items]:
            title = item.findtext('title', '').strip()
            link  = item.findtext('link',  '').strip()
            if title and link:
                items.append({"source": source_name, "title": title, "link": link})
    except Exception as e:
        print(f"[RSS ERROR] {source_name}: {e}")
    return items

def get_all_cyber_news():
    all_news = []
    for name, url in CYBER_FEEDS:
        all_news.extend(fetch_rss(name, url))
    return all_news

def send_cyber_digest(chat_id):
    send(chat_id, "🔍 *Scanning cybersecurity intel... please wait.*")
    news = get_all_cyber_news()
    if not news:
        send(chat_id, "Could not fetch news. Try again later.")
        return
    raw = "\n".join(f"[{n['source']}] {n['title']} | {n['link']}" for n in news[:20])
    prompt = f"""Pick TOP 6 most important cybersecurity news for a Nigerian 100-level Cybersecurity student learning ethical hacking, OSINT, network security.

NEWS:
{raw}

Format each like this:
🔐 *[Title]*
📰 Source: [Source]
🔗 [URL]
💡 Why it matters: [one sentence for a student]
────────────"""
    digest = ask_ai(prompt)
    today = datetime.date.today().strftime("%A, %B %d %Y")
    send(chat_id, f"🛡️ *AION CYBER DIGEST*\n_{today}_\n\n{digest}\n\n_Stay sharp, Emiy._ 🎯")

def set_reminder(text, chat_id):
    parts = text.strip().split(' ', 2)
    if len(parts) < 3:
        send(chat_id, "Usage:\n`/remind 18:00 Study PHY 102`\n`/remind 30min Call back`")
        return
    time_str = parts[1]
    msg      = parts[2]
    now      = datetime.datetime.now()
    try:
        if 'min' in time_str:
            mins    = int(time_str.replace('min', '').strip())
            fire_at = now + datetime.timedelta(minutes=mins)
            label   = f"in *{mins} minutes*"
        else:
            h, m    = map(int, time_str.split(':'))
            fire_at = now.replace(hour=h, minute=m, second=0, microsecond=0)
            if fire_at <= now:
                fire_at += datetime.timedelta(days=1)
            label = f"at *{time_str}*"
        data = load_data()
        data['reminders'].append({
            "timestamp": fire_at.timestamp(),
            "message": msg,
            "chat_id": chat_id
        })
        save_data(data)
        send(chat_id, f"✅ Reminder set {label}!\n📝 _{msg}_")
    except:
        send(chat_id, "❌ Invalid time. Use `18:00` or `30min`")

def reminder_loop():
    while True:
        try:
            data = load_data()
            now  = datetime.datetime.now().timestamp()
            keep = []
            for r in data['reminders']:
                if now >= r['timestamp']:
                    send(r['chat_id'], f"⏰ *REMINDER!*\n\n📝 {r['message']}")
                else:
                    keep.append(r)
            if len(keep) != len(data['reminders']):
                data['reminders'] = keep
                save_data(data)
        except Exception as e:
            print(f"[REMINDER ERROR] {e}")
        time.sleep(30)

def digest_scheduler(chat_id):
    sent_today = -1
    while True:
        now = datetime.datetime.now()
        if now.hour == DIGEST_HOUR and now.minute < 2 and now.day != sent_today:
            send_cyber_digest(chat_id)
            sent_today = now.day
        time.sleep(45)

HELP_TEXT = """🤖 *AION LITE — Commands*

/cyber — Today's top 6 cybersecurity links
/remind 18:00 [msg] — Set time reminder
/remind 30min [msg] — Remind in X minutes
/ask [question] — Ask AI anything
/topic [topic] — Cybersecurity lesson
/help — Show this menu

📡 _Auto-digest at 7:00 AM daily._
🛡️ _Built for Emiy De'Crasher — FUASK CYB 100L_"""

def handle(message, chat_id):
    text = (message.get('text') or '').strip()
    if not text:
        return
    if text.startswith('/start'):
        send(chat_id, "🤖 *AION LITE is online, Emiy!*\n\nI watch the internet so you never miss anything important.\n\n" + HELP_TEXT)
    elif text.startswith('/cyber'):
        send_cyber_digest(chat_id)
    elif text.startswith('/remind'):
        set_reminder(text[7:].strip(), chat_id)
    elif text.startswith('/topic'):
        topic = text[6:].strip()
        if topic:
            send(chat_id, f"📚 *Loading:* _{topic}_...")
            send(chat_id, ask_ai(
                f"Teach me '{topic}' in cybersecurity. Simple language for a 100-level student. "
                f"Include: definition, how it works, real example, one practical home lab exercise."
            ))
        else:
            send(chat_id, "Usage: `/topic SQL Injection`")
    elif text.startswith('/ask'):
        q = text[4:].strip()
        if q:
            send(chat_id, "🧠 *Thinking...*")
            send(chat_id, ask_ai(q))
        else:
            send(chat_id, "Usage: `/ask How does a DDoS attack work?`")
    elif text.startswith('/help'):
        send(chat_id, HELP_TEXT)
    else:
        send(chat_id, ask_ai(text))

def run():
    print("🚀 AION LITE starting up...")
    threading.Thread(target=start_health_server, daemon=True).start()
    threading.Thread(target=reminder_loop, daemon=True).start()
    print("📡 Waiting for Telegram messages...")
    offset = 0
    digest_started = False
    while True:
        try:
            result = tg("getUpdates", {"offset": offset, "timeout": 20})
            if not result or not result.get('ok'):
                time.sleep(3)
                continue
            for update in result.get('result', []):
                offset  = update['update_id'] + 1
                message = update.get('message', {})
                chat_id = message.get('chat', {}).get('id')
                if chat_id and not digest_started:
                    threading.Thread(target=digest_scheduler, args=(chat_id,), daemon=True).start()
                    digest_started = True
                if message.get('text') and chat_id:
                    handle(message, chat_id)
        except Exception as e:
            print(f"[MAIN ERROR] {e}")
            time.sleep(5)

if __name__ == '__main__':
    run()
