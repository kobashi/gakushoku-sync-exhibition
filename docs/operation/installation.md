# サーバの導入・更新・復旧

[統合版 v3.9.0-rc.13 の更新手順](../release-3.9.md) を優先する。以下は旧版向け。

## 対象を確認する

新規設置は [LANキットのセットアップ](../../lan-kit/README.md) に沿って、台1のLaunchAgent、各台の起動ページ、Chromeの権限を設定する。以下は統合版 v3.8.0 が動いている会場での漂光の差分更新に使う。

[三角測量版 a43e76f の更新ZIP](https://github.com/kobashi/gakushoku-sync-exhibition/raw/1ad33c8596c085a1a0ba80af4daf289a1fd84729/aquarium-triangulation.zip) は漂光と同期サーバのセット。クリスマス本体やキオスクの起動ファイルは含まれない。

## 更新する

1. 展示時間外に、現在の作品・視差・設定を記録する。漂光の視差を切り、クリスマスに切り替える。左端の台1で `~/sync-exhibition/` 全体を配信フォルダの外に日時付きで複製する。
2. ZIPを別フォルダに展開する。以下のコマンドの1行目で同期サーバを止め、`sync-server.py`、`aquarium.html`、`aquarium-control.html`、`AQUARIUM.md` と `head/` 一式を台1の同名の場所にコピーする。特に `head/zoom.js`、`yunet.onnx`、`ort/` を確認する。既存のJSON、ログ、boot.html、スケジュール、台2〜6のファイルを保持する。
3. 2行目で起動する。台1のログイン中の利用者で実行する。

```sh
launchctl unload ~/Library/LaunchAgents/com.kobashi.syncexhibition.plist
# この間に上記のファイルをコピーする
launchctl load ~/Library/LaunchAgents/com.kobashi.syncexhibition.plist
```

4. [時刻](http://192.168.211.4:8000/time) の now が再読み込みで進むことを確認。各リモコンと全6台のページを再読み込みする。漂光を選択し「視差あり」で「複数台で三角測量」が表示されるか確認する。
5. [検証票](../validation/checklist.md)で切替・カメラ停止・再起動を確認し、記録した運用状態へ戻す。

## 戻す

起動不能、両展示への切替不能などが起きたらサーバを停止する。障害時のフォルダを別名で保管し、更新前のバックアップを同じパスへ戻す。上の起動コマンドを実行し、時刻と全端末の再読み込み、両リモコンを確認する。バックアップ以降に変えた設定は記録から再適用する。
