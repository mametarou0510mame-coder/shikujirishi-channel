"""見張り：公開時刻まで待って、投稿ワークフローを動かす。

このスクリプト自身は投稿しない。時刻が来たら instagram.yml / youtube.yml を action=post で動かすだけ。
- Instagram: 公開が LOOKAHEAD 以内に迫った投稿があれば、時刻まで待つ
- YouTube: 予約公開なので待たない。予約を入れられる時期に入っていれば動かす
- 動かしても投稿されないときは RETRY おきに MAX_TRIES 回まで試し、だめなら Issue で知らせる
- 1回の実行は6時間までなので、RUN_LIMIT を過ぎたら次の見張りに引き継ぐ
  python scripts/timer.py --plan   # 対象と次の予定を表示するだけ
"""
import datetime, glob, json, os, subprocess, sys, time

sys.path.insert(0, os.path.dirname(__file__))
import ig_post  # noqa: E402
import yt_post  # noqa: E402
from common import JST, ROOT, env, now, parse_time, read_json  # noqa: E402

LOOKAHEAD = datetime.timedelta(hours=11)
RUN_LIMIT = datetime.timedelta(minutes=320)
RETRY = datetime.timedelta(minutes=10)
MAX_TRIES = 3
POLL = 300   # 待っている間も5分ごとに予定を読み直す（時刻の変更・取り下げ・追加に追いつく）
ISSUE_TITLE = "予定の投稿が出ていません"


def gh(*args):
    return subprocess.run(["gh", *args], check=True, capture_output=True, text=True).stdout


def dispatch(workflow, **inputs):
    args = [x for k, v in inputs.items() for x in ("-f", f"inputs[{k}]={v}")]
    try:
        gh("api", "-X", "POST", f"repos/{env('GITHUB_REPOSITORY')}/actions/workflows/{workflow}/dispatches", "-f", "ref=main", *args)
    except subprocess.CalledProcessError as e:
        print(f"::warning::{workflow} を動かせませんでした: {e.stderr[:300]}")


def sync():
    """予定と投稿済みの記録を最新の main にそろえる。失敗しても次の読み直しで追いつく。"""
    for c in (["fetch", "-q", "--depth", "1", "origin", "main"], ["reset", "-q", "--hard", "FETCH_HEAD"]):
        if subprocess.run(["git", "-C", ROOT, *c]).returncode:
            print("::warning::予定の読み直しに失敗しました")
            return


def other_timer():
    """先に動いている見張りがいるか"""
    runs = json.loads(gh("api", f"repos/{env('GITHUB_REPOSITORY')}/actions/workflows/timer.yml/runs?status=in_progress&per_page=50"))
    return any(r["id"] < int(env("GITHUB_RUN_ID")) for r in runs["workflow_runs"])


def upcoming():
    """これから公開する Instagram の投稿の時刻（近い順）"""
    n, out = now(), []
    for p in glob.glob(os.path.join(ROOT, "posts", "*", "post.json")):
        d, meta = os.path.dirname(p), read_json(p, {})
        if meta.get("hold") or os.path.exists(os.path.join(d, "posted.json")):
            continue
        if not os.path.exists(os.path.join(d, meta.get("video", "video.mp4"))):
            continue
        t = parse_time(meta["publish_at"])
        if n < t <= n + LOOKAHEAD:
            out.append((t, os.path.basename(d)))
    return sorted(out)


def overdue():
    return {k: v for k, v in (("instagram.yml", ig_post.due()), ("youtube.yml", yt_post.due())) if v}


def alert(workflow, slugs):
    print(f"::error::{workflow}: {MAX_TRIES}回試しましたが投稿されていません: {slugs}")
    repo = env("GITHUB_REPOSITORY")
    if any(i["title"] == ISSUE_TITLE for i in json.loads(gh("api", f"repos/{repo}/issues?state=open&per_page=100"))):
        return
    gh("api", "-X", "POST", f"repos/{repo}/issues", "-f", f"title={ISSUE_TITLE}", "-f",
       f"body={workflow} を{MAX_TRIES}回動かしましたが、まだ投稿されていません。\n\n対象: {', '.join(slugs)}\n\n"
       f"実行ログ: https://github.com/{repo}/actions/workflows/{workflow}")


def main():
    if env("RELAY") != "true" and other_timer():
        print("別の見張りが動いているので終わります")
        return
    start, tries, last, gave_up = now(), {}, {}, set()
    while True:
        sync()
        late = {}
        for wf, slugs in overdue().items():
            slugs = [x for x in slugs if (wf, x) not in gave_up]
            if slugs and tries.get(wf, 0) >= MAX_TRIES and now() - last[wf] >= RETRY:
                gave_up.update((wf, x) for x in slugs)
                alert(wf, slugs)
            elif slugs:
                late[wf] = slugs
        for wf in [w for w in tries if w not in late]:
            del tries[wf], last[wf]   # 投稿できた（またはあきらめた）ので数え直す
        for wf, slugs in late.items():
            if wf not in last or now() - last[wf] >= RETRY:
                tries[wf], last[wf] = tries.get(wf, 0) + 1, now()
                print(f"::notice::{wf} を動かします（{tries[wf]}回目）: {slugs}")
                dispatch(wf, action="post")
        nxt = upcoming()
        if not late and not nxt:
            print("近い予定はありません")
            break
        if now() - start > RUN_LIMIT:
            print("次の見張りに引き継ぎます")
            dispatch("timer.yml", relay="true")
            break
        wait = 60 if late else POLL
        if nxt:
            left = (nxt[0][0] - now()).total_seconds()
            print(f"次: {nxt[0][1]} {nxt[0][0].astimezone(JST):%m/%d %H:%M}（あと{left / 60:.0f}分）")
            wait = min(wait, max(left, 0) + 1)
        time.sleep(wait)


if __name__ == "__main__":
    if sys.argv[1:] == ["--plan"]:
        print("今すぐ動かすもの:", overdue() or "なし")
        print("待つもの:", [(s, t.isoformat()) for t, s in upcoming()] or "なし")
    else:
        main()
