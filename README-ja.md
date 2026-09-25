# 会議音声文字起こしツール（OpenAI利用）

[English](README.md)

会議音声を文字起こしする Python CLI ツールです。API の応答を加工せず JSON 形式のファイルとして保存し、通常の文字起こし、話者対応表、実名付き文字起こしを、それぞれ別のファイルとして生成します。

本プロジェクトでは、Microsoft Azure / Microsoft Foundry の従量課金（Pay-As-You-Go）で利用できる OpenAI API を用いて検証しています。契約形態に応じて Azure の利用料金は月次請求となるため、前払いクレジット方式を必須とせず利用できる点を、大学等での運用上の利点として想定しています。

なお、Azure は本ツールで動作確認している提供環境の一つであり、音声文字起こしそのものに Azure が必須という意味ではありません。


## モデルを使い分ける理由

本ツールは、もともと日本語会議の話者分離付き文字起こしを目的として開発を始めました。その後、英語の会議や多言語インタビューなどにも利用範囲を広げる中で、話者分離だけでなく、原言語のまま安定して文字起こしすることも重要になりました。そのため現在は、用途に応じて `gpt-4o-transcribe-diarize` と `gpt-transcribe` を選択できる構成としています。

`gpt-4o-transcribe-diarize` は話者分離が必要な会議・インタビュー向けで、日本語を主な検証対象としており、英語についても実際の会議音声で動作を確認しています。一方、`gpt-transcribe` は話者分離を行いませんが、多言語音声を原言語のまま文字起こしすることを重視する場合に利用します。

すべての言語で同じ品質が得られるとは限らないため、研究利用では代表的な実音声を用いて事前に確認することを推奨します。

| モデル | 話者分離 | 主な用途 |
| --- | --- | --- |
| `gpt-4o-transcribe-diarize` | あり | 話者を区別した会議・インタビューの文字起こし |
| `gpt-transcribe` | なし | 多言語音声の原言語文字起こし |

`--language`（既定: `ja`）は入力音声の言語を API に伝えるための指定であり、出力言語を固定するものではありません。実装は小文字2文字の ISO 639-1 言語コードを受け付けます。`gpt-transcribe` で `--auto-detect-language` を指定すると、API requestに `language`、`languages`、`languages[]` のいずれも送信しません。`--prompt` または `--prompt-file` で補助情報を指定できますが、promptはあくまで補助であり、言語判定や文字起こし精度を保証しません。

## 主な機能

- 話者分離対応の既定 `gpt-4o-transcribe-diarize` と、話者分離なし `gpt-transcribe` の選択
- API の応答を加工せず JSON 形式のファイルとして保存し、Markdown 形式の文字起こしファイルを生成
- 25 MB を超える音声の明示的な chunk 分割・resume・統合
- 人手確認用の話者対応表と実名付き Markdown 形式の文字起こしファイルの生成
- ローカル embedding による chunk 間の話者照合の確認補助（任意依存）

## 必要環境

- Python 3.11 以降
- Azure / Microsoft Foundry の deployment、endpoint、API key
- `ffmpeg` / `ffprobe`（25 MB 超または話者分離モデルで1200秒超の `--auto-split`、あるいは話者照合を使う場合）

## Quick Start

```bash
python3.11 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

`.env` に接続情報を設定します。`AZURE_FOUNDRY_DEPLOYMENT` は既定の `gpt-4o-transcribe-diarize` 用として後方互換のため維持されています。`gpt-transcribe` を使う場合は、そのモデル用の別 deployment を用意し、`AZURE_FOUNDRY_TRANSCRIBE_DEPLOYMENT` に設定します。

```dotenv
AZURE_FOUNDRY_ENDPOINT=...
AZURE_FOUNDRY_API_KEY=...
AZURE_FOUNDRY_DEPLOYMENT=...
AZURE_FOUNDRY_TRANSCRIBE_DEPLOYMENT=...
```

```bash
python transcribe.py meeting.m4a
```

既定では実行時のカレントディレクトリに出力されます。話者分離なしで多言語の原言語文字起こしを行うには、別途 deployment した `gpt-transcribe` を指定します。下のタイ語コードはオプションの指定例です。

```bash
python transcribe.py meeting.m4a --language th --model gpt-transcribe
```

言語パラメータを送信せず `gpt-transcribe` の自動言語判定を使う場合は、次のように指定します。

```bash
python transcribe.py meeting.m4a \
  --model gpt-transcribe \
  --auto-detect-language \
  --prompt "文字起こしのための任意の補助情報"
```

2026年9月10日の実験では、Azure OpenAI `2025-04-01-preview` は `language=lo` と、検証した `languages[]=lo` の両方を拒否しました。自動判定では、ある音声をタイ語と誤認しました。Lao promptを加えるとラオ文字が生成されましたが、内容は意味をなさず、研究利用には不採用としました。別のベトナム語音声では、誤ったLao promptにもかかわらず自動判定が `vi` を返し、一貫性のあるベトナム語インタビューが出力されましたが、利用候補とするにはベトナム語を理解する研究者による原音声との照合が必要です。文字種だけでは文字起こしの成功を判定できません。詳細は[匿名化した言語判定実験記録](docs/experiments/transcription-language-detection-20260910.md)を参照してください。

話者分離結果から人手確認用の対応表を作るには、元の API 応答を保持する JSON 形式のファイル（長時間音声では統合済みの JSON 形式ファイル）を指定します。

```bash
python transcribe.py meeting.raw.json --export-speakers
```

chunk 間の候補照合には任意依存を追加し、統合済みの JSON 形式ファイルから実行します。

```bash
pip install -r requirements-speakers.txt
python transcribe.py meeting.merged.json --export-speakers --suggest-speaker-matches
```

## 出力ファイル

通常の音声処理では、次のファイルを既定の出力先に作成します。

- `*.raw.json`: API の応答を加工せず保存した JSON 形式のファイル。後処理や再検証の入力になります。
- `*.transcript.md`: 通常の Markdown 形式の文字起こしファイル。
- `*.meta.json`: 単一ファイル処理で、入力、API 設定、出力ファイル名を記録する JSON 形式のファイル。

`--auto-split` を使う長時間音声では、chunk ごとの API 応答を含む `*.chunks/`、処理履歴を記録する `*.manifest.json`、統合した `*.merged.json` も作成されます。元の API 応答や通常の文字起こしを上書きせず、対応表は `*.speakers.txt`、実名付きの結果は `*.transcript.named.md` として別に生成されます。

## 詳細ドキュメント

- [インストールと Azure 設定](docs/installation-ja.md)
- [基本的な使い方](docs/basic-usage-ja.md)
- [話者分離と長時間音声](docs/speaker-diarization-ja.md)
- [話者照合・人物名判定の確認補助](docs/speaker-matching-ja.md)
- [開発](docs/development-ja.md)
- [Azure の初回セットアップ詳細](docs/setup/azure-setup-ja.md)

## プライバシーとセキュリティ

API key、実値を含む `.env`、endpoint の実リソース名などの秘密情報・実運用情報を公開しないでください。公開リポジトリへ追加する前に、認証情報や実環境固有の値が含まれていないことを確認してください。音声や文字起こし結果には個人情報や研究上の機微情報が含まれる可能性があるため、保存・共有・公開範囲を適切に管理してください。

話者照合はローカルで音声サンプルの embedding を作成し、追加の外部話者認識 API へ音声を送信しません。重要な文字起こし・人物名対応は原音声と照合してください。

## Copyright

Copyright © 2026 Kimiya Kitani

## License

[LICENSE](LICENSE) を参照してください。
