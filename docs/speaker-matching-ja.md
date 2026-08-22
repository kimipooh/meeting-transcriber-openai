# 話者照合・人物名判定の確認補助

## 位置づけ

speaker matching は、長時間音声の chunk 間で別 ID になった speaker について、ローカル audio embedding の類似度から確認候補を出す補助機能です。本人性を保証したり、人物名を自動推定したりする機能ではありません。最終判断が重要な用途では必ず人が原音声を確認してください。

## 任意依存

この機能は SpeechBrain ECAPA-TDNN を使って CPU 上で embedding を作成します。通常の文字起こしには不要です。`ffmpeg` / `ffprobe` と、speaker 用の追加依存を導入してください。

```bash
pip install -r requirements-speakers.txt
```

`requirements-speakers.txt` は speaker matching 専用の optional dependency をまとめたファイルです。audio sample はローカルで処理され、追加の外部 speaker recognition API には送信されません。モデル取得など SpeechBrain 自身の動作に必要な通信は実行環境の依存に従います。

## 利用フロー

1. `*.merged.json` から speaker mapping を export し、候補も追記します。

   ```bash
   python transcribe.py input.merged.json \
     --export-speakers \
     --suggest-speaker-matches
   ```

2. `input.speakers.txt` を開き、音声で確実に分かる speaker だけに人物名を入力します。
3. 人が入力した名前付き speaker を reference として、未確定 speaker を評価します。

   ```bash
   python transcribe.py input.merged.json \
     --annotate-speaker-matches input.speakers.txt
   ```

4. `# speaker-auto:`、名前候補の `# speaker-match:`、peer candidate の `# speaker-match:` を確認します。
5. 必要に応じて人が名前を修正・確定してから、`--speaker-map` で named transcript を生成します。

`--suggest-speaker-matches` は `--export-speakers` と一緒にのみ使えます。両 matching モードは `.merged.json` と同じ場所の manifest、および chunk 音声を必要とします。

### しきい値を調整して試す

speaker matching の既定値は、auto threshold が `0.75`、suggestion threshold が `0.60`、auto margin が `0.10` です。通常はこれらを明示する必要はありませんが、設定値を確認しながら実行したい場合は、既定値を明示できます。

```bash
python transcribe.py input.merged.json \
  --annotate-speaker-matches input.speakers.txt \
  --speaker-auto-threshold 0.75 \
  --speaker-suggest-threshold 0.60 \
  --speaker-auto-margin 0.10
```

auto assignment をより慎重にするには、auto threshold を高くします。自動記入される件数は減り、より高い similarity の候補だけが対象になります。その結果、未判定に残る speaker が増える可能性があります。

```bash
python transcribe.py input.merged.json \
  --annotate-speaker-matches input.speakers.txt \
  --speaker-auto-threshold 0.80 \
  --speaker-suggest-threshold 0.60 \
  --speaker-auto-margin 0.10
```

auto threshold はそのままにして margin を大きくすると、1位と2位の候補の差がより明確な場合だけ auto assignment されます。similarity が高くても候補間の差が小さい場合は、自動確定しにくくなります。

```bash
python transcribe.py input.merged.json \
  --annotate-speaker-matches input.speakers.txt \
  --speaker-auto-threshold 0.75 \
  --speaker-suggest-threshold 0.60 \
  --speaker-auto-margin 0.15
```

人間確認用の候補を広めに表示するには、suggestion threshold を下げます。その分、弱い候補も表示される可能性があります。suggestion threshold は auto threshold 未満でなければなりません。

```bash
python transcribe.py input.merged.json \
  --annotate-speaker-matches input.speakers.txt \
  --speaker-auto-threshold 0.75 \
  --speaker-suggest-threshold 0.55 \
  --speaker-auto-margin 0.10
```

しきい値を下げると候補や auto assignment は増えますが、誤判定のリスクも上がります。auto threshold や margin を高くすると、安全側で未判定に残る speaker が増えます。similarity は本人性の確率そのものではありません。既定値は実データで初期校正した値であり、あらゆる会議・録音環境で普遍的に最適とは限りません。通常はまず既定値のまま使い、値を変更する場合は正解が分かっているデータで比較してから採用してください。詳しくは[制限事項](#制限事項)も参照してください。

## scoring と auto assignment

reference は、人物名が人手で入力され、embedding を作成できた speaker だけです。`# speaker-auto:` が直前にある auto-assigned の名前は次回の reference に再利用されません。これにより、未確認の結果が連鎖して伝播するのを防ぎます。

candidate と同一 chunk の reference は比較しません。人物名ごとに reference との cosine similarity を並べ、上位2件の平均を score にします。reference が1件だけなら、その similarity が score です。記録する reference ID は、その人物名の単一 similarity が最も高い reference です。

既定値は次のとおりです。

```text
Auto assignment threshold: 0.75
Suggestion threshold:      0.60
Auto margin:               0.10
```

auto assignment は similarity だけでは行いません。最上位 name の score と2位 name の score の差も必要です。name が1つしかない場合、2位 score は `-1.0` として扱われます。

```text
best score >= auto threshold
AND
best score - second score >= auto margin
```

条件を満たすと、空欄の mapping に名前を記入し、その直前に `# speaker-auto:` を残します。auto 条件を満たさず best score が suggestion threshold 以上なら、名前は空欄のまま `# speaker-match:` を残します。auto にならなかった candidate は、別 chunk の空欄 candidate に対する peer suggestion を追加で受けることがあります。名前候補と peer 候補は併記され得ます。

auto-assigned の名前を人手確認済みに昇格するには、直前の `# speaker-auto:` 行を削除し、必要なら名前を編集してから再実行します。

## 比較用 sample

各 speaker について、4秒以上の segment は単独 sample として使います。4秒未満の segment は同一 chunk・同一 speaker の範囲内だけで集め、合計6秒以上になると1 sample にします。十分な長さにならない余りは使いません。

sample は最大3件、合計最大20秒です。短い区間を結合するときは各時間範囲を個別に抽出してから連結するため、その間にある別話者の音声を混入させません。chunk 音声がない、sample を作れない、抽出・embedding に失敗した speaker は無理に人物判定しません。

## CLI option reference

| Option | Purpose | Default |
| --- | --- | --- |
| `--export-speakers` | raw JSON から speaker map の雛形を出力する | 無効 |
| `--speaker-map SPEAKER_MAP` | speaker map を読み込み、実名付き Markdown を出力する | なし |
| `--suggest-speaker-matches` | map 雛形の出力後に matching 候補を追記する。`--export-speakers` が必要 | 無効 |
| `--annotate-speaker-matches ANNOTATE_SPEAKER_MATCHES` | 既存 speaker map に matching 候補を追記する | なし |
| `--speaker-auto-threshold SPEAKER_AUTO_THRESHOLD` | auto 記入の score threshold。matching モードと併用する | `0.75` |
| `--speaker-suggest-threshold SPEAKER_SUGGEST_THRESHOLD` | 名前・peer 候補表示の score threshold。matching モードと併用する | `0.60` |
| `--speaker-auto-margin SPEAKER_AUTO_MARGIN` | auto 記入に必要な1位と2位の score 差。matching モードと併用する | `0.10` |

`--export-speakers`、`--speaker-map`、`--annotate-speaker-matches` は相互排他です。threshold と margin を明示指定する場合は matching モードが必要です。suggestion threshold は auto threshold 未満でなければならず、margin は `0.0`〜`1.0` です。

## 制限事項

- 非常に短い発話や相槌は embedding 化できない、または信頼できる比較ができない場合があります。
- diarization により細分化された speaker は自動人物判定できない場合があります。
- threshold は現在の評価データに基づく初期校正値であり、すべての会議・録音環境に保証される普遍的な定数ではありません。
- マイク、部屋、参加人数、話者構成が異なれば結果も変わり得ます。
- 自動判定できないことはエラーではなく、安全側で未判定に残す設計です。
- similarity は本人性を保証する確率ではありません。

通常の文字起こしに呼ばれない `evaluate_speaker_matching.py` は、同じ sample 選択と embedding 抽出を再利用する offline の研究・校正用ユーティリティです。出力先は `--cache`、`--json`、`--csv` で明示指定します。

次は[話者分離と長時間音声](speaker-diarization-ja.md)または[基本的な使い方](basic-usage-ja.md)を参照してください。
