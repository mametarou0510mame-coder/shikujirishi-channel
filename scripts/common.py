"""共通の小道具（HTTP・設定・時刻）。外部ライブラリなしで動く。"""
import datetime, json, os, urllib.error, urllib.parse, urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
JST = datetime.timezone(datetime.timedelta(hours=9))
CHANNEL = json.load(open(os.path.join(ROOT, "channel.json"), encoding="utf-8"))


def env(k, default=""):
    return (os.environ.get(k) or default).strip().strip('"').strip("'").strip()


def now():
    return datetime.datetime.now(datetime.timezone.utc)


def parse_time(s):
    return datetime.datetime.fromisoformat(s) if s else None


def read_json(path, default=None):
    try:
        return json.load(open(path, encoding="utf-8"))
    except FileNotFoundError:
        return default


def write_json(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")


def http(method, url, data=None, headers=None, timeout=600, raw=False, secrets=()):
    """data が dict ならフォーム送信、bytes ならそのまま送る。エラー文から秘密の値は伏せる。"""
    if isinstance(data, dict):
        data = urllib.parse.urlencode(data).encode()
        headers = dict(headers or {}, **{"Content-Type": "application/x-www-form-urlencoded"})
    req = urllib.request.Request(url, data=data, method=method, headers=headers or {})
    try:
        r = urllib.request.urlopen(req, timeout=timeout)
        return r if raw else json.loads(r.read().decode() or "{}")
    except urllib.error.HTTPError as e:
        msg = e.read().decode(errors="replace")[:1500]
        for s in secrets:
            if s:
                msg = msg.replace(s, "***")
        raise SystemExit(f"API error {e.code} on {url.split('?')[0]}: {msg}")


def post_dir(slug):
    return os.path.join(ROOT, "posts", slug)
