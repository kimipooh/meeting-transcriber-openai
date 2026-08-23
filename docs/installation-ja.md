# インストールと Azure 設定

## 必要環境

- Python 3.11 以降
- `requests` と `python-dotenv`（`requirements.txt` から導入）
- Azure / Microsoft Foundry の利用環境、`gpt-4o-transcribe-diarize` のデプロイ、endpoint、API key、deployment 名
- `ffmpeg` と `ffprobe`（25 MB 超の `--auto-split` または speaker matching を使う場合のみ）

## Python 環境

```bash
python3.11 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

`.env` は `transcribe.py` の実体と同じディレクトリに置きます。symlink 経由で実行しても、symlink 先のスクリプトのディレクトリにある `.env` を読み込みます。

## Azure 認証情報

`.env` に次の3項目を設定します。実値を Git 管理しないでください。

```text
AZURE_FOUNDRY_ENDPOINT=
AZURE_FOUNDRY_API_KEY=
AZURE_FOUNDRY_DEPLOYMENT=
```

endpoint は `https://<resource-host>` の形式とし、パスやクエリを含めません。初めて Azure を設定する場合は、[Azure の初回セットアップ詳細](setup/azure-setup-ja.md)を参照してください。

既定では、この CLI は API key 認証で、`gpt-4o-transcribe-diarize`、`language=ja`、`response_format=diarized_json`、`chunking_strategy=auto` を送信します。`chunking_strategy=auto` は実 API で必要であることを確認済みです。`--model gpt-transcribe` では、話者分離固有のパラメータを使わない通常の JSON リクエストを送信し、`--language` は入力言語のヒントを選びます。

## 次へ

[基本的な使い方](basic-usage-ja.md)、[話者分離](speaker-diarization-ja.md)、または[話者照合](speaker-matching-ja.md)へ進んでください。
