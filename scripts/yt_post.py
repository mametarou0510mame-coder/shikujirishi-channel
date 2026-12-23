"""ものづくりのもしも(旧しくじり史) YouTube 自動投稿（長尺・ショート）

posts/<slug>/youtube.json があり、まだ上げていないものを YouTube に上げて posts/<slug>/yt_posted.json に結果を書く。
公開時刻の48時間前から「非公開＋公開予約(publishAt)」で先に上げ、時刻どおりの公開は YouTube に任せる
（GitHub の定期実行が遅れても公開時刻がずれない。ツレドキ・まめすけと同じ方式）。

  python scripts/yt_post.py            # 対象をアップロード
  python scripts/yt_post.py --check    # 鍵の確認（つながっているチャンネルを表示）
  python scripts/yt_post.py --plan     # 何を上げる予定かだけ表示（何も上げない）
  python scripts/yt_post.py --now SLUG # 指定の投稿を今すぐ公開でアップロード
環境変数: YT_CLIENT_ID, YT_CLIENT_SECRET, YT_REFRESH_TOKEN

youtube.json の例（長尺）:
{
  "title": "製鉄所のしくみと、もしも水が止まったら｜ものづくりのもしも",
  "description_file": "description.txt",
  "tags": ["ものづくりのもしも", "製鉄所", "工場"],
  "video": "release:2026-12-20_honnoji.mp4",   # 100MB超はGitHubのリリース(media)に置く。小さければ "video.mp4"
  "thumbnail": "thumb.jpg",
  "publish_at": "2026-12-20T19:00:00+09:00",
  "playlist_id": "PLxxxx",                          # 省略可。再生リストに追加
  "synthetic": true,                                # AIで作った写実的な映像・音声を含むなら true（YouTubeの申告）
  "hold": false                                     # true の間は上げない（台本の事実確認が済むまで等）
}
"""
import datetime, glob, json, os, subprocess, sys

sys.path.insert(0, os.path.dirname(__file__))
from common import CHANNEL, ROOT, env, http, now, parse_time, post_dir, read_json, write_json  # noqa: E402

AHEAD = datetime.timedelta(hours=48)           # これより先の予約はまだ上げない
MIN_SCHEDULE = datetime.timedelta(minutes=15)  # これより近い/過ぎた時刻は即公開
MAX_PER_RUN = 2
API = "https://www.googleapis.com/youtube/v3"
UP = "https://www.googleapis.com/upload/youtube/v3"


def token():
    cid, csec, rtok = env("YT_CLIENT_ID"), env("YT_CLIENT_SECRET"), env("YT_REFRESH_TOKEN")
    if not (cid and csec and rtok):
        return None
    return http("POST", "https://oauth2.googleapis.com/token",
                {"client_id": cid, "client_secret": csec, "refresh_token": rtok, "grant_type": "refresh_token"},
                secrets=(csec, rtok))["access_token"]


def guard(tok):
    """鍵がこのチャンネル(ものづくりのもしも)のものか確かめる。ツレドキ・まめすけに上げてしまわないための安全装置。"""
    r = http("GET", f"{API}/channels?part=snippet&mine=true", headers={"Authorization": f"Bearer {tok}"})
    items = r.get("items", [])
    if not items:
        raise SystemExit("この鍵にはYouTubeチャンネルがつながっていません")
    c = items[0]
    if c["id"] != CHANNEL["youtube_channel_id"]:
        raise SystemExit(f"STOP: 鍵のチャンネルが違います: {c['snippet']['title']} ({c['id']})。"
                         f"{CHANNEL['name']} ({CHANNEL['youtube_channel_id']}) のアカウントで鍵を作り直してください。何も上げていません。")
    return c


def load(slug):
    d = post_dir(slug)
    return d, json.load(open(os.path.join(d, "youtube.json"), encoding="utf-8"))


def fetch_video(d, spec):
    """"release:<name>" なら GitHub のリリース(media)から落としてくる。それ以外は投稿フォルダのファイル。"""
    if spec.startswith("release:"):
        name = spec.split(":", 1)[1]
        out = os.path.join("/tmp", name)
        if not os.path.exists(out):
            subprocess.run(["gh", "release", "download", CHANNEL["media_release_tag"], "-p", name, "-D", "/tmp", "--clobber"], check=True)
        return out, True
    return os.path.join(d, spec), False


def already_uploaded(tok, title):
    """同じタイトルの動画が直近7日に上がっていればその動画を返す。記録(yt_posted.json)が残らなかったときの二重投稿を防ぐ。"""
    h = {"Authorization": f"Bearer {tok}"}
    uploads = "UU" + CHANNEL["youtube_channel_id"][2:]   # 非公開・予約中も含むアップロード一覧
    since = now() - datetime.timedelta(days=7)
    for it in http("GET", f"{API}/playlistItems?part=snippet&maxResults=25&playlistId={uploads}", headers=h).get("items", []):
        s = it["snippet"]
        if s["title"].strip() == title and parse_time(s["publishedAt"].replace("Z", "+00:00")) >= since:
            v = http("GET", f"{API}/videos?part=status&id={s['resourceId']['videoId']}", headers=h).get("items", [])
            if v:
                return v[0]
    return None


def upload(tok, slug, immediate=False):
    d, yt = load(slug)
    desc = yt.get("description", "")
    if yt.get("description_file"):
        desc = open(os.path.join(d, yt["description_file"]), encoding="utf-8").read()
    title = yt["title"].strip()
    if len(title) > 100:
        raise SystemExit(f"{slug}: タイトルが100文字を超えています（{len(title)}文字）")
    status = {"selfDeclaredMadeForKids": False, "containsSyntheticMedia": bool(yt.get("synthetic", True)),
              "embeddable": True, "privacyStatus": "public"}
    t = parse_time(yt.get("publish_at"))
    n = now()
    if t and not immediate:
        if t - n > MIN_SCHEDULE:
            status["privacyStatus"] = "private"   # 予約公開 = private + publishAt
            status["publishAt"] = t.astimezone(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        elif n - t > datetime.timedelta(hours=12):
            # 半日以上過ぎた枠は出さない（ツレドキで翌日枠が早朝に出た事故の再発防止）
            print(f"::warning::{slug}: 公開予定 {t.isoformat()} を12時間以上過ぎています。手で --now するか publish_at を直してください")
            return None
    meta = {"snippet": {"title": title, "description": desc.strip()[:4900], "tags": yt.get("tags", [])[:30],
                        "categoryId": str(yt.get("category", CHANNEL["youtube_category"])),
                        "defaultLanguage": "ja", "defaultAudioLanguage": "ja"},
            "status": status}
    old = already_uploaded(tok, title)
    if old:
        print(f"::warning::{slug}: すでにアップロードされています。記録だけ残します")
        st = old["status"]
        out = {"video_id": old["id"], "url": f"https://youtu.be/{old['id']}", "uploaded_at": n.isoformat(timespec="seconds"),
               "privacy": st.get("privacyStatus"), "publish_at": st.get("publishAt"),
               "upload_status": st.get("uploadStatus"), "rejection": st.get("rejectionReason")}
        write_json(os.path.join(d, "yt_posted.json"), out)
        return out
    path, tmp = fetch_video(d, yt.get("video", "video.mp4"))
    size = os.path.getsize(path)
    r = http("POST", f"{UP}/videos?uploadType=resumable&part=snippet,status", json.dumps(meta).encode(),
             {"Authorization": f"Bearer {tok}", "Content-Type": "application/json; charset=UTF-8",
              "X-Upload-Content-Type": "video/mp4", "X-Upload-Content-Length": str(size)}, raw=True)
    with open(path, "rb") as f:
        res = http("PUT", r.headers["Location"], f.read(), {"Authorization": f"Bearer {tok}", "Content-Type": "video/mp4"}, timeout=3600)
    if tmp:
        os.remove(path)
    vid = res["id"]
    thumb = yt.get("thumbnail")
    if thumb and os.path.exists(os.path.join(d, thumb)):
        ctype = "image/png" if thumb.endswith(".png") else "image/jpeg"
        try:
            with open(os.path.join(d, thumb), "rb") as f:
                http("POST", f"{UP}/thumbnails/set?videoId={vid}", f.read(), {"Authorization": f"Bearer {tok}", "Content-Type": ctype})
        except SystemExit as e:
            print(f"::warning::{slug}: サムネイルを設定できませんでした（電話番号確認が済んでいないと失敗します）: {str(e)[:200]}")
    if yt.get("playlist_id"):
        try:
            http("POST", f"{API}/playlistItems?part=snippet", json.dumps({"snippet": {
                "playlistId": yt["playlist_id"], "resourceId": {"kind": "youtube#video", "videoId": vid}}}).encode(),
                {"Authorization": f"Bearer {tok}", "Content-Type": "application/json"})
        except SystemExit as e:
            print(f"::warning::{slug}: 再生リストに追加できませんでした: {str(e)[:200]}")
    st = res.get("status", {})
    out = {"video_id": vid, "url": f"https://youtu.be/{vid}", "uploaded_at": n.isoformat(timespec="seconds"),
           "privacy": st.get("privacyStatus"), "publish_at": status.get("publishAt"),
           "upload_status": st.get("uploadStatus"), "rejection": st.get("rejectionReason")}
    write_json(os.path.join(d, "yt_posted.json"), out)
    print(f"::notice::youtube {slug}: {out['url']} ({'予約 ' + status['publishAt'] if 'publishAt' in status else '公開'})")
    return out


def due():
    n = now()
    out = []
    for p in sorted(glob.glob(os.path.join(ROOT, "posts", "*", "youtube.json"))):
        d = os.path.dirname(p)
        slug = os.path.basename(d)
        if os.path.exists(os.path.join(d, "yt_posted.json")):
            continue
        yt = read_json(p, {})
        if yt.get("hold"):
            continue
        t = parse_time(yt.get("publish_at"))
        if t is None:
            print(f"::warning::{slug}: publish_at がないので上げません（今すぐ出すなら --now）")
            continue
        if t - n <= AHEAD:
            out.append(slug)
    return out


if __name__ == "__main__":
    a = sys.argv[1:]
    if a[:1] == ["--plan"]:
        print("due:", due() or "なし")
        sys.exit(0)
    tok = token()
    if not tok:
        print("YT_CLIENT_ID / YT_CLIENT_SECRET / YT_REFRESH_TOKEN が未設定のため何もしません。")
        sys.exit(0)
    c = guard(tok)
    print("channel:", c["id"], c["snippet"]["title"])
    if a[:1] == ["--check"]:
        for p in sorted(glob.glob(os.path.join(ROOT, "posts", "*", "yt_posted.json"))):   # 二重投稿の見分けが効くか
            slug = os.path.basename(os.path.dirname(p))
            hit = already_uploaded(tok, load(slug)[1]["title"].strip())
            print("直近7日の動画と照合:", slug, "一致" if hit and hit["id"] == read_json(p)["video_id"] else hit and hit["id"])
    elif a[:1] == ["--now"]:
        upload(tok, a[1], immediate=True)
    else:
        todo = due()
        print("due:", todo or "なし")
        for s in todo[:MAX_PER_RUN]:
            upload(tok, s)
