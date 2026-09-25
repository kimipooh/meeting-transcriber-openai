# 長時間音声対応（自動分割・chunk文字起こし・統合）設計書

- 対象リポジトリ: `meeting-transcriber-openai`
- 対象ブランチ想定: `feature/long-audio-chunking`
- 作成日: 2026-08-21
- ステータス: 実装済み（2026-08-22時点）
- 前提資料: `AGENTS.md`、`docs/research/azure-foundry-transcription-api-research.md`、`README-ja.md`、現行 `transcribe.py`

---

## 0. この文書の位置づけ

これは実装前に確定した設計記録である。2026-08-22時点の現行CLIは、25MB超の入力に `--auto-split` を指定すると、`ffmpeg` による分割、chunkごとの逐次送信、raw JSONを保った統合を行う。
本設計は「2時間程度の会議音声を、課金事故と話者誤統合を起こさずに処理できる基盤」を定義したものであり、実装済みの仕様と対応する。

本文書は次を含む。

1. 設計原則と優先順位
2. 主要論点ごとの複数案比較・採用案・不採用理由
3. 確定仕様（データ形式、CLI、処理フロー、エラー処理）
4. 今すぐ必要な機能と将来拡張の分離
5. Azure仕様上の未決事項

本文書に書かれていない仕様判断が実装上必要になった場合は、未決事項として扱う。

---

## 1. 設計原則（優先順位つき）

| # | 原則 | 設計上の含意 |
|---|---|---|
| 1 | 元音声・raw JSONを変更しない | 元音声は読み取り専用。chunk音声は派生物。Azureの各レスポンスはchunk単位でそのまま保存し、統合処理は別ファイルへ出力する |
| 2 | 途中失敗しても最初からAPI課金をやり直さない | 成功済みchunkの結果を永続化し、再実行時に再利用する状態管理が必須 |
| 3 | 既存の短時間CLI利用を壊さない | 25MB以下のファイルに対する現行の挙動・出力ファイル名・オプションを変更しない。ffmpegを常時必須にしない |
| 4 | speaker IDを誤って同一人物として統合しない | chunkをまたぐ話者の自動同定を行わない。chunk単位でIDを名前空間化する |
| 5 | 長時間会議でも再現可能な処理履歴を残す | 分割条件、chunk境界、各chunkの成否、offsetを機械可読な形で残す |
| 6 | 不必要な複雑化は避ける | 並列化、overlap分割、無音境界検出、自動リトライ、DB化は初期スコープに含めない |
| 7 | 将来の機能追加で現在のデータ形式を捨てずに済む | 統合結果は現行の `diarized_json` 互換構造を保ち、追加情報は新規キーで拡張する |

原則が競合する場合、番号の小さい方を優先する。

---

## 2. 主要論点の比較と決定

### 2.1 サイズ基準分割 vs 時間基準分割

| 案 | 内容 | 評価 |
|---|---|---|
| A | サイズ基準（バイト境界で機械的に分割） | 音声コンテナが破壊され再生・送信不能になる。論外 |
| B | サイズ基準（ffmpegの `-fs` で出力サイズ上限を指定） | `-fs` は上限到達時に出力を打ち切る挙動であり、segment muxerと組み合わせた場合の境界が不定。音声欠落のリスクがある |
| C | 時間基準（`ffmpeg -f segment -segment_time N`） | コンテナが正しく再構成される。境界時刻が明確でoffset計算が確実。サイズは間接制御になる |

**採用: C（時間基準分割）＋生成後の実サイズ検証**

理由:

- API制約はサイズ（25MB）だが、ffmpegにサイズを直接かつ安全に制御する手段がない。
- 時間で切れば各chunkの `offset_seconds` が確定し、原則5（再現可能な履歴）と絶対時刻統合が素直に実現できる。
- サイズ制約は「動的chunk長の算出（2.3）＋余裕を持ったtarget size（2.4）＋生成後の実サイズ検証」で満たす。
- 分割はAPI送信前に完了するため、サイズ検証に失敗しても**課金ゼロでやり直せる**。

不採用理由:

- A: 生成物が音声ファイルとして成立しない。
- B: 打ち切り位置が仕様として保証されず、音声欠落＝文字起こし欠落に直結する。原則1・5に反する。

### 2.2 `-c copy` vs 再エンコード

| 案 | 内容 | 評価 |
|---|---|---|
| A | `-c copy`（ストリームコピー） | 無劣化・高速。変換パラメータという新たな設計変数を持たない |
| B | 再エンコード（例: 16kHz mono, 低bitrate） | サイズが大幅に減りchunk数とAPI呼び出し回数が減る。ただし音質劣化が認識精度に与える影響が未検証 |
| C | `-c copy` を既定とし、失敗時に自動で再エンコードへフォールバック | 利便性は高いが、ユーザーの知らないうちに音質が変わる |

**採用: A（`-c copy` 固定）**

理由:

- 原則1に最も忠実。派生chunkは元音声のビット列をそのまま保持する。
- 音質劣化がないため、chunk化による認識精度低下要因を「境界での発話分断」だけに限定でき、問題切り分けが容易。
- 変換パラメータを記録・再現する必要がなく、原則5・6・7に有利。
- 音声のみのストリーム（AAC/MP3/Opus等）は実質すべてのパケットが同期点であり、時間分割の精度低下は小さい。

不採用理由:

- B: 認識精度への影響が未検証。bitrate・サンプリングレート・チャンネル数という設計変数が増え、初期スコープを膨らませる（原則6）。ただし将来 `--reencode` として明示オプション化する余地は残す。
- C: 暗黙の音質変更は原則1の精神に反し、結果の再現性を損なう。`-c copy` に失敗した場合は**自動フォールバックせずエラーで停止し、手動での事前変換を案内する**。

### 2.3 固定chunk長 vs bitrateからの動的chunk長

| 案 | 内容 | 評価 |
|---|---|---|
| A | 固定chunk長（例: 10分） | 単純。ただし実効bitrateにより破綻する。WAV（1411kbps）なら10分で約105MB、320kbps AACでも10分で約24MBとなり上限直前 |
| B | ffprobeの `format.bit_rate` から算出 | VBRや不正確なメタデータの影響を受ける |
| C | 実効byte/secから算出（`file_size_bytes / duration_seconds`） | コンテナオーバーヘッド込みで実測に基づく。最も外れにくい |

**採用: C（実効byte/secからの動的chunk長）＋上下限クランプ＋生成後の実サイズ検証**

算出式:

```text
bytes_per_second = source_size_bytes / source_duration_seconds
chunk_seconds    = floor(target_size_bytes / bytes_per_second)
chunk_seconds    = clamp(chunk_seconds, MIN_CHUNK_SECONDS=60, model_plan_max_seconds)
```

検証と再算出:

1. 分割後、全chunkの実サイズと ffprobe 実測時間を確認する。
2. `MAX_FILE_SIZE`（25MB）またはモデルのAPI時間上限を超えるchunkがあれば、目標サイズと計画chunk長を短くして**分割をやり直す**（この時点ではAPI未送信のため課金は発生しない）。
3. 再試行は最大3回。3回で収まらない場合はエラーで停止し、手動での事前変換を案内する。

理由:

- 実際の会議音声はスマートフォン録音、Zoom録画、ICレコーダー等でbitrateが大きく異なり、固定値では汎用性がない（原則6の「複雑化回避」よりも原則2の「課金事故回避」を優先する）。
- 実効byte/secはVBRでもファイル全体の平均として妥当な近似であり、局所的な偏りは2.4のマージンで吸収する。

不採用理由:

- A: WAVや高bitrate音源で確実に破綻する。破綻の検出がAPI送信時（＝課金発生後の可能性がある局面）になる。
- B: `format.bit_rate` はコンテナによって欠損・不正確な場合がある。実測値の方が堅い。ただし `duration` 取得のためにffprobeは使用する。

現在は `gpt-4o-transcribe-diarize` の計画上限を1200秒、実APIで確認した時間上限を1500秒とする。`gpt-transcribe` は時間上限が未確認であり、従来の `MAX_CHUNK_SECONDS=1800` による計画クランプを維持する。20MBを目標に元音声の実効byte/secから算出し、分割後の実サイズ・時間を検証する。

参考実測例として、約2時間7分・約87MBのM4Aでは、最大30分設定により5 chunkとなり、先頭4 chunkは約20.4〜20.6MBとなった。chunk数の削減により、chunk単位speaker IDの人手確認負担も軽減できる。

### 2.4 25MB直前まで使う vs 余裕を持ったtarget size

| 案 | 内容 | 評価 |
|---|---|---|
| A | 25MB直前（例: 24.5MB）を狙う | chunk数とAPI呼び出し回数が最小。ただし超過時のコストが極めて高い |
| B | 余裕を持ったtarget（20MB = 上限の80%） | chunk数が最大25%増える。超過リスクを実用上排除できる |

**採用: B（`TARGET_SIZE = 20MB`、`MAX_FILE_SIZE = 25MB` は検証用の絶対上限として維持）**

理由:

- VBRの局所的な密度差、chunkごとに複製されるコンテナヘッダ、multipart/form-dataのオーバーヘッドにより、平均bitrate由来の見積もりは常に上振れしうる。
- 25MB上限が「ファイル本体」に対するものか「リクエストボディ全体」に対するものかは未確認である（→ 5章）。20MBのマージンはこの不確実性を吸収する。
- 超過が発覚した場合の再分割はAPI送信前に完結するが、上限ぎりぎりの設計では「送信して413/400で失敗し、resume管理が汚れる」経路が生じうる。失敗コストの方がchunk数増より高い。
- chunk数が増えることによる主なコストはAPI呼び出し回数であり、課金はほぼ音声長に比例するため、総コスト増は限定的。

不採用理由:

- A: 節約できるのはリクエスト回数のみで、失敗時の損失（課金済みリクエストの無駄、resumeの複雑化）に見合わない。原則2に反する。

`--target-size-mb` オプションで上級者が調整可能とするが、既定値は20とする。

### 2.5 chunk音声を保存する vs 処理後削除する

| 案 | 内容 | 評価 |
|---|---|---|
| A | 保存する | 再分割不要でresumeが速い。失敗chunkの原因調査・境界の聞き直しが可能。ディスクを元音声とほぼ同量消費する |
| B | 送信後に即削除する | ディスク節約。ただしresume時に再分割が必要で、chunk境界の再現性検証ができない |
| C | 全chunk成功後に自動削除する | 中間状態は保護されるが、事後の監査ができない |

**採用: A（保存する。自動削除は行わない）**

保存先: `<output_dir>/<stem>.chunks/`

理由:

- 原則2・5に直接効く。resume時にchunk音声のsha256を照合することで、「manifestに記録された成功結果が、いま手元にあるchunk音声に対応するものか」を検証でき、誤った再利用を防げる（→ 2.9）。
- 話者mappingの人手作業では「c003の話者Aは誰か」を確認するためにchunk音声を実際に聴く必要が生じる。削除するとこの作業ができない。
- 2時間の会議音声でも数百MB規模であり、ローカル作業ディスクとして許容範囲。

不採用理由:

- B: resume時に再分割が必要になり、分割条件（target size、ffmpegバージョン）が変わると境界がずれ、manifestのoffsetと実体が不整合になる危険がある。原則2・5に反する。
- C: 「全chunk成功後」は最も監査需要が高い時点であり、そこで証跡を消すのは原則5に反する。

削除はユーザーがディレクトリごと手動で行う。将来 `--cleanup-chunks` を検討する（将来拡張）。

### 2.6 自動分割をデフォルトにする vs `--auto-split` で明示する

| 案 | 内容 | 評価 |
|---|---|---|
| A | 25MB超を検出したら自動で分割・送信する | 利用者は何も考えなくてよい |
| B | `--auto-split` 指定時のみ分割する。未指定時は現行どおりエラー | 明示的。既定挙動が変わらない |

**採用: B（`--auto-split` で明示）**

理由:

- **黙示の課金増を作らない。** 25MB超のファイルを誤って指定した場合、案Aでは10回前後のAPI呼び出しが自動的に発生する。現行は1回も呼ばずにエラーで止まる。この差は原則2・3の観点で重大。
- ffmpeg/ffprobeへの依存を `--auto-split` 指定時に限定でき、短時間利用者は現行どおり外部コマンドなしで使える（原則3）。
- `AGENTS.md` の Scope discipline は「ffmpegの自動実行」「長時間音声の自動分割」を明示的に別タスクとしている。既定ONはこの方針を暗黙に反転させる。

発見可能性の担保として、25MB超で停止する際のエラーメッセージに `--auto-split` を案内する。

```text
エラー: 入力ファイルが25MB上限を超えています (210,451,200 bytes)。
        長時間音声を分割して処理するには --auto-split を指定してください。
        （分割にはffmpeg / ffprobeが必要です）
```

不採用理由:

- A: 利便性と引き換えに、コストと外部依存が暗黙化する。原則2・3に反する。

現在は、話者分離モデルで入力が25MB以下でも ffprobe 実測が1200秒を超える場合、`--auto-split` により分割する。1200秒以下なら単一ファイル経路を使う。`gpt-transcribe` は従来どおりサイズだけで判定する。

### 2.7 manifestを最小構成にする vs resume可能な状態管理を持たせる

| 案 | 内容 | 評価 |
|---|---|---|
| A | 最小構成（chunk一覧とoffsetのみ） | 単純。ただし成否が記録されないためresumeも二重送信防止も実現できない |
| B | resume可能な状態管理（chunkごとの状態・成果物パス・ハッシュ） | 必須要件を満たす。単一JSONファイルで完結 |
| C | 外部DB／ジョブキュー | 過剰。原則6に反する |

**採用: B（単一JSONによるresume可能な状態管理）**

理由:

- 必須要件である「一部失敗からのresume」「二重API送信防止」は、成否の永続化なしには原理的に実現できない。原則2を満たすには案Aは不十分。
- 一方で、単一JSONファイル＋原子的書き込み（一時ファイル → `os.replace`）で十分であり、外部依存を増やさない（原則6）。
- manifestは原則5の「再現可能な処理履歴」そのものを兼ねる。

不採用理由:

- A: 必須要件を満たさない。
- C: 単一ユーザーのローカルCLIに対して過剰。将来スコープ（DB化）へ送る。

**manifestに秘密情報を含めない。** endpoint、deployment名、API keyは記録しない（`AGENTS.md` Security）。記録するAPI情報はモデル名・api-version・言語・response_formatなど公開可能な項目のみとする。

### 2.8 chunkごとのspeaker IDを独立保持する vs 自動統合する

| 案 | 内容 | 評価 |
|---|---|---|
| A | chunk単位で名前空間化（`c001-A`, `c002-A`） | 誤統合が原理的に起きない。人手mappingで統合できる |
| B | 出現順で自動リナンバリング（chunk1のA→A、chunk2のA→C…） | 誤統合はしないが、IDが機械的に増え、元のchunk内ラベルとの対応が読み取れない |
| C | 同一ラベルを同一話者とみなして自動統合 | 実装は最も簡単。**ただし高確率で誤りである** |

**採用: A（chunk単位のnamespacing）**

形式: `<chunk_id>-<original_speaker_label>`（例: `c001-A`、`c012-B`）

理由:

- diarizationはchunkごとに独立して実行されるため、chunk1の `A` とchunk2の `A` の間に意味的な対応関係は保証されない。原則4は本設計の中でも特に強い制約であり、案Cは明確に違反する。
- 名前空間つきIDは「どのchunkの、どのラベルか」を人が即座に読み取れる。話者確認のためにそのchunk音声を聴く運用（2.5）と直結する。
- 統合は**人手のspeaker mappingで自然に達成される**。同一人物に同じ表示名を割り当てれば、named Markdown上では1人として表示される。namespacingと人手mappingが単一の仕組みで両立する。

```text
# Speaker mapping
# c001 = 00:00:00 - 00:11:26
c001-A=神谷
c001-B=南山
# c002 = 00:11:26 - 00:22:52
c002-A=南山
c002-B=神谷
```

- 将来、声紋照合による自動同定を追加する際も、chunk単位の原ラベルが保存されているため既存データを捨てずに済む（原則7）。案Cはこの情報を破壊する。

不採用理由:

- B: 誤統合はしないが、`c001-A` に相当する情報が失われ、chunk音声を聴いて確認する運用と噛み合わない。可読性でAに劣る。
- C: 原則4に正面から違反する。話者の取り違えは議事録の信頼性を致命的に損ない、かつ後から検出しにくい。

区切り文字は `-` とする。speaker mapのパーサは `=` で分割するため衝突しない。既存の単一ファイル経路では**namespacingを行わない**（現行の `A` / `B` のまま。原則3）。

### 2.9 成功済みchunkを自動再利用する vs 常に再実行する

| 案 | 内容 | 評価 |
|---|---|---|
| A | manifestが `done` なら無条件に再利用 | 高速だが、chunk音声が作り直された場合に古い結果を誤って使う |
| B | `done` かつ検証を通った場合のみ再利用 | 必須要件を満たしつつ誤再利用も防げる |
| C | 常に再実行 | 単純だが、原則2に真っ向から反する |

**採用: B（検証つき自動再利用）**

再利用の条件（すべて満たす場合のみ）:

1. manifestの当該chunkが `status == "done"`
2. `raw_json_path` のファイルが存在し、JSONとして解析できる
3. `audio_path` のファイルが存在し、sha256が manifest の `audio_sha256` と一致する
4. manifestの `source.sha256` が現在の入力ファイルのsha256と一致する

いずれかを満たさない場合はそのchunkを `pending` に戻し、再送信する。

理由:

- 2時間の会議で8割処理済みの状態から失敗した場合、案Cは8割分を再課金する。原則2に反する。
- 条件3・4により「元音声を差し替えたのにmanifestが残っている」「target sizeを変えて再分割した」といった状況で古い結果が混入することを防げる。
- 全チェックはローカルのハッシュ計算のみで、外部通信も課金も発生しない。

不採用理由:

- A: 誤再利用は「間違った文字起こしが正しい顔をして統合される」最悪の失敗モードを生む。検証コストは小さいので省く理由がない。
- C: 原則2に反する。

**強制再実行の手段**: 該当chunkの raw JSON を削除して再実行すれば条件2で弾かれて再送される。専用CLIオプション（`--redo-chunks`）は将来拡張とし、初期実装では提供しない（原則6）。

### 2.10 【追加論点】chunk境界での発話分断の扱い

論点リストには挙がっていないが、設計上避けて通れないため決定を明記する。

`-c copy` の時間分割は発話の途中で音声を切る。音声データ自体の欠落や重複はないが、境界にまたがる発話は2つのchunkに分かれて認識される。

| 案 | 内容 | 評価 |
|---|---|---|
| A | 単純時間分割。境界位置を成果物に明示する | 単純・無欠落。境界の不自然さは人が確認できる |
| B | overlap（数秒重複）を持たせ、統合時に重複テキストを除去 | 重複テキストの同定が難問。除去失敗＝内容の欠落または重複 |
| C | 無音区間（`silencedetect`）を境界に選ぶ | 自然な境界になるが、無音がない場合の扱い・サイズ制約との両立で複雑化する |

**採用: A**

- merged JSONに `chunk_boundaries` を記録し、Markdownには境界コメントを出力する。

```markdown
<!-- chunk boundary: c001 -> c002 @ 00:11:26 -->
```

- 人が原音声で該当時刻を確認できることを担保とする。B・Cは将来拡張（原則6）。

不採用理由:

- B: 重複除去が誤ると内容の欠落・重複を招き、原則1（データを壊さない）の精神に反する。無音でない箇所での重複判定は本質的に不安定。
- C: サイズ制約と無音位置の両立ロジックが必要で、初期スコープに対して複雑すぎる。

### 2.11 【追加論点】失敗時の継続 vs 停止、自動リトライの有無

| 案 | 内容 | 評価 |
|---|---|---|
| A | chunk失敗時は即座に全体を停止。成功分はmanifestに保存 | 単純。resumeがあるので再実行で継続できる |
| B | 失敗chunkを飛ばして最後まで送信し、末尾で報告 | 429や設定ミスの場合、全chunk分の無駄な呼び出しが発生しうる |
| C | 指数バックオフによる自動リトライを実装 | 429耐性は上がるが、実装と設定項目が増える |

**採用: A（fail-fast、自動リトライなし）**

理由:

- 401/403/404のような設定起因のエラーは全chunkで再現するため、継続は無駄な待ち時間にしかならない。
- 429/5xx/ネットワークエラーは時間をおいた再実行が正しい対処であり、resume（2.9）がその再実行を安価にしている。自動リトライは「あると便利」だが必須ではない。
- `README-ja.md` の「現在未実装: 失敗時の自動リトライ」および `AGENTS.md` のScope disciplineと整合する（原則6）。

不採用理由:

- B: 設定ミス時の無駄な課金・待ち時間が大きい。原則2に反する。
- C: 将来拡張とする。バックオフ係数・最大試行回数という設定項目が増え、初期スコープを膨らませる。

---

## 3. 確定仕様

### 3.1 出力ファイル構成

```text
<output_dir>/
├── <stem>.manifest.json              状態管理・処理履歴（原子的更新）
├── <stem>.manifest.lock              実行中のみ存在する多重起動防止ロック
├── <stem>.chunks/
│   ├── <stem>.c001<ext>              chunk音声（-c copy、元音声と同一コンテナ）
│   ├── <stem>.c001.raw.json          chunk単位のAzure生レスポンス（不変）
│   ├── <stem>.c002<ext>
│   ├── <stem>.c002.raw.json
│   └── ...
├── <stem>.merged.json                統合結果（絶対時刻・namespaced speaker）
├── <stem>.transcript.md              統合Markdown（既存名を踏襲）
├── <stem>.speakers.txt               --export-speakers の出力
└── <stem>.transcript.named.md        --speaker-map の出力
```

- chunk raw JSON は**生成後に一切変更しない**（原則1）。
- `<stem>.raw.json` という名前は「Azureの単一生レスポンス」を意味するため、統合結果には**使わない**。統合結果は `<stem>.merged.json` とする。
- 25MB以下の入力（分割なし）では、現行どおり `<stem>.raw.json` と `<stem>.transcript.md` のみを出力する（原則3）。

### 3.2 manifest スキーマ

```json
{
  "schema_version": 1,
  "tool": "transcribe.py",
  "created_at": "2026-08-21T15:06:00+09:00",
  "updated_at": "2026-08-21T15:42:11+09:00",
  "source": {
    "name": "meeting.m4a",
    "size_bytes": 210451200,
    "sha256": "…",
    "duration_seconds": 7200.0
  },
  "split": {
    "mode": "time",
    "codec": "copy",
    "target_size_bytes": 20971520,
    "max_size_bytes": 26214400,
    "chunk_seconds": 686,
    "attempt": 1,
    "chunk_dir": "meeting.chunks"
  },
  "api": {
    "model": "gpt-4o-transcribe-diarize",
    "api_version": "2025-04-01-preview",
    "language": "<CLIで指定した実際の言語コード>",
    "response_format": "diarized_json",
    "chunking_strategy": "auto"
  },
  "chunks": [
    {
      "index": 1,
      "id": "c001",
      "speaker_namespace": "c001",
      "audio_path": "meeting.chunks/meeting.c001.m4a",
      "audio_sha256": "…",
      "audio_size_bytes": 19501234,
      "offset_seconds": 0.0,
      "duration_seconds": 686.016,
      "status": "done",
      "raw_json_path": "meeting.chunks/meeting.c001.raw.json",
      "started_at": "2026-08-21T15:07:02+09:00",
      "completed_at": "2026-08-21T15:09:44+09:00",
      "attempts": 1,
      "error": null
    }
  ]
}
```

- `status`: `pending` | `in_progress` | `done` | `failed`
- `api.language` には CLI の `--language` で指定した実際の言語コードを格納する。
- `api.model` には選択したモデルを格納する。使用するdeployment（環境変数名・実値とも）はmodelから一意に導出できるため、manifestには一切保存しない。`gpt-transcribe` では `response_format` は `json` で、`chunking_strategy` キーを含めない。
- パスは manifest が置かれたディレクトリからの**相対パス**とする（output_dirごと移動しても壊れないため）。
- `error` には HTTPステータスとマスク済みメッセージのみを入れる。API keyとendpointは既存の `redact()` で必ずマスクする。
- **endpoint、deployment名、API keyは記録しない。**
- 書き込みは常に `<name>.tmp` へ書いてから `os.replace()` で置換する（中断時の破損防止）。

### 3.3 merged JSON スキーマ

現行の `diarized_json` 構造を維持し、追加情報は新規キーで拡張する（原則7）。既存の `find_segments()` / `speaker_ids()` / `markdown_from_response()` がそのまま動作する形とする。

```json
{
  "text": "chunk順に連結した全文",
  "task": "transcribe",
  "duration": 7200.0,
  "segments": [
    {
      "type": "transcript.text.segment",
      "text": "すいませんあのすいません神谷さんい",
      "speaker": "c001-A",
      "start": 5.556,
      "end": 9.656,
      "id": "c001-seg_0",
      "chunk_index": 1,
      "chunk_id": "c001",
      "chunk_speaker": "A",
      "chunk_start": 5.556,
      "chunk_end": 9.656
    }
  ],
  "usage": {
    "type": "aggregated",
    "total_tokens": 51234,
    "per_chunk": [ { "chunk_id": "c001", "usage": { "…元のusageをそのまま…" } } ]
  },
  "merge": {
    "schema_version": 1,
    "generated_at": "2026-08-21T15:42:11+09:00",
    "source_name": "meeting.m4a",
    "manifest": "meeting.manifest.json",
    "chunk_count": 11,
    "speaker_namespacing": true,
    "chunk_boundaries": [
      { "from": "c001", "to": "c002", "at_seconds": 686.016 }
    ]
  }
}
```

統合アルゴリズム（決定的）:

1. manifestを読み、全chunkが `done` であることを確認する。1つでも `done` でなければ統合しない。
2. `offset_seconds` は先頭を `0.0` とし、以降は**ffprobeで実測した各chunkの `duration_seconds` の累積**とする（`-segment_time` の指定値ではなく実測値を使う）。
3. 各chunkの raw JSON から、現行の `find_segments()` と同じ防御的ロジックでsegment配列を取得する。segmentが取得できないchunkは失敗扱いにせず、`text` のみを統合対象とし、`merge.chunks_without_segments` に記録する。
4. 各segmentについて `start = offset + 元start`、`end = offset + 元end`、`speaker = f"{chunk_id}-{元speaker}"`、`id = f"{chunk_id}-{元id}"` とする。元の値は `chunk_*` キーに保持する。
5. segmentsは `start` の昇順で**安定ソート**する（chunk順・chunk内順を保持する）。
6. `text` は各chunkの `text` を chunk順に改行1つで連結する。
7. `duration` は manifest の `source.duration_seconds` を使う。
8. `usage` は per-chunk の値をそのまま保持し、`total_tokens` のみ合算する（未知のフィールド構造を決め打ちしない）。

### 3.4 Markdown出力

現行の `markdown_from_response()` を再利用し、chunk境界コメントのみ追加する。

```markdown
# Transcript

Source: meeting.m4a

## 00:00:05 c001-A

すいませんあのすいません神谷さんい

<!-- chunk boundary: c001 -> c002 @ 00:11:26 -->

## 00:11:31 c002-B

…
```

- 見出しの時刻は**元音声上の絶対時刻**。
- `--speaker-map` 指定時は `c001-A` が実名に置換される。同一人物に同じ表示名を割り当てれば結果として統合される。

### 3.5 speakers.txt 出力

`--export-speakers` は merged JSON からnamespaced IDを出現順に列挙する。chunkの時間範囲をコメントとして添える（`#` 行は既存パーサが無視するため互換）。

```text
# Speaker mapping
# c001 = 00:00:00 - 00:11:26
c001-A=
c001-B=
# c002 = 00:11:26 - 00:22:52
c002-A=
c002-B=
```

README には「同一人物には同じ名前を書けば1人として表示される」旨を明記する。

### 3.6 CLI仕様

追加オプション:

| オプション | 既定値 | 説明 |
|---|---|---|
| `--auto-split` | 無効 | 25MB超、または話者分離モデルで1200秒超の音声をffmpegで分割して処理する。ffmpeg/ffprobeが必要 |
| `--target-size-mb N` | `20` | 分割時の1chunkの目標サイズ（MB）。`--auto-split` 指定時のみ有効 |
| `--split-only` | 無効 | 分割とmanifest生成のみ行い、APIへ送信しない。chunk数とコスト見積もりの事前確認用。`--auto-split` 指定時のみ有効 |

- `--resume` は**設けない**。manifestが存在すれば常に自動的に継続する（原則2）。
- 既存オプション（`--output-dir`、`--export-speakers`、`--speaker-map`）の意味は変更しない。
- `--export-speakers` / `--speaker-map` は `<stem>.merged.json` も入力として受け付ける。

`--split-only` は必須要件そのものではないが、実装は分岐1つで済み、「API送信前にchunk数と分割結果を確認できる」ことが原則2に直接寄与するため初期スコープに含める。

### 3.7 処理フロー

```text
[1] 引数解析・設定読み込み
     └ --auto-split なし かつ 25MB超 → エラー（--auto-split を案内）して終了
     └ --auto-split あり かつ 25MB以下・話者分離モデルで1200秒以下 → 単一ファイル経路（manifestなし）

[2] --auto-split あり かつ 25MB超、または話者分離モデルで1200秒超
     ├ ffmpeg / ffprobe の存在確認（なければエラー）
     ├ <stem>.manifest.lock を O_EXCL で作成
     │   └ 既に存在 → エラー「別プロセスが処理中の可能性があります。…」で終了
     ├ manifest 読み込み（なければ新規作成へ）
     │
     ├─[分割フェーズ] manifest が無い、または source.sha256 が不一致
     │   ├ ffprobe で duration / size を取得
     │   ├ chunk_seconds を算出（2.3）
     │   ├ ffmpeg -f segment -c copy で分割
     │   ├ 全chunkの実サイズ検証 → 25MB超があれば target を 0.8 倍して再分割（最大3回）
     │   ├ 各chunkを ffprobe して duration 実測 → offset を累積算出
     │   └ manifest を新規生成（全chunk status=pending）
     │
     ├ --split-only なら ここで終了（chunk数・合計時間・出力先を表示）
     │
     ├─[送信フェーズ] chunkを index 昇順に逐次処理
     │   ├ 再利用判定（2.9）を通れば skip
     │   ├ status=in_progress を manifest に書き込み（原子的）
     │   ├ Azure API へ POST（既存 transcribe() のPOST部分を再利用）
     │   ├ 成功 → raw JSON をそのまま保存 → status=done
     │   └ 失敗 → status=failed, error 記録 → 全体を停止（原則: fail-fast）
     │
     ├─[統合フェーズ] 全chunkが done の場合のみ
     │   ├ <stem>.merged.json を生成（3.3）
     │   └ <stem>.transcript.md を生成（3.4）
     │
     └ lock を削除（例外時も必ず削除する）
```

### 3.8 二重API送信防止

3層で担保する。

1. **プロセス間**: `<stem>.manifest.lock` を `O_CREAT|O_EXCL` で作成。存在する場合はエラーで停止し、「別プロセスが処理中でなければこのファイルを削除してください: <path>」と案内する。ロックファイルにはPIDと開始時刻を記録する。正常終了・例外・シグナルのいずれでも `finally` で削除する。
2. **プロセス内**: chunkは逐次処理とし、並列送信を行わない（並列化は将来拡張）。
3. **実行間**: 2.9の検証つき再利用により、成功済みchunkを再送しない。

**限界の明示**: `in_progress` のまま異常終了した場合、Azure側では課金が確定していてローカルに結果が残っていない可能性がある。この1 chunk分の重複課金は原理的に防げない。設計上は `in_progress` を `pending` と同等に扱って再送する（結果が無ければ処理を進められないため）。この制約はREADMEに明記する。

### 3.9 エラー処理

現行の `TranscriptionError` と `raise_for_http_error()` を維持し、以下を追加する。

| 条件 | 挙動 |
|---|---|
| `--auto-split` なしで25MB超 | 現行のエラー文言に `--auto-split` の案内を追加 |
| ffmpeg / ffprobe が見つからない | エラー。インストール方法を案内 |
| ffprobe が duration を取得できない | エラー。手動分割を案内 |
| ffmpeg 分割が非ゼロ終了 | エラー。stderr末尾を表示し、`-c copy` 非対応の可能性と手動での事前変換を案内 |
| 3回再分割しても25MB超のchunkが残る | エラー。手動での事前変換を案内 |
| ロックファイルが存在する | エラー。ロックファイルのパスと削除手順を案内 |
| manifest が壊れている（JSON解析不可） | エラー。**自動削除はせず**、ユーザーに削除または退避を案内（原則1） |
| chunkのAPI送信が失敗 | manifestに記録して全体停止。成功済みchunk数と再実行方法を表示 |
| 一部chunkでsegmentsが取得できない | 失敗扱いにせず統合を続行。Markdownとmerged JSONに注記 |

すべてのエラーメッセージで、既存 `redact()` によりAPI keyとendpointをマスクする。

### 3.10 既存コードへの変更点（最小差分）

`transcribe.py` の単一ファイル構成を維持する（`AGENTS.md`「既存構造を維持」）。

| 箇所 | 変更内容 |
|---|---|
| `raw_json_stem()` | `.raw.json` に加えて `.merged.json` も接尾辞として除去する |
| `validate_input()` | `allow_oversize: bool = False` 引数を追加。`--auto-split` 時は25MB超でも通す。エラー文言に `--auto-split` 案内を追加 |
| `transcribe()` | POST・エラー処理・レスポンス解析の部分を `post_transcription(path, config) -> tuple[bytes, Any]` として抽出。既存 `transcribe()` のシグネチャと戻り値は変更しない |
| `parse_args()` | `--auto-split` / `--target-size-mb` / `--split-only` を追加。既存の相互排他グループは変更しない |
| `main()` | `--auto-split` 経路への分岐を追加 |
| 新規関数群 | `probe_duration()`, `plan_chunks()`, `split_audio()`, `load_manifest()`, `save_manifest()`, `acquire_lock()`, `merge_chunk_results()`, `write_merged_markdown()` 等 |

`markdown_from_response()`、`find_segments()`、`speaker_ids()`、`load_speaker_map()`、`write_named_markdown()` は**変更しない**。merged JSONを現行スキーマ互換に設計したのはこのためである。

### 3.11 ffmpeg / ffprobe コマンド

分割:

```bash
ffmpeg -hide_banner -nostdin -loglevel error \
  -i "<source>" \
  -f segment -segment_time <chunk_seconds> \
  -reset_timestamps 1 \
  -c copy \
  "<chunk_dir>/<stem>.c%03d<ext>"
```

duration取得:

```bash
ffprobe -v error -show_entries format=duration -of default=noprint_wrappers=1:nokey=1 "<path>"
```

- `subprocess.run()` にリストで渡し、`shell=True` を使わない。
- 実行したコマンド（引数リスト）を manifest の `split.command` に記録する（原則5）。パスは相対化する。
- chunk番号は1始まりとするため、ffmpegの `%03d`（0始まり）出力を**生成後にリネーム**するか、`-segment_start_number 1` を指定する。実装は `-segment_start_number 1` を第一候補とし、対応しない場合はリネームで対応する。

---

## 4. 今すぐ必要な機能と将来拡張

### 4.1 今回の実装スコープ（必須）

1. 25MB超音声の安全な分割（時間基準・`-c copy`・動的chunk長・target 20MB・実サイズ検証）
2. chunk音声の保存（`<stem>.chunks/`）
3. chunkごとの逐次API送信と raw JSON 保存（不変）
4. manifestによる状態管理（chunk状態、offset、ハッシュ、処理履歴）
5. 一部失敗からのresume（検証つき自動再利用）
6. 二重API送信防止（ロック・逐次処理・再利用判定）
7. 元音声上の絶対時刻への統合（`<stem>.merged.json`）
8. speaker IDのchunk単位namespacing（`c001-A`）
9. 統合Markdown（`<stem>.transcript.md`、chunk境界コメント付き）
10. 人手speaker mapping（`--export-speakers` / `--speaker-map` の merged JSON 対応）
11. `--auto-split` / `--target-size-mb` / `--split-only` のCLI追加
12. ffmpeg / ffprobe の存在確認とエラー案内
13. `README.md` / `README-ja.md` / `AGENTS.md` の更新
14. ユニットテストおよびffmpeg合成音声による分割テスト（実API呼び出しなし）

### 4.2 将来拡張（今回は実装しない）

| 項目 | 今回の設計での受け皿 |
|---|---|
| speaker声紋による自動同一人物判定 | chunk単位の原ラベル（`chunk_speaker`）とchunk音声を保存済み。merged JSONに `speaker_identity` キーを追加するだけで拡張可能 |
| LLMによる話者推定 | 同上。`speakers.txt` を自動生成する形で追加できる |
| 議事録・要約生成 | merged JSON / named Markdown を入力とする別コマンドとして追加 |
| 並列API処理 | manifestのchunk状態が既に独立しているため、逐次ループを並列化するだけで対応可能。ロック方式の見直しが必要 |
| 自動リトライ・バックオフ | `attempts` フィールドを既にmanifestに用意 |
| overlap分割・無音境界分割 | `split.mode` フィールドで方式を識別可能にしてある |
| 再エンコード（`--reencode`） | `split.codec` フィールドで識別可能にしてある |
| `--redo-chunks N,M` による強制再送 | 当面は raw JSON の削除で代替 |
| `--cleanup-chunks` | 手動削除で代替 |
| GUI / クラウドストレージ連携 / DB化 | manifestがそのまま状態モデルになる |
| chunk跨ぎの文の再結合 | `chunk_boundaries` を記録済み |

将来拡張のために**今回追加するフィールド**は、`schema_version`、`split.mode`、`split.codec`、`chunks[].attempts`、`segments[].chunk_*`、`merge.chunk_boundaries` である。いずれも記録コストはゼロに近く、データ形式の作り直しを防ぐ（原則7）。

---

## 5. 未決事項（Azure / Microsoft仕様上、断定できない項目）

実装時に断定してはならない。実APIでの確認が必要な項目として明示的に残す。

| # | 未決事項 | 今回の暫定対応 | 確認方法 |
|---|---|---|---|
| 1 | 25MB上限が「ファイル本体」か「リクエストボディ全体」か | target 20MBのマージンで吸収 | 上限付近のファイルで実測 |
| 2 | `gpt-4o-transcribe-diarize` の音声長上限は実APIのHTTP 400で1500秒と確認済み。`gpt-transcribe` の時間上限は未確認 | 話者分離モデルは1200秒で計画し、分割後に1500秒以下を検証。`gpt-transcribe` の計画上限は従来どおり1800秒 | `gpt-transcribe` の時間上限は別途実APIで確認 |
| 3 | `chunking_strategy=auto` のサーバー側挙動と、それがspeakerラベル付与に与える影響 | パラメータは現行のまま変更しない（`AGENTS.md` の指示） | 長めのchunkでラベルの一貫性を確認 |
| 4 | speakerラベルの値域（`A`〜`Z` を超えた場合、既知話者名の指定機構の有無） | 文字列としてそのまま扱い、決め打ちしない | 5名以上が参加する音声で確認 |
| 5 | レート制限（RPM / TPM）と429の発生条件 | 逐次送信で緩和。429時はfail-fastしてresumeに委ねる | 連続送信時のレスポンスヘッダを確認 |
| 6 | 同一音声を再送した場合の課金挙動（重複課金の有無） | 重複課金が発生する前提で設計 | 課金明細で確認 |
| 7 | レスポンスの `duration` の信頼性（実測との差） | ffprobe実測値を優先し、`duration` は参考値として扱う | chunkごとに両者を比較 |
| 8 | `-c copy` 分割時のエンコーダディレイ（AAC priming）に起因する時刻誤差の大きさ | 誤差は数十ms程度と想定し、議事録用途では許容とする。ffprobe実測の累積で誤差の蓄積を抑える | 既知の時刻の音声で実測 |
| 9 | GitHub Issue `azure-rest-api-specs#38741`（segmentsが返らない事象）の現況 | segmentsが無いchunkも失敗扱いにせず統合を続行する防御的実装 | 各chunkのraw JSONで確認 |

未決事項1・2は chunk 長の決定に直結する。実測で確定した場合は本設計書と `docs/research/` を更新する。

---

## 6. 検証計画（実APIを呼ばない範囲）

1. **ユニットテスト**
   - `chunk_seconds` 算出（WAV相当の高bitrate、低bitrate、上下限クランプ）
   - offset累積計算（実測durationからの絶対時刻算出）
   - speaker namespacing（`A` → `c001-A`）
   - merged JSON生成（chunk 2件分のfixture raw JSONから期待どおりのsegmentsが得られる）
   - segmentsが無いchunkが混じった場合の統合
   - manifestの原子的書き込み・再読み込み
   - 再利用判定（sha256不一致、raw JSON欠損、source変更の各ケースで再送になること）
   - ロックの取得・解放・二重取得時のエラー
   - `raw_json_stem()` が `.merged.json` を正しく処理すること
   - 既存テスト（`tests/test_output_paths.py`, `tests/test_speaker_mapping.py`）が変更なしで通ること
2. **ffmpeg統合テスト（API不要）**
   - `ffmpeg -f lavfi -i "sine=frequency=440:duration=600"` で合成音声を生成し、実際に分割・ffprobe実測・offset算出まで通す
   - ffmpeg未インストール環境ではskipする
3. **実API検証**
   - `AGENTS.md` の規定どおり、ユーザーの明示指示がある場合のみ実施する
   - 最初は10〜15分程度の音声で2〜3 chunkに分割し、5章の未決事項1・2・3・4・7を確認する
   - 意図的な中断（Ctrl-C）からのresume動作を確認する

---

## 7. ドキュメント更新項目

- `README.md` / `README-ja.md`
  - `--auto-split` / `--target-size-mb` / `--split-only` の説明
  - 長時間音声の出力ファイル構成
  - chunk単位speaker IDと人手統合の手順（同名を書けば統合される旨）
  - resumeの挙動と、`in_progress` 中断時に1 chunk分の重複課金がありうる旨
  - 長時間音声の自動分割とchunk結果の統合を利用手順として記載し、声紋自動同定・並列処理・自動リトライは提供しない機能として残す
- `AGENTS.md`
  - Scope discipline から「長時間音声の自動分割」「chunk結果・chunk間speakerの統合」「ffmpegの自動実行」を実装済みへ移す
  - Data preservation に「chunk raw JSONを変更しない」「manifestは処理履歴であり、成果物を上書きしない」を追加
  - データフロー図を長時間経路を含む形に更新
- `docs/research/azure-foundry-transcription-api-research.md`
  - 実API検証後に5章の未決事項の結果を追記する（実リソース名・endpointは記録しない）

すべての `.md` はUTF-8 BOM付き（先頭3バイト `EF BB BF`）で保存する。
