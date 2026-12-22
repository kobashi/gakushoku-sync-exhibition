# 学食飾り棚・同期展示　設計と運用

[視差カメラとデバッグモードの使い方（図解・A4全4ページ）](../lan-kit/aquarium-debug.pdf)
6台のiMacで運用する展示の資料。基準は [漂光 a43e76f](https://github.com/kobashi/gakushoku-sync-exhibition/commit/a43e76f)。正式な統合版 v3.8.0 に含まれる漂光は第6版。以下の三角測量、予測探索、校正は開発版の追加機能。

**現地で最初に使う資料**　[印刷用検証票 PDF・A4全3ページ](validation/field-kit.pdf) ／ [実機検証の手順](validation/checklist.md) ／ [結果記入票](validation/results.md)

| やりたいこと | 参照先 |
|---|---|
| 既存のサーバを更新し、必要に応じて元に戻す | [導入と復旧](operation/installation.md) |
| 展示を切り替え、カメラを停止する | [リモコン](operation/remote.md) |
| 視点と画面のつながりを調整する | [校正](operation/calibration.md)・[症状別の切り分け](operation/troubleshooting.md) |
| 6台の役割と通信を確認する | [構成](architecture/system.md)・[ネットワーク](architecture/network.md)・[API](architecture/api.md) |
| 表示や動きを変更する | [描画](aquarium/rendering.md)・[生物](aquarium/creatures.md)・[視差](aquarium/parallax.md) |
| 顔の検出から再捕捉までを調べる | [追跡](aquarium/tracking.md)・[三角測量](aquarium/triangulation.md) |
| 変更を引き継ぎ、統合する | [共同開発](development/workflow.md)・[変更履歴](development/changelog.md) |

[外部ウォッチドッグの設置・台2での復旧試験](../watchdog/README.md) は三角測量版への追加更新。

[統合版 v3.9.0-rc.14 の導入と確認](release-3.9.md)

## 検証状況

| 項目 | 開発環境 | 現場 |
|---|---|---|
| 外部監視 | 自動復旧、管理メニューの分岐と旧設定引継ぎを模擬検証 | 既存版で台1の監視表示と自動復旧の報告あり。新しいMac用画面は実機未検証 |
| 既存統合版 v3.8.0 | リリース済み | 統合版の起動・動作は現場から確認報告あり |
| 漂光の設定保存・画面境界・ズーム | 実装済み。自動テストで確認 | a43e76f は実機未検証 |
| 複数視線の統合・再捕捉・2点校正 | 実装済み。模擬検証済み | a43e76f は実機未検証 |
| 2mの位置誤差、複数人の交差、6台同時の長時間負荷 | 評価条件を用意 | 実機未検証 |

実装済みはコードの存在、模擬検証済みは合成観測やテスト画像による動作確認を示す。実機確認済みとする際は、対象版・試験ID・条件・結果を対応付ける。運用値は結果を確認してから更新する。

配布キット内の資料は [LANキット](../lan-kit/README.md) と [漂光の詳細](../lan-kit/AQUARIUM.md)。この docs 一式は開発用リポジトリに置き、展示サーバへの設置は不要。
