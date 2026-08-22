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
```

- `*.raw.json` は Azure API の生レスポンスで、再処理・再検証用の正本です。
- `*.transcript.md` は話者分離 segment があれば speaker ID と開始時刻を使った通常の文字起こしです。

`--output-dir` を指定すると出力先を変更でき、存在しないディレクトリは作成されます。

```bash
python transcribe.py meeting.m4a --output-dir results
```

## 保存済み JSON の再処理

API を再度呼ばずに raw JSON から speaker mapping を export したり、編集済み map から実名付き Markdown を作れます。

```bash
python transcribe.py meeting.raw.json --export-speakers
python transcribe.py meeting.raw.json --speaker-map meeting.speakers.txt
```

この後処理は raw JSON と元の `*.transcript.md` を変更しません。長時間音声の後処理では `meeting.merged.json` を入力にします。

## よく使う基本オプション

| Option | 用途 | Default |
| --- | --- | --- |
| `--output-dir OUTPUT_DIR` | 出力先を指定する | 実行時のカレントディレクトリ |
| `--auto-split` | 25 MB 超の音声を明示的に分割して処理する | 無効 |
| `--target-size-mb TARGET_SIZE_MB` | 分割 chunk の目標サイズを指定する。`--auto-split` が必要 | `20` |
| `--split-only` | 分割と manifest 作成のみを行い、API 送信しない。`--auto-split` が必要 | 無効 |

`--auto-split` を 25 MB 以下の入力に指定しても分割せず、従来の単一ファイル経路を使います。`--split-only` も同時に指定した場合は API を呼ばずに終了します。

## 次の機能

- [話者分離と長時間音声](speaker-diarization-ja.md): chunk、speaker ID、mapping の流れ
- [話者照合・人物名判定の確認補助](speaker-matching-ja.md): local embedding による候補表示
- [インストールと Azure 設定](installation-ja.md): 初回設定
