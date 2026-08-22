# 会議音声文字起こしツール（OpenAI利用）

## 概要

Microsoft Azure / Microsoft Foundry 上にデプロイした `gpt-4o-transcribe-diarize` を利用し、日本語の会議音声を話者分離付きで文字起こしするPython CLIです。Microsoft Azure / Microsoft Foundryを使うことで、後払いが可能になります。Azure APIの応答をraw JSONとして保存し、話者IDとタイムスタンプを含むMarkdownを生成します。25MBを超える音声は、明示的に `--auto-split` を指定するとchunk化し、成功済みchunkを再利用しながら統合できます。話者IDと実名の対応は人が確認し、独立したspeaker mapを使って実名付きMarkdownを後処理で生成できます。

実環境では、モデルバージョン `2025-10-15`、デプロイ種別 `GlobalStandard`、`*.services.ai.azure.com` 形式のEndpointを使い、`diarized_json`、speaker情報、タイムスタンプの取得まで確認済みです。

## 設計方針

Azure APIから返った応答は、可能な限りそのまま `*.raw.json` に保存します。このraw JSONを一次的な機械処理結果と再処理用の正本とし、後処理では書き換えません。

通常の文字起こしMarkdown、speaker map、実名付きMarkdownはそれぞれ派生データとして分離します。話者名の割り当てはAPI呼び出しとは独立した後処理です。原音声とraw JSONから結果を再検証できることを重視し、API依存部分と人手を含む後処理を可能な限り分けています。

```text
音声
  ├─ 25MB以下 → Azure API → raw JSON → transcript.md
  └─ 25MB超 → ffmpeg分割 → chunkごとのAzure API → chunk raw JSON
                                                  ↓ manifestでresume
                                             merged JSON → transcript.md

raw JSON / merged JSON → speakers.txt → 人手で話者名を設定
                                      └─ transcript.named.md
```

API調査の根拠と技術判断は `docs/research/` に記録し、このREADMEは利用方法を中心に説明します。

## 必要環境

- Python 3.11以降
- `requests`
- `python-dotenv`

25MB超の音声に `--auto-split` を使う場合のみ、`ffmpeg` と `ffprobe` が必要です。25MB以下の通常処理では必要ありません。

## Azure側の前提

次のものを用意してください。

- Azure / Microsoft Foundryの利用環境
- `gpt-4o-transcribe-diarize` のデプロイ
- FoundryのEndpoint
- API key
- Deployment name

現行実装は、次のREST APIをAPI key認証で呼び出します。

```text
POST {endpoint}/openai/deployments/{deployment}/audio/transcriptions
?api-version=2025-04-01-preview
```

送信する主なmultipart/form-dataフィールドは次のとおりです。

```text
file=<audio file>
model=gpt-4o-transcribe-diarize
language=ja
response_format=diarized_json
chunking_strategy=auto
```

`chunking_strategy=auto` は実APIで必要であることを確認済みです。

## セットアップ

```bash
python3.11 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

`.env` は、実体の `transcribe.py` と同じディレクトリに置きます。symlinkから実行した場合も、symlink先のスクリプトがあるディレクトリの `.env` を読み込みます。

## `.env`

次の3項目を設定します。実値をGit管理しないでください。

```text
AZURE_FOUNDRY_ENDPOINT=
AZURE_FOUNDRY_API_KEY=
AZURE_FOUNDRY_DEPLOYMENT=
```

Endpointは `https://<resource-host>` 形式で指定し、パスやクエリは含めません。

Microsoft Azureを初めて設定する場合は、
[docs/setup/azure-setup-ja.md](docs/setup/azure-setup-ja.md)
を参照してください。

## 基本的な文字起こし

25MB以下の音声ファイルを指定します。

```bash
python transcribe.py meeting.m4a
```

## 25MBを超える長時間音声

Azure APIの1リクエストあたり25MB上限は引き続き適用されます。本ツールは大きな元音声をローカルで分割し、生成した各chunkを個別のリクエストとしてAPIへ送信することで処理します。API側の上限をなくすものではありません。

`--auto-split` を明示的に指定します。既定の目標サイズは1 chunkあたり20MB、絶対上限は25MBです。分割は実効bytes/secから求めた時間幅で行い、`ffmpeg -f segment -c copy` で再エンコードせずにchunkを保存します。

```bash
python transcribe.py meeting.m4a --auto-split
```

目標サイズを変える場合は `--auto-split` と一緒に指定します。

```bash
python transcribe.py meeting.m4a --auto-split --target-size-mb 18
```

API送信前に分割結果だけ確認するには `--split-only` を使います。このモードではHTTP送信しません。

```bash
python transcribe.py meeting.m4a --auto-split --split-only
```

25MB以下で `--auto-split` を指定した場合は、分割せず従来の単一ファイル経路を使います。`--split-only` も指定した場合は、分割不要を表示し、API送信せずに終了します。

### 長時間音声の出力

```text
meeting.manifest.json
meeting.chunks/
  meeting.c001.m4a
  meeting.c001.raw.json
  meeting.c002.m4a
  meeting.c002.raw.json
  ...
meeting.merged.json
meeting.transcript.md
```

manifestはsource/chunkのSHA-256、実測duration、offset、状態、試行回数、成果物パスを記録し、tmpファイルからの原子的置換で保存されます。同じコマンドを再実行すると、ハッシュと成果物を検証できた `done` chunkのみ再利用します。`in_progress` で中断したchunkは再送されるため、Azure側で処理済みだった場合はその1 chunk分が重複課金になる可能性があります。

chunk音声とchunk raw JSONは自動削除されません。`meeting.merged.json` はchunk raw JSONを変更せず、実測offsetによる絶対時刻と `c001-A`、`c002-A` のようなchunk単位speaker IDを持つ新しい派生物です。chunk間で同じ `A` が同一人物とは限りません。

### 実測コストの目安

2026年8月21日時点の実測では、約2時間7分32秒の会議音声を `gpt-4o-transcribe-diarize` で話者分離付き文字起こしした後、Azure Cost Analysisで累積約229円が確認されました。その前に実施したテストは約2分程度のため、この金額の大部分は長時間音声処理によるものと考えられますが、単一ジョブの厳密な確定料金ではありません。単純換算では約108円/音声時間となり、2026年8月21日時点では、粗い予算目安として1音声時間あたり約100〜110円程度と考えられます。実際の料金は、Azureの価格、為替、リージョン、deployment、モデル提供条件等によって変動するため、Azure PortalのCost Analysisで確認してください。

## 出力

デフォルトの出力先は、`transcribe.py` の配置場所ではなく、コマンドを実行した時点のカレントディレクトリです。

```text
meeting.raw.json
meeting.transcript.md
```

- `meeting.raw.json`: Azure APIの生レスポンス。後処理・再検証用の正本です。
- `meeting.transcript.md`: 話者分離セグメントがある場合に、Azureのspeaker IDと開始時刻を使う通常の文字起こしです。セグメントがない応答では、注記と取得できた本文を出力します。

例えば任意の場所から次のように実行すると、そのカレントディレクトリに `input.raw.json` と `input.transcript.md` が生成されます。

```bash
python /path/to/transcribe.py ~/Downloads/input.m4a
```

## 話者名を割り当てる

raw JSONからspeaker一覧の雛形を出力します。

```bash
python transcribe.py meeting.raw.json --export-speakers
```

生成された `meeting.speakers.txt` を、人がspeaker IDと人物の対応を確認して編集します。

```text
# Speaker mapping
A=Alice
B=Bob
```

編集済みspeaker mapを指定して、実名付きMarkdownを生成します。

```bash
python transcribe.py meeting.raw.json \
  --speaker-map meeting.speakers.txt
```

次のファイルが生成されます。

```text
meeting.transcript.named.md
```

この処理は `meeting.raw.json` と元の `meeting.transcript.md` を変更しません。speaker mapで名前が空のIDは、元のspeaker IDのまま出力されます。

## 出力先指定

`--output-dir` を指定すると、raw JSON、各Markdown、speaker mapの出力先としてそのディレクトリを優先します。存在しないディレクトリは作成されます。

```bash
python transcribe.py meeting.m4a --output-dir results
```

speaker map関連の処理でも同様に指定できます。

```bash
python transcribe.py meeting.raw.json \
  --export-speakers \
  --output-dir results
```

長時間音声では `meeting.merged.json` を入力にします。

```bash
python transcribe.py meeting.merged.json --export-speakers
```

speaker mapにはchunk範囲のコメントとnamespaced IDが出力されます。

```text
# c001 = 00:00:00 - 00:11:26
c001-A=Alice
c001-B=Bob
# c002 = 00:11:26 - 00:22:52
c002-A=Bob
c002-B=Alice
```

同一人物に同じ表示名を設定すると、named Markdown上では同じ実名として表示されます。この判定は自動ではなく、chunk音声を確認した人が行います。

```bash
python transcribe.py meeting.merged.json \
  --speaker-map meeting.speakers.txt
```

## ffmpegによるテスト音声作成

動作確認用に、音声の冒頭2分を切り出す例です。

```bash
ffmpeg -i meeting.m4a \
  -t 00:02:00 \
  -c copy \
  meeting-2min.m4a
```

これは手動切り出しの例です。本ツールは `--auto-split` 指定時に限り `ffmpeg` を自動実行しますが、再エンコードへの自動フォールバックは行いません。

## 制限・注意事項

- Azure APIの1ファイルあたりの上限は25MBです。CLIは送信前に各ファイルの25MB上限を検査します。
- 25MB超の入力は `--auto-split` 未指定ならAPIを呼ばずにエラーで停止します。
- 対応音声形式の独自検査や音声変換は行わず、指定されたファイルをAzure APIへ送信します。
- 話者名を自動で実名推定しません。speaker IDと人物の対応は人が音声と結果を確認してください。
- APIの文字起こしや話者分離には誤認識がありえます。重要な内容は原音声と照合してください。
- 再処理・監査に備えてraw JSONを保存することを推奨します。
- API keyと実値を含む `.env` はGit管理しないでください。
- `--export-speakers` と `--speaker-map` は同時に指定できません。

## 開発・テスト

変更を行った場合は、少なくとも以下を実行してください。

```bash
python3 -m unittest discover -s tests -v
git diff --check
```

開発上の規約（アーキテクチャ不変条件、エンコーディング規則、スコープの方針など）は `AGENTS.md` を参照してください。

## 秘密情報

実際のAzure認証情報をコミットしないでください。`AZURE_FOUNDRY_ENDPOINT` / `AZURE_FOUNDRY_API_KEY` / `AZURE_FOUNDRY_DEPLOYMENT` はローカルの `.env`（`.gitignore` で除外済み）にのみ設定し、`.env.example` をテンプレートとして使用してください。本CLIは認証情報の値をログや出力に含めません。

## 現在未実装

- 声紋やLLMによるchunk間speakerの自動同定
- overlapや無音境界を使った分割
- `ffmpeg`による自動再エンコード
- chunkの並列API送信
- LLMによる議事録や要約の自動生成
- GUI
- 話者の自動実名推定
- 複数ファイルの一括処理
- 失敗時の自動リトライ

これらは将来候補であり、現行CLIの機能ではありません。
