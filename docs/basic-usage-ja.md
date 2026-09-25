# 基本的な使い方

## 最も単純な文字起こし

設定済みの環境で音声ファイルを指定します。

```bash
python transcribe.py meeting.m4a
```

入力は Azure API が受け付ける音声ファイルです。通常の入力は 25 MB 以下である必要があります。25 MB を超える音声は [話者分離と長時間音声](speaker-diarization-ja.md)の `--auto-split` を使ってください。

## 出力

既定の出力先は `transcribe.py` の場所ではなく、コマンド実行時のカレントディレクトリです。

```text
meeting.raw.json
meeting.transcript.md
meeting.meta.json
```

- `*.raw.json` は Azure API の生レスポンスで、再処理・再検証用の正本です。
- `*.transcript.md` は話者分離 segment があれば speaker ID と開始時刻を使った通常の文字起こしです。
- `*.meta.json` は単一ファイル経路で生成され、入力、API設定、出力ファイル名を記録します。

`--output-dir` を指定すると出力先を変更でき、存在しないディレクトリは作成されます。

```bash
python transcribe.py meeting.m4a --output-dir results
```

## 保存済み JSON の再処理

API を再度呼ばずに、API の応答を保持する JSON 形式のファイルから話者対応表の雛形を出力したり、編集済みの対応表から実名付き Markdown 形式の文字起こしファイルを作成したりできます。

```bash
python transcribe.py meeting.raw.json --export-speakers
python transcribe.py meeting.raw.json --speaker-map meeting.speakers.txt
```

この後処理は API の応答を保持する JSON 形式のファイルと元の `*.transcript.md` を変更しません。長時間音声の後処理では `meeting.merged.json` を入力にします。

## よく使う基本オプション

| Option | 用途 | Default |
| --- | --- | --- |
| `--output-dir OUTPUT_DIR` | 出力先を指定する | 実行時のカレントディレクトリ |
| `--auto-split` | 25 MB 超、または話者分離モデルで1200秒超の音声を分割して処理する | 無効 |
| `--target-size-mb TARGET_SIZE_MB` | 分割 chunk の目標サイズを指定する。`--auto-split` が必要 | `20` |
| `--split-only` | 分割と manifest 作成のみを行い、API 送信しない。`--auto-split` が必要 | 無効 |
| `--language LANG` | 小文字2文字の ISO 639-1 入力言語コードを指定する | `ja` |
| `--model MODEL` | `gpt-4o-transcribe-diarize` または話者分離なし `gpt-transcribe` を選択する | `gpt-4o-transcribe-diarize` |

| モデル | 話者分離 | 主な用途 |
| --- | --- | --- |
| `gpt-4o-transcribe-diarize` | あり | 話者分離が必要な文字起こし。日本語を主な検証対象とし、英語も実音声で確認済み |
| `gpt-transcribe` | なし | 多言語の原言語文字起こし |

`gpt-4o-transcribe-diarize` では、25 MB 以下でも ffprobe 実測で1200秒を超える入力は `--auto-split` により分割します。計画するchunk長は最大1200秒、送信前の各chunkの実測上限は1500秒です。短い入力は従来の単一ファイル経路を使い、`--split-only` も指定すると API を呼ばずに終了します。`--auto-split` なしで25 MB以下の場合も単一ファイル経路を維持します。`gpt-transcribe` の時間上限は未確認であり、従来の計画上限1800秒を維持します。

`--language` は入力言語のヒントであり、出力言語を固定しません。`gpt-transcribe` には別の Azure deployment と `AZURE_FOUNDRY_TRANSCRIBE_DEPLOYMENT` の設定が必要で、話者分離には対応しません。

既定では prompt を使いません。`--prompt` / `--prompt-file` は任意の実験的な研究用機能であり、精度向上を保証しません。

## 次の機能

- [話者分離と長時間音声](speaker-diarization-ja.md): chunk、speaker ID、mapping の流れ
- [話者照合・人物名判定の確認補助](speaker-matching-ja.md): local embedding による候補表示
- [インストールと Azure 設定](installation-ja.md): 初回設定
