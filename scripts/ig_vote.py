"""Instagram 視聴者投票（「もしもの分岐」シリーズ）

post.json の "vote" がある投稿について：
  seed  … 投稿直後に、選択肢ごとに1つずつ運営コメントを書く（「この選択に❤️で投票」）
  tally … 締め切り（投稿から close_hours 時間後）に、各選択肢コメントのいいね数を数えて勝ちを決める。
          視聴者の自由コメントが「どの公式選択肢よりいいねが多く、かつ free_min_likes 以上」なら、それを新しい選択肢として採用候補にする。
          同点なら「A」「B」とだけ書いたコメント数で決め、それも同点なら A（史実に近い方を A にしておく）。
  結果は posts/<slug>/vote.json に書き、次の話のフォルダ（scripts/next_episode.py）を作る。

  python scripts/ig_vote.py            # seed の書き残し・締め切りが来た集計をまとめて行う（定時実行）
  python scripts/ig_vote.py --status   # 各投稿の途中経過を表示（何も書かない）
  python scripts/ig_vote.py --tally SLUG  # 締め切り前でも集計する

post.json の vote の例:
  "vote": {"kind": "branch", "close_hours": 40, "free": true, "free_min_likes": 10,
           "options": [{"key": "A", "label": "家康につく"}, {"key": "B", "label": "三成につく"}]}
  kind: branch = 次の話の分岐 / next_series = 最終話で次のシリーズのテーマを選ぶ
"""
import datetime, glob, json, os, re, sys, unicodedata

sys.path.insert(0, os.path.dirname(__file__))
import ig  # noqa: E402
from common import ROOT, now, parse_time, post_dir, read_json, write_json  # noqa: E402

MARK = {"A": "🅰", "B": "🅱", "C": "Ⓒ", "D": "Ⓓ"}
NG = re.compile(r"https?://|www\.|LINE|副業|稼げ|儲か|フォロー返|相互|DM|ＤＭ|死ね|殺す|バカ|アホ|クソ|ブス|キモ|在日|チョン|シナ", re.I)


def vote_path(slug):
    return os.path.join(post_dir(slug), "vote.json")


def seed_text(o, kind):
    head = f"{MARK.get(o['key'], o['key'])} {o['key']}｜{o['label']}"
    if kind == "next_series":
        return f"{head}\n次はこれが見たい！→ このコメントに❤️"
    return f"{head}\nこの選択をするなら → このコメントに❤️\n（いいねが一番多い選択で次の話が進みます）"


def seed(slug):
    meta = read_json(os.path.join(post_dir(slug), "post.json"))
    posted = read_json(os.path.join(post_dir(slug), "posted.json"))
    v = read_json(vote_path(slug), {}) or {}
    seeds = v.setdefault("seed_comments", {})
    for o in meta["vote"]["options"]:
        if o["key"] in seeds:
            continue
        seeds[o["key"]] = ig.comment(posted["media_id"], seed_text(o, meta["vote"].get("kind", "branch")))
        write_json(vote_path(slug), v)
    v.setdefault("seeded_at", now().isoformat(timespec="seconds"))
    write_json(vote_path(slug), v)
    print(f"::notice::{slug}: 選択肢コメント {len(seeds)} 件")


def simple_pick(text):
    """「A」「Ｂで！」「🅰」のような投票だけのコメントなら A/B… を返す"""
    t = unicodedata.normalize("NFKC", text).strip().replace("🅰", "A").replace("🅱", "B")
    m = re.match(r"^([A-Da-d])(?![A-Za-z])\s*(で|に|一択|派|!|！|。|$)", t)
    return m.group(1).upper() if m else None


def count(slug):
    meta = read_json(os.path.join(post_dir(slug), "post.json"))
    vote = meta["vote"]
    posted = read_json(os.path.join(post_dir(slug), "posted.json"))
    v = read_json(vote_path(slug), {}) or {}
    seeds = v.get("seed_comments", {})
    me = ig.me()["username"]
    cs = ig.comments(posted["media_id"])
    by_id = {c["id"]: c for c in cs}
    labels = {o["key"]: o["label"] for o in vote["options"]}
    likes = {k: (by_id.get(cid) or {}).get("like_count", 0) for k, cid in seeds.items()}
    text_votes = {k: 0 for k in labels}
    free = []
    for c in cs:
        if c.get("username") == me or c["id"] in seeds.values():
            continue
        text = c.get("text") or ""
        k = simple_pick(text)
        if k in text_votes:
            text_votes[k] += 1
            continue
        if vote.get("free", True) and 6 <= len(text) <= 150 and not NG.search(text):
            free.append({"id": c["id"], "text": text, "likes": c.get("like_count", 0)})
    free.sort(key=lambda x: -x["likes"])
    return {"likes": likes, "text_votes": text_votes, "labels": labels, "free_top": free[:5],
            "comments_total": len(cs), "counted_at": now().isoformat(timespec="seconds")}


def decide(c, vote):
    keys = list(c["labels"])
    best = max(keys, key=lambda k: (c["likes"].get(k, 0), c["text_votes"].get(k, 0), -keys.index(k)))
    top = c["likes"].get(best, 0)
    fmin = vote.get("free_min_likes", 10)
    if vote.get("kind", "branch") == "branch" and c["free_top"] and c["free_top"][0]["likes"] >= fmin and c["free_top"][0]["likes"] > top:
        f = c["free_top"][0]
        # 視聴者の自由案を採用。ただし内容は人が確認する（needs_review）
        return {"key": "FREE", "label": f["text"], "likes": f["likes"], "comment_id": f["id"], "needs_review": True}
    return {"key": best, "label": c["labels"][best], "likes": top, "needs_review": False}


def tally(slug):
    meta = read_json(os.path.join(post_dir(slug), "post.json"))
    c = count(slug)
    w = decide(c, meta["vote"])
    v = read_json(vote_path(slug), {}) or {}
    v.update(count=c, winner=w, closed_at=now().isoformat(timespec="seconds"))
    write_json(vote_path(slug), v)
    print(f"::notice::{slug}: 結果 {w['key']}「{w['label']}」❤️{w['likes']} / 内訳 {c['likes']} / 投票コメント {c['text_votes']}")
    summary = [f"## {meta.get('series', '')} 第{meta.get('episode', '?')}話の投票結果",
               f"- 採用: **{w['key']}「{w['label']}」**（❤️{w['likes']}）" + ("　⚠️視聴者の自由案。内容を確認してください" if w["needs_review"] else ""),
               *[f"- {k}「{c['labels'][k]}」: ❤️{c['likes'].get(k, 0)}・投票コメント {c['text_votes'].get(k, 0)}" for k in c["labels"]],
               f"- コメント総数: {c['comments_total']}"]
    if c["free_top"]:
        summary.append("- 自由コメント上位: " + " / ".join(f"「{f['text'][:30]}」❤️{f['likes']}" for f in c["free_top"][:3]))
    nxt = None
    if meta["vote"].get("kind", "branch") == "branch" and meta.get("series"):
        import next_episode
        nxt = next_episode.make(slug, w)
        if nxt:
            summary += ["", f"次の話のフォルダ: `posts/{nxt}/`（台本 script.md・キャプション caption.txt は型だけ）。",
                        "claude.ai のプロジェクトで「次の話を書いて」と頼むと、この結果をもとに台本とキャプションを書きます。",
                        f"動画 video.mp4 を置いて post.json の hold を false にすると、{read_json(os.path.join(post_dir(nxt), 'post.json'))['publish_at']} に自動で出ます。"]
    with open("/tmp/vote_summary.md", "a", encoding="utf-8") as f:
        f.write("\n".join(summary) + "\n\n")
    return w


def votes():
    for p in sorted(glob.glob(os.path.join(ROOT, "posts", "*", "post.json"))):
        meta = read_json(p, {})
        d = os.path.dirname(p)
        if meta.get("vote") and os.path.exists(os.path.join(d, "posted.json")):
            yield os.path.basename(d), meta


def run():
    n = now()
    for slug, meta in votes():
        v = read_json(vote_path(slug), {}) or {}
        if v.get("winner"):
            continue
        if len(v.get("seed_comments", {})) < len(meta["vote"]["options"]):
            seed(slug)
        posted_at = parse_time(read_json(os.path.join(post_dir(slug), "posted.json"))["posted_at"])
        close = posted_at + datetime.timedelta(hours=meta["vote"].get("close_hours", 40))
        if n >= close:
            tally(slug)


if __name__ == "__main__":
    a = sys.argv[1:]
    if not ig.TOKEN:
        print("IG_ACCESS_TOKEN が未設定のため何もしません。")
        sys.exit(0)
    if a[:1] == ["--status"]:
        for slug, meta in votes():
            v = read_json(vote_path(slug), {}) or {}
            print(slug, "結果:" if v.get("winner") else "途中:", json.dumps(v.get("winner") or count(slug), ensure_ascii=False)[:600])
    elif a[:1] == ["--tally"]:
        tally(a[1])
    else:
        run()
