# 学食飾り棚の共同開発

統合版 v3.8.0 はクリスマス v3.5.1 とアクアリウム「漂光」第6版を含む。統合版、クリスマス、漂光の変更履歴は区別する。クリスマスのバージョンと既存のタグはMuse側の履歴として維持する。

[統合候補 v3.9.0-rc.22 の変更点と現地試験](docs/release-3.9.md)。共通の外部監視と管理画面はCodexが担当する。

## 担当と変更範囲

以下のパスは `lan-kit/` からの相対パス。

| 担当 | ブランチ | 対象 |
|---|---|---|
| Muse | `feature/christmas` | `index.html` のクリスマス展示・歩くイルミネーション・音響、`control.html` のクリスマス操作と診断表示 |
| Codex | `feature/aquarium` | `aquarium.html`、`aquarium-control.html`、`head/`、`AQUARIUM.md` |
| Codexが統合 | `main` に反映 | `sync-server.py`、`selector.html`、`remote.js`、`remote.css`、展示切替の連携、テストと運用手順 |

- `main` は両展示を配信できる統合版。各担当は作業ブランチで開発する。
- クリスマス用の診断項目やコマンドを追加するためにサーバの変更が必要なら、対象の関数、送受信する値、理由、旧クライアントへの影響を共有する。共通部分で競合が出た場合はCodexが両方の変更を確認して統合する。
- 現行版は従来のファイル配置を維持する。将来のディレクトリ移動は、サーバのパス、配布物、試写URLの移行と合わせてCodexが担当し、事前にMuseと共有する。

## 最新の統合版に追随する

Museは統合後に以下を実行する。先に作業中の変更を作業ブランチにコミットする。未取得のブランチは `git switch --track origin/feature/christmas` で作成できる。

```sh
git fetch origin
git switch feature/christmas
git merge --ff-only origin/feature/christmas
git merge origin/main
```

Codex側も `feature/aquarium` で同様に追随する。共有済みの履歴はmergeで維持する。分岐や競合があれば強制更新せず、双方のコミットと差分を確認する。共通部分の競合は対象ファイルとブランチのコミットIDをCodexに共有する。

テスト後、Museは `git push origin feature/christmas` で自分のブランチを更新する。統合を依頼するときは、コミットID、変更点、確認した動作、未検証の点を伝える。Codexは最新の `origin/main` を基準に変更を統合し、両展示を確認してからmainに反映する。

## 統合時に維持する動作

- 既存のキオスクと自動起動の入口は `/?panel=1&bezel=80` から `/?panel=6&bezel=80`。台番号は左から1〜6、ベゼルは片側の幅。同期には `/time` と絶対時刻を使う。
- GET `/control` は展示切替、GET `/control/christmas` と GET `/control/aquarium` は各展示の操作画面。開いただけで切り替えない。コマンドは POST `/control`、状態取得は GET `/state`。
- `index.html` の `pollCtl()` 内にある `d.content` の確認と再読み込み処理を保持する。漂光から戻るときは `aquarium.html` の `watchSelection()` が同じ役割を持つ。単独試写の `/aquarium.html` は切替に追随しない。
- `content.json` は展示選択、視差と漂光の設定を保存する。運用中のJSONとログは実機に残す。配布やGitへの追加は行わない。
- 漂光の視差なしではカメラを取得しない。映像や音声を保存・送信せず、センサーの共有は数値に限定する。
- 実機はChrome 128、Catalina。同期サーバはPython 2.7 / 3.xの標準ライブラリで動かせる構成を保つ。

## 確認手順

リポジトリのルートで次を実行する。

```sh
python3 -B -m unittest discover -s tests
git diff --check origin/main...HEAD
```

試写には運用データを含まないキットのコピーを使う。信頼できるLAN上で `python3 lan-kit/sync-server.py` を起動し、以下を確認する。

1. `/control` からクリスマス → 漂光 → クリスマスと切り替え、各台が元のURLのまま追随することを確認する。
2. クリスマスのシーン指定と自動復帰、インタラクティブ、メッセージ、シーケンサー、ダイス、拍手と低音の別表示を確認する。
3. 漂光の水色、速度、光の波、視差の切替を確認する。視差なしに戻した際のカメラ停止も確認する。
4. サーバを再起動し、選択と設定を確認する。実機では6台での境界、同期、負荷、カメラとマイクの許可を別途確認する。

[LANキット導入手順](lan-kit/README.md) と [漂光の実機調整](lan-kit/AQUARIUM.md) も参照。
