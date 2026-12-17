# 展示用Chromeの外部ウォッチドッグ

対象は学食の専用iMac 6台、Catalina、Chrome 128。同期サーバの心拍を30秒間隔で調べる。通常の起動・終了は既存のスケジュールとAutomatorが担当する。最初は台2だけで試験し、復帰と時間外の停止を確認してから他の台へ展開する。

**注意**　再起動時は既存の起動スクリプトが展示アカウントのGoogle Chromeを終了する。作業中の別ウィンドウも閉じるため専用アカウントで使用する。保守や臨時休業では先に pause を実行する。Mac本体の電源や同期サーバは番犬から操作しない。

## 1　台1でサーバとモニタを更新する

配布ZIPを展開し、watchdog と2本の chrome-kiosk-v3 スクリプトがあるフォルダでターミナルを開く。ZIPのフォルダ構成を維持する。台1の配信フォルダの外に置く。

1. 台1で `bash watchdog/which-server.sh` を実行する。読取専用。判定結果のフォルダ名を使用する。旧ZIPとは混ぜず、新版を別の場所へ一式展開する。未登録の版は上書きせず、表示されたSHA-256とバイト数を共有する。
2. 展示時間外に `~/sync-exhibition/` を別の場所にバックアップする。選んだフォルダの **sync-server.py と control.html の2ファイルだけ** を台1の同名ファイルへコピーする。既存のJSON・ログ・boot.html・各展示のページを保持する。独自に変更した control.html は上書き前に差分を確認する。
3. 次の2行で更新した同期サーバを一度だけ再起動する。これは初回導入作業。通常の復旧中に番犬が実行することはない。

```sh
launchctl unload ~/Library/LaunchAgents/com.kobashi.syncexhibition.plist
launchctl load ~/Library/LaunchAgents/com.kobashi.syncexhibition.plist
```

4. クリスマス専用リモコンを開き直し、稼働状況モニタで心拍を確認する。既存の両展示が送る heartbeat をそのまま利用する。公式の v3.8.0 に漂光の開発版を導入する必要はない。

## 導入前の確認・guard.py が見つからないとき

第3版では、展開先の最上位で台1なら `bash watchdog/install.sh check 1`、台2なら `bash watchdog/install.sh check 2` と入力する。check は読み取り専用。番犬を設置する前でも台番号を付けると、起動スクリプトや台1の boot.html、稼働中のサーバが番犬対応かを確認できる。未導入なら最後に install が必要と表示し終了コード1を返す。

- 「展開先に不足」やZIP直下のファイルがない場合は、ZIPを新しい場所へ丸ごと展開する。
- 「インストール先に不足」は、そのログインユーザーへの設置が未完了。guard.py だけを手動でコピーせず、続いて表示される原因を解消して同じ台の install を実行する。
- watchdogEpoch がない場合、稼働中の同期サーバを確認する。ファイルを更新済みなら台1で同期サーバを再起動する。第2版でサーバ更新済みの場合、第3版でサーバを再度上書きする必要はない。
- 「Installed:」の表示後に再度 check し、LaunchAgent 登録済みと panel の番号を確認する。enabled は監視時間内、outside は時間外、disabled は保守中。heartbeatAgeSec=missing はブラウザの心拍未着を示す。

## 2　各台で個別に設置する

ZIPの内容を各台に展開し、同じく展開先の最上位で実行する。ログイン中の展示ユーザーで操作し、sudoは使わない。同期サーバの起動を先に確認する。

```sh
# 書式は install 台番号 開始 終了 曜日。次は台2、平日11時30分〜20時30分の例
bash watchdog/install.sh install 2 11:30 20:30 12345
bash watchdog/install.sh check
```

- **開始・終了は各台の実際の運用予定に合わせる。** 曜日は月曜1〜日曜7を連結する。毎日なら1234567。1日1区間、日付をまたぐ時間帯は非対応。平日9時25分起動の台1なら `install 1 09:25 20:30 12345`。他の台も自分の番号と時間を指定する。Macのスケジュールは書き換えない。
- 開始後は一度も心拍がない場合も監視対象になる。予定より早い開始時刻を指定するとChromeを早く起動する場合がある。終了前3分は新規の復旧を開始しない。祝日・臨時休業は自動判定しない。
- 本番URLは `http://192.168.211.4:8000/?panel=N&bezel=80`。台1では `~/sync-exhibition/boot.html` の遷移先も確認する。配布用の起動スクリプトを専用フォルダにコピーし、台2〜6はひな形のURLを台別に設定する。Automator内の設定は変更しない。
- 初回の再読み込み時にmacOSのオートメーション許可を求められる場合がある。立ち会い時に確認する。許可されない場合やChromeが既に閉じている場合も、心拍が戻らなければ再起動段階へ進む。
- check は現在の接続先・許可時間帯の判定・心拍経過秒数を確認する。常駐登録は `launchctl list com.kobashi.syncexhibition.watchdog` で確認する。定期実行型なので待機中のPIDは不要。

## 3　保守と解除

```sh
bash watchdog/install.sh pause
bash watchdog/install.sh check
# 保守終了時
bash watchdog/install.sh resume
# 登録を外す場合のみ
bash watchdog/install.sh uninstall
```

一時停止は各台で個別に実行する。すでに始まった操作は途中で取り消さない。次の監視周期に「保守中」を確認してから作業する。再設定時は同じ install コマンドで時間等を変更できる。再設置しても保守フラグと回数制限は残る。

- 本体・設定・履歴・停止ファイル disabled は `~/Library/Application Support/com.kobashi.syncexhibition.watchdog/` に置く。
- 登録先は `~/Library/LaunchAgents/com.kobashi.syncexhibition.watchdog.plist`。uninstall は登録とplistを外し、履歴とログを残す。旧サーバへ戻す場合は全台の監視を解除し、台1の2ファイルをバックアップから復元してサーバを再起動する。
- 記録は各台の `~/Library/Logs/syncexhibition-watchdog.log` と台1の `~/sync-exhibition/client.log`。サーバに届かなかった要求は台別ログで確認する。

## 4　復旧時の動作

1. 各台で GET /state を取得し、サーバ時刻と自台の heartbeatAt を比較する。起動・監視再開・サーバ再起動・展示切替後は正常に状態を取得できた時点から180秒の猶予を設ける。状態取得失敗、旧サーバ、時刻逆転、監視間隔90秒超では復旧を保留し、観測をやり直す。
2. 心拍が180秒以上途絶したら台番号×2秒待ち、状態、曜日、時間、保守フラグを再確認する。URLが一致する展示タブだけをAppleScriptで再読み込みする。
3. 要求後60秒以上経過しても心拍が戻らなければ同じ確認を経てキオスク起動スクリプトを実行する。再起動後は再度180秒待つ。監視間隔や待機分だけ実行は遅れる。
4. 直近1時間で再読み込み、Chrome再起動を各3回までに制限する。失敗も試行前に履歴へ記録し、上限時は抑制する。回数が枠から外れると再試行可能。復帰の判定は新しい心拍の受信。描画内容そのものは調べない。

## 5　現地試験

- [ ] 設置した台2の番号・曜日・時間・URLと稼働状況を確認。監視中に両展示を往復し、切替直後の復旧要求がないことを確認する。
- [ ] 台2で pause → 保守中を確認。展示用Chromeを閉じて4分待ち、自動で開かないことを確認。許可時間内に resume し、約3分後の再読み込み試行、さらに約1分以降のChrome再起動と心拍復帰を確認する。時刻とログを記録する。
- [ ] 台2で展示タブの再読み込み権限と、再読み込みだけで心拍が戻った場合にChromeが再起動しないことを確認。初回は操作員が立ち会う。
- [ ] 終了時刻後にChromeが立ち上がらないことと翌日の通常起動を確認する。台1に展開後は復旧中も他の台で /time が進むことを確認する。

## 共通APIの変更点

- sync-server.py の client_log_store は heartbeat 受信時だけ clients[台番号].heartbeatAt を更新する。at は従来どおりブラウザの各種ログ受信時刻。ctl_snapshot は watchdogEpoch（サーバ起動または最後の展示変更の時刻、ミリ秒）と watchdogs を追加する。短時間に元の展示へ戻っても切替を検出できる。
- 既存の POST /clientlog に type が external-watchdog の報告を追加。panel は1〜6、event は監視・保守・復旧等の状態、staleSeconds は途絶秒数（最大86400）、restarts は直近1時間の再起動試行数。external_watchdog_store はブラウザの at も heartbeatAt も変更しない。通常の状態はメモリのみ。復旧要求・失敗・抑制・復帰を記録する。
- control.html の稼働状況モニタは両展示中に参照できる。心拍途絶60秒超の停止疑いと外部監視の180秒判定は異なる。番犬自身の報告が120秒を超えて届かない場合は「報告途絶」。旧サーバでは従来の at を使う。
- 旧展示ページ・旧リモコンの通信形式、選択データ、/time は維持する。旧サーバには新しい監視を登録できない。サーバから任意のコマンドを実行するAPIは追加しない。認証のないHTTPなので信頼できる展示LANに限る。

## 判定結果と収録版

更新するのは台1のサーバと稼働状況モニタだけ。どの版でも既存の展示機能を保持する。サーバが更新済みと表示された場合、同じファイルを再コピーする必要はない。

| 判定結果 | 元の配布版 |
|---|---|
| server-v3.8.0 | 統合版v3.8.0、同じサーバを使うv3.7.0 |
| server-diagnostics | ベゼル・診断 |
| server-tracking | YuNet |
| server-angle-reef | 上下角補正、海底連結 |
| server-roi | モデル入力・検出範囲 |
| server-zoom | 自動ズーム |
| server-triangulation | 三角測量 |

判定はファイルのSHA-256を配布版と照合する。UTF-8のBOMとCRLF改行のみ吸収する。任意の独自変更を判定対象に含めない。
