# しくじり史 自動投稿

YouTube「しくじり史」(@shikujirishi) と Instagram の自動投稿。ツレドキ・まめすけの仕組みを元にしています。

- `posts/<日付>_<名前>/` … 1投稿＝1フォルダ
  - `youtube.json` があれば YouTube に上げる（公開48時間前から予約アップロード）。書き方は `scripts/yt_post.py` の先頭
  - `post.json` があれば Instagram リールに出す（公開時刻を過ぎたら投稿）
  - `"hold": true` の間はどちらも出さない
- `series/` … Instagram「もしもの分岐」シリーズの設定（型は `docs/IF_SERIES.md`）
- 本人作業（鍵の発行）は `docs/SETUP.md`
- `.claude/skills/ffmpeg-skill/` … 動画の編集・点検に使う Claude 用スキル（[ffmpeg-skill](https://github.com/kajisho5/ffmpeg-skill) 5.6.0、MIT）

## 自動で動くもの（GitHub Actions）

| ワークフロー | いつ | すること |
|---|---|---|
| YouTube（自動投稿） | 3時間ごと（遅れることがある） | 48時間以内に公開する動画を予約アップロード。鍵がしくじり史のチャンネルでなければ止まる |
| 見張り（timer.yml） | 30分ごと（遅れることがある）・`posts/` の変更時 | GitHub の定時実行は数時間遅れるので、公開が11時間以内に近づいたら時刻まで待ち、ちょうどに投稿の2つを動かす。3回試して出なければ Issue で通知 |
| Instagram（リール自動投稿・視聴者投票） | 毎時（遅れることがある） | 公開時刻を過ぎたリールを投稿 → 選択肢コメント → 40時間後に集計 → 次の話のフォルダ（型）を作成 → Issue で通知 |
| Instagram トークン作り直し | 手動 | 認可コードから60日トークンを作って登録 |

失敗したときは Issue が立ちます。
