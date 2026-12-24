# 学食飾り棚・同期展示　設計と運用

[視差カメラとデバッグモードの使い方（図解・A4）](../lan-kit/aquarium-debug.pdf)

[開発版の検証手順とリリース前確認](validation/release-check.md) ／ [既存の検証版 rc.23 の導入](release-3.9.md)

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

[外部ウォッチドッグの設置と復旧試験](../watchdog/README.md)

正式版 v3.8.0、実機確認用の v3.9.0-rc.23、開発中の変更を区別してください。検証記録には対象版と条件を添えます。

配布キット内の資料は [LANキット](../lan-kit/README.md) と [漂光の詳細](../lan-kit/AQUARIUM.md)。この docs 一式は開発用リポジトリに置き、展示サーバへの設置は不要。
