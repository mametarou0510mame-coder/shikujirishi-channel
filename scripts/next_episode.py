"""「もしもの分岐」シリーズの次の話の下書きを作る（投票の集計のあとに ig_vote.py から呼ばれる）

series/<series>/series.json（シリーズ設定）と、これまでの話の script.md、投票で勝った選択から、
次の話のフォルダ（台本の型・キャプションの型・投票の型）を posts/<次のslug>/ に置く。
動画はまだないので post.json は hold: true。人が台本を確認し、動画を作って置いてから hold を外す。
有料ツールは使わない方針（2026-12-13 オーナー）なので、ここでは型と前回までの流れだけを置き、
台本の中身は claude.ai のプロジェクト内で Claude が書く（Issue の通知を見て依頼する）。

  python scripts/next_episode.py SLUG   # SLUG の投票結果から次の話を作り直す（手動）
"""
import datetime, json, os, sys

sys.path.insert(0, os.path.dirname(__file__))
from common import JST, ROOT, parse_time, post_dir, read_json, write_json  # noqa: E402

TOTAL = 5
EVERY = datetime.timedelta(days=3)
def episodes(series):
    out = []
    for name in sorted(os.listdir(os.path.join(ROOT, "posts"))):
        m = read_json(os.path.join(post_dir(name), "post.json"), {})
        if m.get("series") == series:
            out.append((m.get("episode", 0), name, m))
    return sorted(out)


def to_script_md(d, n, winner):
    lines = [f"# 第{n}話 {d.get('title', '')}", "", f"前の話で選ばれた選択: {winner['label']}", "",
             f"**冒頭テロップ**: {d.get('hook', '')}", ""]
    for i, s in enumerate(d.get("scenes", []), 1):
        lines += [f"## シーン{i}", f"- ナレーション: {s.get('narration', '')}", f"- テロップ: {s.get('telop', '')}",
                  f"- 映像: {s.get('visual', '')}", ""]
    if d.get("next_options"):
        lines += ["## 次の選択肢", *[f"- {o['key']}: {o['label']}" for o in d["next_options"]], ""]
    if d.get("fact_notes"):
        lines += ["## 事実確認メモ（公開前に必ず確認）", *[f"- {x}" for x in d["fact_notes"]], ""]
    return "\n".join(lines)


def make(prev_slug, winner):
    prev = read_json(os.path.join(post_dir(prev_slug), "post.json"))
    series = prev["series"]
    n = prev.get("episode", 1) + 1
    if n > TOTAL:
        return None
    conf = read_json(os.path.join(ROOT, "series", series, "series.json"), {})
    t = parse_time(prev["publish_at"]) + EVERY
    slug = f"{t.astimezone(JST):%Y-%m-%d}_{series}_ep{n}"
    d = post_dir(slug)
    if os.path.exists(os.path.join(d, "posted.json")):
        print(f"::warning::{slug} は投稿済みなので作り直しません")
        return slug
    history = []
    for e, name, _ in episodes(series):
        if e < n and os.path.exists(os.path.join(post_dir(name), "script.md")):
            history.append((e, open(os.path.join(post_dir(name), "script.md"), encoding="utf-8").read()))
    data = {"title": "（ここに見出し）", "hook": "", "scenes": [], "caption": "（キャプション）",
                "next_options": [{"key": "A", "label": "（史実寄り）"}, {"key": "B", "label": "（大胆な方）"}]}
    os.makedirs(d, exist_ok=True)
    open(os.path.join(d, "script.md"), "w", encoding="utf-8").write(to_script_md(data, n, winner))
    open(os.path.join(d, "caption.txt"), "w", encoding="utf-8").write(data.get("caption", "").strip() + "\n")
    write_json(os.path.join(d, "story.json"), data)
    meta = {"series": series, "episode": n, "publish_at": t.astimezone(JST).isoformat(),
            "video": "video.mp4", "caption": "caption.txt", "hold": True, "after": prev_slug, "chosen": winner}
    opts = data.get("next_options") or []
    if n < TOTAL and opts:
        meta["vote"] = {"kind": "branch", "close_hours": 40, "free": True, "free_min_likes": 10, "options": opts}
    elif n == TOTAL and opts:
        meta["vote"] = {"kind": "next_series", "close_hours": 72, "free": False, "options": opts}
    write_json(os.path.join(d, "post.json"), meta)
    print(f"::notice::次の話の下書き: posts/{slug}/（公開予定 {meta['publish_at']}・動画待ち）")
    return slug


if __name__ == "__main__":
    s = sys.argv[1]
    w = (read_json(os.path.join(post_dir(s), "vote.json"), {}) or {}).get("winner")
    if not w:
        raise SystemExit(f"{s} の投票結果（vote.json の winner）がまだありません")
    make(s, w)
