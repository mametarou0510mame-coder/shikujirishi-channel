"""Instagram API の小道具（まめすけの ig_post.py と同じ方式：Instagram ログインの長期トークン）。"""
import os, sys

sys.path.insert(0, os.path.dirname(__file__))
from common import CHANNEL, env, http  # noqa: E402

TOKEN = env("IG_ACCESS_TOKEN")
VER = env("IG_API_VERSION", "v23.0")
IG_USER_ID = env("IG_USER_ID") or str(CHANNEL.get("instagram_user_id", ""))
# Instagram ログインのトークン(IGAA...)は graph.instagram.com、Facebook ログイン(EAA...)は graph.facebook.com
HOST = "graph.facebook.com" if TOKEN.startswith("EAA") else "graph.instagram.com"
G = f"https://{HOST}/{VER}"


def call(method, path, params=None):
    import urllib.parse
    params = dict(params or {}, access_token=TOKEN)
    url = path if path.startswith("http") else f"{G}/{path.lstrip('/')}"
    q = urllib.parse.urlencode(params)
    if method == "GET":
        return http("GET", f"{url}?{q}", secrets=(TOKEN,), timeout=120)
    return http("POST", url, params, secrets=(TOKEN,), timeout=120)


_me = None


def me():
    """つながっているアカウントを確かめる。まめすけ・ツレドキのアカウントに投稿しないための安全装置。"""
    global _me
    if _me:
        return _me
    if HOST == "graph.facebook.com":
        if not IG_USER_ID:
            raise SystemExit("IG_USER_ID が未設定です")
        r = call("GET", IG_USER_ID, {"fields": "id,username"})
        m = {"user_id": r["id"], "username": r.get("username")}
    else:
        m = call("GET", "me", {"fields": "user_id,username,account_type"})
    want = CHANNEL.get("instagram_username", "").lstrip("@")
    if not want:
        raise SystemExit("channel.json の instagram_username が空です。ものづくりのもしものInstagramユーザー名を入れてください")
    if m.get("username") != want:
        raise SystemExit(f"STOP: トークンのアカウントが違います: @{m.get('username')}（期待: @{want}）。何も投稿していません")
    _me = m
    return m


def comments(media_id):
    """投稿の最上位コメントを全部（いいね数つき）"""
    out, after = [], None
    while True:
        p = {"fields": "id,text,username,like_count,timestamp", "limit": 50}
        if after:
            p["after"] = after
        r = call("GET", f"{media_id}/comments", p)
        out += r.get("data", [])
        after = (r.get("paging") or {}).get("cursors", {}).get("after")
        if not after or not (r.get("paging") or {}).get("next"):
            return out


def comment(media_id, message):
    return call("POST", f"{media_id}/comments", {"message": message})["id"]
