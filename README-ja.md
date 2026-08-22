# 会議音声文字起こしツール（OpenAI利用）

[English](README.md)

Microsoft Azure / Microsoft Foundry 上の `gpt-4o-transcribe-diarize` を利用し、日本語会議音声を話者分離付きで文字起こしする Python CLI です。

Azure の従量課金（Pay-As-You-Go）を利用でき、利用量に応じた課金で運用できます。契約形態に応じて Azure の利用料金は月次請求となるため、前払いクレジット方式を必須とせず利用できます。

Azure API の応答は raw JSON として保存し、通常の文字起こし、speaker mapping、実名付き文字起こしを互いに上書きしない派生物として生成します。

## 主な機能

- Azure API による日本語音声の文字起こしと話者分離
- raw JSON と Markdown 文字起こしの保存
- 25 MB を超える音声の明示的な chunk 分割・resume・統合
- 人手確認用 speaker mapping と実名付き Markdown の生成
- ローカル embedding による chunk 間 speaker matching の確認補助（任意依存）

## 必要環境

- Python 3.11 以降
- Azure / Microsoft Foundry の `gpt-4o-transcribe-diarize` デプロイ、endpoint、API key
- `ffmpeg` / `ffprobe`（25 MB 超の `--auto-split` または speaker matching を使う場合）

## Quick Start

```bash
python3.11 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

`.env` に `AZURE_FOUNDRY_ENDPOINT`、`AZURE_FOUNDRY_API_KEY`、`AZURE_FOUNDRY_DEPLOYMENT` を設定し、音声を指定します。

```bash
python transcribe.py meeting.m4a
```

既定では実行時のカレントディレクトリに `meeting.raw.json` と `meeting.transcript.md` が作成されます。

話者分離結果から人手確認用の mapping を作るには、raw JSON（長時間音声では merged JSON）を指定します。

```bash
python transcribe.py meeting.raw.json --export-speakers
```

chunk 間の候補照合には任意依存を追加し、merged JSON から実行します。

```bash
pip install -r requirements-speakers.txt
python transcribe.py meeting.merged.json --export-speakers --suggest-speaker-matches
```

## 詳細ドキュメント

- [インストールと Azure 設定](docs/installation-ja.md)
- [基本的な使い方](docs/basic-usage-ja.md)
- [話者分離と長時間音声](docs/speaker-diarization-ja.md)
- [話者照合・人物名判定の確認補助](docs/speaker-matching-ja.md)
- [開発](docs/development-ja.md)
- [Azure の初回セットアップ詳細](docs/setup/azure-setup-ja.md)

## Privacy / Security

API key、実値を含む `.env`、endpoint の実リソース名を Git に commit しないでください。認証情報はローカルの `.env` のみに保存します。speaker matching はローカルで audio sample の embedding を作成し、追加の外部 speaker recognition API へ音声を送信しません。重要な文字起こし・人物名対応は原音声と照合してください。

## Copyright

Copyright © 2026 Kimiya Kitani

## License

[LICENSE](LICENSE) を参照してください。
