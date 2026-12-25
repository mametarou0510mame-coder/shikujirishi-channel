"""ものづくりのもしも(旧しくじり史) Instagram リール自動投稿（まめすけの仕組みと同じ）

posts/<slug>/post.json の publish_at を過ぎた未投稿のリールを投稿し、posts/<slug>/posted.json に結果を書く。
投稿に vote（視聴者投票）があれば、投稿の直後に選択肢コメントを2つ（以上）書き込む（scripts/ig_vote.py）。
投稿に first_comment（文字列）があれば、投稿の直後に公式の案内コメントとして書き込む。
  python scripts/ig_post.py            # 時刻が来たものを投稿
  python scripts/ig_post.py --check    # トークンとアカウントの確認
  python scripts/ig_post.py --plan     # 投稿予定だけ表示
  python scripts/ig_post.py --now SLUG # 指定の投稿を今すぐ投稿
  python scripts/ig_post.py --refresh  # 長期トークンを更新して標準出力に出す
環境変数: IG_ACCESS_TOKEN（必須）, VIDEO_BASE_URL（Instagram ログインのときは必須。ワークフローが一時公開して入れる）
"""
import datetime, glob, json, os, subprocess, sys, time

sys.path.insert(0, os.path.dirname(__file__))
import ig  # noqa: E402
import ig_vote  # noqa: E402
from common import ROOT, env, http, now, parse_time, post_dir, read_json, write_json  # noqa: E402

MAX_PER_RUN = 2


def wait(cid, slug, fail_ok=False):
    """コンテナの処理が終わるのを待つ。fail_ok なら失敗時に False を返す"""
    for _ in range(90):
        st = ig.call("GET", cid, {"fields": "status_code,status"})
        if st.get("status_code") == "FINISHED":
            return True
        if st.get("status_code") in ("ERROR", "EXPIRED"):
            if fail_ok:
                print(f"::warning::{slug}: {st}")
                return False
            raise SystemExit(f"{slug}: 動画の処理に失敗: {st}")
        time.sleep(10)
    if fail_ok:
        return False
    raise SystemExit(f"{slug}: 動画の処理がタイムアウト")


def same_text(a, b):
    return "".join((a or "").split()) == "".join((b or "").split())


def already_posted(uid, caption):
    """同じキャプションの投稿が直近7日に出ていればそれを返す。投稿の記録(posted.json)が残らなかったときの二重投稿を防ぐ。"""
    since = now() - datetime.timedelta(days=7)
    for m in ig.call("GET", f"{uid}/media", {"fields": "id,caption,permalink,timestamp", "limit": 25}).get("data", []):
        t = datetime.datetime.strptime(m["timestamp"], "%Y-%m-%dT%H:%M:%S%z")
        if t >= since and same_text(m.get("caption"), caption):
            return m
    return None


def finish(slug, meta, res):
    write_json(os.path.join(post_dir(slug), "posted.json"), res)
    print(f"::notice::instagram {slug}: {res['permalink']}")
    if meta.get("first_comment"):   # 公式の案内コメント。失敗しても投稿は成功扱い
        try:
            old = [c for c in ig.comments(res["media_id"]) if same_text(c.get("text"), meta["first_comment"])]   # 二重に書かない
            res["first_comment_id"] = old[0]["id"] if old else ig.comment(res["media_id"], meta["first_comment"])
            write_json(os.path.join(post_dir(slug), "posted.json"), res)
        except SystemExit as e:
            print(f"::warning::{slug}: 案内コメントを書けませんでした: {e}")
    if meta.get("vote"):
        try:
            ig_vote.seed(slug)
        except SystemExit as e:  # コメントに失敗しても投稿は成功扱い。次の定時実行でもう一度書く
            print(f"::warning::{slug}: 選択肢コメントを書けませんでした（次の実行で再試行）: {e}")
    return res


def publish(slug):
    d = post_dir(slug)
    meta = json.load(open(os.path.join(d, "post.json"), encoding="utf-8"))
    caption = open(os.path.join(d, meta.get("caption", "caption.txt")), encoding="utf-8").read().strip()
    video = meta.get("video", "video.mp4")
    uid = ig.me()["user_id"]
    old = already_posted(uid, caption)
    if old:
        print(f"::warning::{slug}: すでに投稿されています。記録だけ残します")
        t = datetime.datetime.strptime(old["timestamp"], "%Y-%m-%dT%H:%M:%S%z")
        return finish(slug, meta, {"media_id": old["id"], "permalink": old.get("permalink", ""), "posted_at": t.isoformat()})
    if ig.HOST == "graph.instagram.com":
        base = env("VIDEO_BASE_URL").rstrip("/")
        if not base:
            raise SystemExit("VIDEO_BASE_URL が未設定です（投稿時に動画を一時公開する仕組みが必要）")
        cid = ig.call("POST", f"{uid}/media", {"media_type": "REELS", "video_url": f"{base}/{slug}/{video}",
                                               "caption": caption, "share_to_feed": "true"})["id"]
    else:
        # Facebook/統合ログインのトークン(EAA...)。
        # 1) 公開リポジトリなら raw.githubusercontent.com の動画URLを渡す（一時公開いらず）
        # 2) だめなら動画ファイルを直接アップロード（resumable）
        cid = None
        repo, sha = env("GITHUB_REPOSITORY"), subprocess.run(["git", "-C", ROOT, "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
        if repo and sha:
            url = f"https://raw.githubusercontent.com/{repo}/{sha}/posts/{slug}/{video}"
            cid = ig.call("POST", f"{uid}/media", {"media_type": "REELS", "video_url": url,
                                                   "caption": caption, "share_to_feed": "true"})["id"]
            if not wait(cid, slug, fail_ok=True):
                print(f"::warning::{slug}: 動画URLでの取り込みに失敗。直接アップロードに切り替えます")
                cid = None
        if cid is None:
            cid = ig.call("POST", f"{uid}/media", {"media_type": "REELS", "upload_type": "resumable",
                                                   "caption": caption, "share_to_feed": "true"})["id"]
            path = os.path.join(d, video)
            with open(path, "rb") as f:
                http("POST", f"https://rupload.facebook.com/ig-api-upload/{ig.VER}/{cid}", f.read(), timeout=600,
                     headers={"Authorization": f"OAuth {ig.TOKEN}", "offset": "0", "file_size": str(os.path.getsize(path)),
                              "Content-Type": "application/octet-stream"},
                     secrets=(ig.TOKEN,))
    wait(cid, slug)
    mid = ig.call("POST", f"{uid}/media_publish", {"creation_id": cid})["id"]
    link = ig.call("GET", mid, {"fields": "permalink"}).get("permalink", "")
    return finish(slug, meta, {"media_id": mid, "permalink": link, "posted_at": now().isoformat(timespec="seconds")})


def due():
    n = now()
    out = []
    for p in sorted(glob.glob(os.path.join(ROOT, "posts", "*", "post.json"))):
        d = os.path.dirname(p)
        slug = os.path.basename(d)
        if os.path.exists(os.path.join(d, "posted.json")):
            continue
        meta = read_json(p, {})
        if meta.get("hold"):
            continue
        if not os.path.exists(os.path.join(d, meta.get("video", "video.mp4"))):
            if parse_time(meta["publish_at"]) <= n:
                print(f"::warning::{slug}: 公開時刻を過ぎましたが動画がありません（{meta.get('video', 'video.mp4')}）")
            continue
        if parse_time(meta["publish_at"]) <= n:
            out.append(slug)
    return out


if __name__ == "__main__":
    a = sys.argv[1:]
    if a[:1] == ["--plan"]:
        print("due:", due() or "なし")
        sys.exit(0)
    if not ig.TOKEN:
        print("IG_ACCESS_TOKEN が未設定のため何もしません。")
        sys.exit(0)
    if a[:1] == ["--check"]:
        m = ig.me()
        print(json.dumps(m, ensure_ascii=False))
        print("publishing limit:", json.dumps(ig.call("GET", f"{m['user_id']}/content_publishing_limit",
                                                       {"fields": "quota_usage,config"}), ensure_ascii=False))
        for p in sorted(glob.glob(os.path.join(ROOT, "posts", "*", "posted.json"))):   # 二重投稿の見分けが効くか
            d = os.path.dirname(p)
            cap = open(os.path.join(d, read_json(os.path.join(d, "post.json"))["caption"]), encoding="utf-8").read()
            hit = already_posted(m["user_id"], cap)
            print("直近7日の投稿と照合:", os.path.basename(d), "一致" if hit and hit["id"] == read_json(p)["media_id"] else hit and hit["id"])
    elif a[:1] == ["--refresh"]:
        if ig.HOST == "graph.facebook.com":   # システムユーザーのトークンは期限なし
            print(ig.TOKEN); sys.exit(0)
        print(ig.call("GET", "https://graph.instagram.com/refresh_access_token", {"grant_type": "ig_refresh_token"})["access_token"])
    elif a[:1] == ["--now"]:
        publish(a[1])
    else:
        todo = due()
        print("due:", todo or "なし")
        for s in todo[:MAX_PER_RUN]:
            publish(s)
