# 本人作業の手順（鍵の発行と登録）

パスワード入力・鍵の発行・GitHub のシークレット登録は本人作業です。
**どの画面でも、右上のアカウントがしくじり史用の Google アカウントになっているかを先に確かめてください。**
ツレドキ・まめすけ側の設定は変えません（同じ Google Cloud / Meta アプリを使いますが、新しい鍵を「追加で」作るだけです）。

鍵を登録する場所：GitHub のこのリポジトリ → Settings → Secrets and variables → Actions → New repository secret

## 1. YouTube の鍵（15分）

まめすけ・ツレドキで使っている Google Cloud のプロジェクト（OAuth クライアント）をそのまま使います。
新しいプロジェクトを作ると、審査が済むまで API で上げた動画が非公開に固定されるためです。

1. https://console.cloud.google.com/apis/credentials を開き、まめすけで使っているプロジェクトを選ぶ
2. 「OAuth 2.0 クライアント ID」のクライアントを開き、**クライアント ID** と **クライアント シークレット** を控える
3. 同じ画面の「承認済みのリダイレクト URI」に `https://developers.google.com/oauthplayground` が無ければ追加して保存（既存の URI は消さない）
4. 「OAuth 同意画面」が「本番環境」になっているか確認（「テスト」だと鍵が7日で切れます。テストのままなら、テストユーザーにしくじり史用の Google アカウントを追加）
5. https://developers.google.com/oauthplayground を開く → 右上の歯車 → 「Use your own OAuth credentials」にチェック → 2 の ID とシークレットを入れる
6. 左の入力欄に次の2つを入れて「Authorize APIs」
   `https://www.googleapis.com/auth/youtube.upload https://www.googleapis.com/auth/youtube`
7. **しくじり史用の Google アカウント**を選び、チャンネル選択で **しくじり史** を選んで許可
8. 「Exchange authorization code for tokens」→ 表示された **Refresh token** を控える
9. GitHub のシークレットに3つ登録：`YT_CLIENT_ID` / `YT_CLIENT_SECRET` / `YT_REFRESH_TOKEN`
10. Actions → 「YouTube（自動投稿）」→ Run workflow（check）→ ログに `channel: UCOImRx8kPYBGTfVxex34c8A しくじり史` と出れば完了
    （違うチャンネルの鍵だと「STOP」と出て何も上げません）

## 2. Instagram アカウントと鍵（20分）

1. Instagram アプリで新しいアカウントを作る（例 `@shikujirishi`、メールはしくじり史用の Google アカウントのもの）
2. 設定 → アカウントの種類 → **プロアカウント（クリエイター）** に切り替え、カテゴリは「教育」など
3. プロフィールのリンクに YouTube チャンネル `https://www.youtube.com/@shikujirishi` を入れる
4. https://developers.facebook.com/apps でまめすけのアプリを開く → 「Instagram API（Instagramログイン）」→「アカウントを追加」で 1 のアカウントを追加（アプリの「役割」→ Instagram テスター に追加し、Instagram アプリの 設定 → ウェブサイトのアクセス許可 → テスターへの招待 で承認）
5. 権限に **instagram_business_basic / instagram_business_content_publish / instagram_business_manage_comments** を含めて「トークンを生成」
   （manage_comments は投票の選択肢コメントといいね数の集計に必要です。まめすけでは使っていないので追加が必要かもしれません）
6. GitHub のシークレット `IG_ACCESS_TOKEN` に登録
7. 作ったユーザー名をこのスレッドで教えてください（channel.json に入れます。違うアカウントのトークンでは投稿しない安全装置に使います）
8. 任意：トークンの自動更新用に `GH_PAT_SECRETS`（このリポジトリの Secrets に書き込める Fine-grained トークン）を登録。まめすけと同じ仕組みです
9. 任意：トークンが作れないとき用の ig-token ワークフローを使うなら、Variables に `IG_APP_ID` と `IG_REDIRECT_URI`、Secrets に `IG_APP_SECRET`

## 3. 費用について（有料ツールは使わない方針）

- YouTube Data API・Instagram API・cloudflared（動画の一時公開）はすべて無料です
- GitHub Actions は非公開リポジトリだと月2,000分まで無料。この仕組みは月およそ1,000分の見込みです（毎時のInstagram確認＋3時間ごとのYouTube）。足りなくなりそうなら確認の間隔を広げます
- 次の話の台本は Claude API（有料）を使わず、claude.ai のこのプロジェクトの中で Claude が書きます

## 4. 長尺動画の置き場所

100MB を超える長尺は、GitHub の Releases に置きます（1ファイル2GBまで）。
初回だけ Releases → 「Create a new release」でタグ名 `media` のリリースを作る。以後は Releases → 「media」→ Edit → ファイルをドラッグ → Update。youtube.json の `"video": "release:<ファイル名>"` で指定します。
