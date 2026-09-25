# 話者分離と長時間音声

## 話者分離とは

話者分離は、文字起こしの各 segment に Azure が返した speaker ID を付ける機能です。これは誰が誰であるかを実名で判定する機能ではありません。人物名を付けるには speaker mapping を人が確認し、必要に応じて [話者照合](speaker-matching-ja.md)を確認補助として使います。

短い「はい」「うん」などの相槌は、話者 ID が細分化されたり、話者照合に十分な音響情報を持たなかったりする場合があります。

## speaker mapping

単一ファイル処理で保存された API の応答を保持する JSON 形式のファイルから、対応表の雛形を出力します。

```bash
python transcribe.py meeting.raw.json --export-speakers
```

人が確認して `meeting.speakers.txt` を編集し、別の実名付き Markdown 形式の文字起こしファイルを生成します。

```bash
python transcribe.py meeting.raw.json --speaker-map meeting.speakers.txt
```

`*.raw.json` と元の `*.transcript.md` は変更されず、`*.transcript.named.md` が生成されます。名前が空の ID は speaker ID のまま出力されます。

## 長時間音声

Azure API の1リクエストあたり 25 MB 上限は残ります。`--auto-split` を明示すると、ローカルで chunk を作り、各 chunk を逐次送信して統合します。

```bash
python transcribe.py meeting.m4a --auto-split
```

既定の目標は 20 MB/chunk、サイズの絶対上限は 25 MB です。話者分離モデルでは25 MB以下でも1200秒超の入力を `--auto-split` で分割します。`ffmpeg -f segment -c copy` による計画上限は1200秒で、送信前に実サイズと ffprobe 実測時間（上限1500秒）を確認します。自動再エンコードはしません。`--target-size-mb 18` でサイズ目標を変更でき、`--split-only` は API 送信せず分割・manifest 作成のみを行います。未完了chunkが1500秒を超える既存manifestは送信前に停止するため、新しい `--output-dir` で再実行して既存結果を保全してください。

```text
meeting.manifest.json
meeting.chunks/meeting.c001.m4a
meeting.chunks/meeting.c001.raw.json
meeting.merged.json
meeting.transcript.md
```

manifest は hash、offset、状態、試行履歴、および実際の `--language` 値と `--model` 値を保持し、検証済みの完了 chunk は再実行時に再利用されます。resume 時に指定言語またはモデルと manifest の設定が異なる場合はエラーで停止するため、同じ設定で再実行するか別の出力先を指定してください。chunk 音声と chunk ごとの API 応答を保存する JSON 形式のファイルは自動削除されません。中断時に `in_progress` だった chunk は再送されるため、最大1 chunkが重複課金される可能性があります。

### 実測コストの目安

2026年8月21日時点の実測では、約2時間7分32秒の会議音声を話者分離付きで文字起こしした後、Azure Cost Analysis で累積約229円が確認されました。事前の短時間テストは約2分であり大部分は長時間処理によると考えられますが、単一ジョブの厳密な料金ではありません。単純換算では約108円/音声時間、同日時点の概算では1音声時間あたり約100〜110円です。実際の料金は Azure の価格、為替、リージョン、deployment、モデル提供条件、課金条件で変動するため、Azure Portal の Cost Analysis で確認してください。

## chunk と speaker ID

統合した `*.merged.json` では speaker ID を chunk 単位で名前空間化します。たとえば `c001-A` は「chunk `c001` 内で Azure が `A` と返した speaker」を意味します。同じ人物でも chunk をまたぐと別 ID になり、別 chunk の同じ `A` が同じ人物であるとも限りません。

長時間音声では merged JSON から map を export します。

```bash
python transcribe.py meeting.merged.json --export-speakers
```

次に人手確認で名前を記入するか、[話者照合・人物名判定の確認補助](speaker-matching-ja.md)へ進んでください。

## 追加の制限

対応音声形式の独自検査や音声変換は行わず、指定されたファイルを Azure API に送信します。25 MB 超の入力で `--auto-split` を指定しない場合、API を呼ばずに停止します。overlap や無音境界による分割、再エンコードへの自動フォールバック、chunk の並列送信、自動 retry、chunk の自動削除は現行機能ではありません。
