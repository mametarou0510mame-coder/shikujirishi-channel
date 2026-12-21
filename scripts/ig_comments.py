"""投稿のコメントを読むだけ（投稿も変更もしない）。

このリポジトリは公開で、実行ログも誰でも見られる。視聴者のユーザー名をログに残さないため、
結果は受け取り側の証明書（環境変数 RECIPIENT_CERT = PEM の base64）で暗号化して出す。
使い方: python scripts/ig_comments.py <posts/ の下のフォルダ名>
"""
import base64, json, os, subprocess, sys, tempfile

sys.path.insert(0, os.path.dirname(__file__))
import ig  # noqa: E402
from common import ROOT, read_json  # noqa: E402


def fetch(media_id):
    out, after = [], None
    while True:
        p = {"fields": "id,text,username,timestamp,hidden,replies{id,text,username,timestamp}", "limit": 50}
        if after:
            p["after"] = after
        r = ig.call("GET", f"{media_id}/comments", p)
        out += r.get("data", [])
        page = r.get("paging") or {}
        after = page.get("cursors", {}).get("after")
        if not after or not page.get("next"):
            return out


def main(slug):
    cert = base64.b64decode(os.environ["RECIPIENT_CERT"], validate=True)
    if os.path.basename(slug) != slug or not slug:
        raise SystemExit("投稿フォルダ名が正しくありません")
    ig.me()  # 別のアカウントのトークンなら止まる
    posted = read_json(os.path.join(ROOT, "posts", slug, "posted.json"))
    info = ig.call("GET", posted["media_id"], {"fields": "comments_count,like_count"})
    data = {"media": info, "comments": fetch(posted["media_id"])}
    with tempfile.NamedTemporaryFile(suffix=".pem") as f:
        f.write(cert)
        f.flush()
        enc = subprocess.run(["openssl", "cms", "-encrypt", "-binary", "-aes256", "-outform", "PEM", f.name],
                             input=json.dumps(data, ensure_ascii=False).encode(), capture_output=True, check=True)
    print(f"コメント {len(data['comments'])} 件（暗号化して出力）")
    print(enc.stdout.decode())


if __name__ == "__main__":
    main(sys.argv[1])
