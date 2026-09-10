# AGENTS.md

## Project purpose

このプロジェクトは、Microsoft Azure / Microsoft Foundry上の `gpt-4o-transcribe-diarize` を利用し、日本語会議音声を話者分離付きで文字起こしするPython CLIです。Azureの生レスポンスを保持し、通常の文字起こし、speaker mapping、実名付き文字起こしを相互に上書きしない派生物として生成します。

## Source of truth

仕様判断では、次の優先順位を守ってください。

1. 現在の実装とテスト
2. Microsoft公式仕様
3. `docs/research/` の調査記録・技術判断
4. README

推測を現行仕様として記述または実装してはいけません。確認済みの実API挙動は実装判断の根拠として扱い、調査記録へ残してください。API仕様を変更する場合は、Microsoft公式資料を改めて確認し、実装・テスト・調査記録との関係を明確にしてください。`docs/research/` はAPI調査根拠、READMEは利用者向け手順、このファイルは開発上の不変条件を担います。

`docs/research/api-info.pdf` は実環境情報を含む非公開資料です。必要な確認だけに使用し、その値をREADME、コード、テスト、Issue、コミットメッセージなどへ転記しないでください。

## Preserve existing architecture

- 既存コードを全面的に再設計せず、必要な箇所だけを変更してください。
- 既存機能を削除したり、CLI互換性を理由なく壊したりしないでください。
- API呼び出しと、raw JSONを入力にした後処理の分離を維持してください。
- 変更範囲外のファイルを整理・改名・整形しないでください。

## Data preservation

次を変更不可の設計原則として扱ってください。

- 入力音声を変更しない。
- Azure APIの応答を保存した `*.raw.json` を後処理で変更しない。
- chunkごとのAzure API応答を保存した `*.cNNN.raw.json` を統合処理で変更しない。
- `*.manifest.json` は分割条件、ハッシュ、offset、chunk状態の処理履歴であり、raw JSONやMarkdownの代わりにしない。
- 統合結果はchunk raw JSONとは別の `*.merged.json` とし、chunk raw JSONを上書きしない。
- 元の `*.transcript.md` をspeaker mappingなどの後処理で上書きしない。
- speaker mappingは独立した `*.speakers.txt` とする。
- 実名付き文字起こしは派生ファイル `*.transcript.named.md` とする。
- 再生成時もraw JSON、元Markdown、speaker mapping、named Markdownの役割を混同しない。

```text
音声 ─┬→ Azure API → raw JSON → transcript.md
      └→ ffmpeg分割 → chunk音声 → Azure API → chunk raw JSON
                    └→ manifest → merged JSON → transcript.md

raw JSON / merged JSON → speakers.txt → transcript.named.md
```

## Output behavior

- デフォルトの出力先は実行時の `Path.cwd()` とする。
- `--output-dir` 指定時は指定先を優先し、必要なディレクトリを作成する。
- `__file__` の実体位置やプロジェクトの `output/` をデフォルト出力先にしない。
- symlink、絶対パス、PATHなどを介した利用でも、出力先をスクリプト配置場所へ変えない。
- 入力のbasenameから既定の接尾辞を付け、現行のファイル名規則を維持する。

## Azure API

実APIで確認済みの構成は次のとおりです。実リソース名や実Endpointは記録しないでください。

```text
Model: gpt-4o-transcribe-diarize
Model version: 2025-10-15
Deployment type: GlobalStandard
Method: POST
Path: {endpoint}/openai/deployments/{deployment}/audio/transcriptions
API version: 2025-04-01-preview
Authentication header: api-key
```

multipart/form-dataは次を送信します。

```text
file=<audio file>
model=gpt-4o-transcribe-diarize
language=ja
response_format=diarized_json
chunking_strategy=auto
```

`*.services.ai.azure.com` 形式のEndpointからの呼び出し、`diarized_json`、`A` / `B` などのspeaker情報、タイムスタンプの取得に成功しています。`chunking_strategy=auto` は実APIで必要だったため、根拠のあるAPI再検証なしに削除・変更してはいけません。

APIレスポンス構造を過度に決め打ちせず、生JSONの保存と現行の防御的な読み取りを維持してください。

## Security

次の情報をGit管理対象や公開文書に含めてはいけません。

- API key
- 実値を含む `.env`
- 実リソース名を含むEndpoint
- Subscription ID
- Resource ID
- 個人メールアドレス
- `docs/research/api-info.pdf`

認証情報をコードへ埋め込まず、ログやエラーメッセージにも出力しないでください。`.gitignore` の `.env` と `docs/research/api-info.pdf` の除外を維持し、APIキーや認証情報を含むファイルを強制追加しないでください。

## Research data and public repository safety

このリポジトリは公開リポジトリです。次を守ってください。

- 実音声、動画、文字起こし本文、インタビュー情報、raw API response、metadata、実験入力、未公開辞書・コーパスをGit管理しない。
- `docs/experiments` には匿名化・集計した結果だけを置く。
- 実ファイル名、対象者情報、発言内容、ローカル絶対パス、実endpoint、deployment、API keyを公開文書へ書かない。
- `data/` と `input/` はローカル研究データ用として扱う。
- commit前とpush前に、untracked、staged diff、outgoing commitsを確認する。
- 研究データが存在するworktreeでは `git add .` と `git add -A` を使わない。stageするファイルは個別に指定する。
- 機密情報が履歴に入った場合は、勝手に履歴を書き換えず停止・報告する。
- 元データは明示的な指示なしに変更しない。

## Testing

変更時には少なくとも次を実行してください。

```bash
python3 -m unittest discover -s tests -v
git diff --check
```

変更内容に応じて、CLIヘルプ、構文、対象ファイル名、環境変数名、出力先、BOMも確認してください。実APIテストは費用、外部送信、実環境への影響を伴うため、ユーザーの明示指示なしに実行してはいけません。テスト用mockと実API結果を混同しないでください。

## Documentation and versioning

- `README.md`（英語）と `README-ja.md`（日本語）は、利用者向けの意味内容を同期してください。逐語訳である必要はありませんが、CLIオプション・セットアップ手順・出力仕様・既知の制限が食い違わないようにしてください。
- 挙動やCLIオプションを変更した場合は `CHANGELOG.md` に反映してください。`VERSION` は Semantic Versioning（MAJOR.MINOR.PATCH）に従うプロジェクトバージョンの正本です。互換性を壊さないバグ修正・ドキュメント修正はPATCH、後方互換な新機能・新オプションはMINOR、CLI互換性やAPI仕様を破壊する変更はMAJORとして扱ってください。
- `VERSION` の更新は必要性が明確な場合のみ行い、値の決定はユーザー判断を優先してください。

## Encoding

- 新規作成または更新するすべての `.md` ファイルはUTF-8 BOM付きで保存する。
- ファイル先頭の実バイトが `EF BB BF` であることを完了前に確認する。
- PythonでMarkdownを書き出す場合は `encoding="utf-8-sig"` を使用する。
- transcript Markdownとnamed transcript Markdownの既存のBOM付き出力を維持する。
- `.py`、`.txt`、JSON、`.env`、`.gitignore`、`requirements.txt` には、別途明示されない限りBOMを付けない。

日本語Markdownを複数環境で安定して扱い、既存の出力・リポジトリ方針と揃えるための規約です。

## Scope discipline

chunk間speaker matching assistance（`--suggest-speaker-matches` / `--annotate-speaker-matches`）は、本人認証ではなくローカルembeddingのみを使う確認補助として許可する。auto assignmentは必ずmapping valueへ名前を書き込み、`# speaker-auto:` だけを残して空欄にしてはいけない。referenceにはhuman-confirmedなspeakerだけを使い、auto-assigned speakerをreferenceやpeer候補として再利用しない。短segmentを連結する場合は同一chunk・同一speakerの各区間を個別に抽出してから連結し、別話者の音声を混入させない。外部speaker recognition APIとspeakerの自動実名推定は引き続き禁止する。

関連修正のついでに未実装機能を追加しないでください。特に次は別タスクとして扱います。

- `ffmpeg` による再エンコードや音声変換
- overlapや無音境界を使った分割
- LLMによる議事録・要約生成
- GUI
- speakerの自動実名推定
- chunkの並列API送信
- 複数ファイル一括処理や自動リトライ・指数バックオフ
- `--redo-chunks` / `--cleanup-chunks`

必要性を発見した場合は、現行仕様と未実装事項を分けて報告し、ユーザーの指示なしに実装しないでください。
