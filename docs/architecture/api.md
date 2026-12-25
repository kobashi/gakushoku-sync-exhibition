# 同期サーバの通信仕様

対象は共通の展示切替と漂光。実装は [sync-server.py](../../lan-kit/sync-server.py) の handle_get、handle_post、ctl_command。操作はJSONオブジェクトを送る。時刻はUnixミリ秒、台番号は1〜6。以下の操作例は展示中の全台に影響する。

| メソッドとパス | 用途と主な値 |
|---|---|
| GET /time | now を返す |
| GET /state | content、camera、aquarium、aquariumDebug、previewPanel、clients、クリスマス関連状態を返す |
| GET /control、/control/christmas、/control/aquarium | 切替用と各作品用のHTML |
| POST /control | cmd と引数を受け、成功時は更新後の状態。形式・値・状態の不一致は400、保存失敗は500 |
| POST /aquarium-view | 観測を送信し now、eye、hint、waypoints、walk、leadCm を取得。本文上限6144バイト |
| GET /aquarium-debug | 診断を3秒間有効にし、faces、boxes、owner、eye、stats、multi を返す。リモコンは開いている間約250msごとに更新 |
| POST /aquarium-debug | 台ごとの描画・検出統計。本文上限512バイト。表示対象は直近約4秒 |
| POST /clientlog | 稼働報告と障害ログ。画像や生の顔枠をログに含めない |
| GET・POST /sense | クリスマスのセンサー集約。漂光の視点とは別系統 |

外部監視の追加更新では /state に watchdogEpoch、watchdogs と台別の heartbeatAt を追加する。POST /clientlog の external-watchdog は表示ページの心拍を更新しない。[更新内容と互換性](../../watchdog/README.md)を参照。

## 制御の例

各行が独立したリクエスト。プレビュー開始前に視差と診断を有効にする。

```jsonl
{"cmd":"exhibition.select","content":"aquarium"}
{"cmd":"aquarium.camera","enabled":true}
{"cmd":"aquarium.set","key":"fusion","value":"multi"}
{"cmd":"aquarium.set","key":"scan","value":"hd"}
{"cmd":"aquarium.set","key":"roi3","value":[0,100,384]}
{"cmd":"aquarium.set","key":"lens3","value":[60,0,0]}
{"cmd":"aquarium.preview","panel":3}
{"cmd":"aquarium.preview","panel":0}
```

- exhibition.select は christmas／aquarium を選ぶ。内部の content は christmas、aquarium、aquarium-camera の3値。camera は視差の記憶値で、実際のカメラ稼働は診断で確認する。
- fusion は multi／single、scan は fixed／auto／hd、detector は yunet／pico。spacing は450〜800mm。lens1〜6 は水平画角35〜95°、左右角±25°、高さ差±200mmの順。pitch1〜6 と pitchAll は±30°の整数。
- roi1〜6 と roiAll は上端%、下端%、処理幅px。上下差は25ポイント以上、幅は384・512・640。aquarium.reset は漂光設定を初期化。aquarium.wave は一度限りの光の波を予約する。

## 観測と応答

[view.js](../../lan-kit/head/view.js) が panel と face を送る。未検出は face が null。検出時の face は自台中心からの横位置、縦位置、補正済み顔幅。サーバが横位置に panel − 0.5 を足す。

- box は全画面に戻した中心X・Y、幅、高さの比率。通常は左右を反転して展示座標に合わせる。複数台推定時は時刻同期があれば stamp と原画の幅÷高さを表す aspect を加える。旧形式の face のみでも単眼推定可能。
- eye は共有横位置、縦位置、距離に応じた顔幅相当値、追従率。単位は[視差設計](../aquarium/parallax.md)を参照。
- hint は予測点の横位置、中心から下向きの変位、想定顔幅。全て画像幅を基準とし、縦変位は受信側で aspect 倍して0.5を足す。予測が失効すれば null。画像の送受信は行わない。

## 歩行時の視点追従（開発版）

POST /aquarium-view の応答に任意の walk を追加。左右・上下・奥行きの順で各要素は −1、0、1。右、下、鑑賞者側を正とし、0は通常追従。リクエストは従来どおり。旧端末は追加値を無視し、新端末は旧サーバの場合に通常追従する。クリスマス、起動設定、時刻同期、設定ファイルは変更しない。

One Euro 使用時、カメラごとに直近200〜520msの移動を比較し、現在の推定位置に近い観測のうち左右・上下は2台以上、距離は3台以上で方向が一致すると、その向きに限り追従を速める。逆方向の有効な観測がある場合や通信が途切れた場合は加速しない。描画の時定数を加速中だけ半減し、速度上限を各軸0.85 / 0.29 / 0.58から1.85 / 0.85 / 1.35 m/sへ変更する。

実機では同じ経路で静止、早歩き、停止、折り返し、接近、後退を確認。カメラ1台だけが捉える端部は通常速度に戻る。表示の遅れと実際の人物位置の推定誤差は別々に評価する。

### 予測による遅延補償

One Euro 使用中、上の歩行判定に加えて各カメラのカルマンフィルターで推定した速度の向きを確認する。カメラごとの距離推定の偏りが速度に混入しないよう、カメラと軸ごとに速度を求める。位置の平滑化には従来の One Euro を使用する。

応答の任意項目 leadCm は左右・上下・奥行きの順で、walk と同じ符号。直近280ms以内に同方向の速度がそろった軸のみ、最大120ms分の先行量を返す。位置・速度の記録を新たに保存することはない。旧サーバでは補償なし、旧ブラウザ側コードは追加項目を無視する。

端末では描画目標の変化量でも制限し、視差倍率適用後も左右15cm、上下・前後6cmを上限とする。受信済みの最新目標を超える予測は左右2cm、上下・前後1cm以内。これは補正目標の上限で、実際の人物位置に対する誤差の保証ではない。120msの同期バッファと探索用の160ms先の予測は変更しない。
