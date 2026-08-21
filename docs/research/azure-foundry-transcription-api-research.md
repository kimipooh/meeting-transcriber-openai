# Azure AI Foundry `gpt-4o-transcribe-diarize` REST API 調査メモ

- 調査日: 2026-08-21
- 調査者: Claude Code（要件整理・仕様調査担当）
- 目的: 最小接続テスト（`transcribe.py`）実装前の公式仕様確認

> 本ファイルには実運用の Endpoint / Resource 名 / Project 名 / Subscription ID / API キーは記載しない。
> 実環境情報は `docs/research/api-info.pdf`（Git非管理を推奨）を参照すること。

## 1. 参照した Microsoft 公式情報源

1. Azure OpenAI image and audio REST API reference (2025-04-01-preview) — Microsoft Foundry | Microsoft Learn
   https://learn.microsoft.com/en-us/azure/foundry/openai/reference-preview
2. Quickstart: Speech to text with Azure OpenAI transcription models — Microsoft Foundry | Microsoft Learn
   https://learn.microsoft.com/en-us/azure/foundry/openai/whisper-quickstart
3. What's new in Azure OpenAI in Microsoft Foundry Models (classic) | Microsoft Learn（2025年10月分「GPT-4o audio model released」項）
   https://learn.microsoft.com/en-us/azure/ai-foundry/openai/whats-new?view=foundry-classic

### 補助資料（一次情報ではないため参考扱い）

- GitHub Issue: `Azure/azure-rest-api-specs#38741`「gpt-4o-transcribe-diarize API spec doesn't match implementation」（2025-11-12 起票、Microsoft社員によるIssue登録）
  https://github.com/Azure/azure-rest-api-specs/issues/38741
- Microsoft Tech Community Blog「Real-Time Speech Intelligence for Global Scale: gpt-4o-transcribe-diarize in Azure AI Foundry」（本文はJSレンダリングのため機械的な内容抽出はできず未確認。URLのみ記録）
  https://techcommunity.microsoft.com/blog/azure-ai-foundry-blog/real-time-speech-intelligence-for-global-scale-gpt-4o-transcribe-diarize-in-azur/4461849

## 2. API endpoint 形式

公式リファレンス（2025-04-01-preview）に明記されているのは、従来形式のみ：

```
POST https://{endpoint}/openai/deployments/{deployment-id}/audio/transcriptions?api-version=2025-04-01-preview
```

`endpoint` パラメータの説明文でも `https://{your-resource-name}.openai.azure.com` の例のみが挙げられており、
新しい Microsoft Foundry 形式 `https://<resource-name>.services.ai.azure.com` を明示的にサポートすると
書かれた一次資料は今回の調査範囲では確認できなかった。

一方、`api-info.pdf` で確認した実環境の Endpoint は `services.ai.azure.com` 形式（新Foundry形式）であり、
両者は**表記が一致しない**。

- Microsoft Foundry リソース（`AIServices` kind）は一般に `*.openai.azure.com` と `*.services.ai.azure.com` の
  両方のホスト名でデータプレーンAPIを受け付けることが多いと見られるが、これは今回の公式ドキュメント調査で
  一次情報として確証は得られなかった。
- そのため実装では、まず `.env` の `AZURE_FOUNDRY_ENDPOINT`（＝実際に取得した `services.ai.azure.com` 形式）に
  対して公式ドキュメント記載のパス `/openai/deployments/{deployment}/audio/transcriptions` を組み合わせて送信する。
- このリクエストが 404 等で失敗する場合は「エンドポイント形式の不一致」を明確に切り分けられるよう、
  エラーメッセージ側で対応する（§11 エラー処理を参照）。

## 3. api-version

- 現時点で確認できる最新のプレビュー版: `2025-04-01-preview`
- GA版（`gpt-4o-transcribe-diarize` を含まない旧世代モデル向け）: `2024-10-21`
- `v1preview`（`api-version=preview`）系エンドポイントも存在するが、Microsoft Q&A の情報によると
  2026年時点でも音声文字起こしは v1 エンドポイントで未対応との報告があり、一次ドキュメントでの正式サポート表明は
  確認できなかった。
- 上記より、今回の実装では `2025-04-01-preview` を採用する。

## 4. 認証方式

公式リファレンスの Request Header 定義（Transcriptions - Create）:

| Header | 必須 | 内容 |
|---|---|---|
| `api-key` | Yes（トークン認証を使わない場合） | Azure OpenAI/Foundry の API キー |
| `Authorization: Bearer {token}` | トークン認証時 | Microsoft Entra ID アクセストークン（`https://cognitiveservices.azure.com` リソース） |

今回はMicrosoft推奨の「トークンベース認証がより安全」という記載があるものの、最小接続テストの簡潔さを優先し、
`api-key` ヘッダーによるAPIキー認証を採用する（`.env` の `AZURE_FOUNDRY_API_KEY` を使用）。

## 5. リクエスト形式

Content-Type: `multipart/form-data`

`Transcriptions - Create` の Request Body（公式リファレンスより抜粋）:

| フィールド | 必須 | 内容 |
|---|---|---|
| `model` | Yes | `gpt-4o-transcribe`, `gpt-4o-mini-transcribe`, `gpt-4o-mini-transcribe-2025-12-15`, `whisper-1`, **`gpt-4o-transcribe-diarize`** のいずれか |
| `file` | Yes | 音声ファイル |
| `language` | No | ISO-639-1形式（例: `ja`） |
| `prompt` | No | スタイル誘導用の任意テキスト |
| `response_format` | No | `audioResponseFormat`（enum） |
| `temperature` | No | 0〜1 |
| `timestamp_granularities[]` | No | `response_format=verbose_json` の場合のみ有効（`word`/`segment`） |

**重要な注意点**: URLパスに `deployment-id` を含めた上で、リクエストボディにも `model` フィールドを
指定する必要がある（Azure OpenAIの他エンドポイントでは `model` を省略できる場合があるが、
`audio/transcriptions` は明示的に `model` を要求する仕様として文書化されている）。

## 6. response形式・diarization仕様（要注意）

- 公式リファレンスページの `audioResponseFormat` enum定義や `diarized_json` を含む完全なレスポンススキーマは、
  今回の調査で機械的に抽出できたページ範囲内では確認できなかった（Componentsセクションは
  チャット/補完系スキーマへの参照のみで、音声系の詳細スキーマの記載は限定的）。
- OpenAI（Azureではなく本家）のコミュニティ情報では `response_format=diarized_json` を指定すると、
  話者ラベル（`A`, `B`, ... または指定した既知話者名）とセグメント単位の開始/終了時刻を含む
  レスポンスが返るとされている。ただしこれは **Microsoft公式のAzure向け一次資料ではない**。
- **Microsoft公式リポジトリ上のGitHub Issue（`azure-rest-api-specs#38741`, 2025-11-12起票）** では、
  Azure上の `gpt-4o-transcribe-diarize` に対し `/audio/transcriptions` を呼び出したところ、
  以下が報告されている（Microsoft社員が起票した既知の不具合Issue）:
  - 文字起こし自体（`text`）は正常に返る
  - 話者セグメント（`segments`）は返らず `{"text": "..."}` のみ
  - `response_format=verbose_json` は **明示的に拒否**される
    （`"response_format 'verbose_json' is not compatible with model 'gpt-4o-transcribe-diarize'"`）
  - `timestamp_granularities`, `chunking_strategy`, `include` 等の組み合わせを試しても
    セグメントは返らなかったとの報告
  - 本Issueは2025-11-12起票以降、2026-08-21時点で本調査からは解決報告を確認できていない

### 実装上の判断

- 上記の通り、Azure上での話者分離レスポンスの正式なJSON構造は**一次資料からは確定できなかった**。
- 本タスクの目的が「最小接続テストによる実挙動の確認」であることを踏まえ、実装は以下の方針とする。
  1. `response_format` は `diarized_json` を第一候補として送信する（`verbose_json` は当該モデルで
     拒否されることが実例で確認されているため使用しない）。
  2. APIから返るレスポンスの構造を事前に断定せず、**生JSONをそのまま保存する**ことを最優先する
     （`sample.raw.json`）。
  3. Markdown変換処理は、レスポンスに `segments`（または類似の話者・時刻情報を含む配列）が
     存在する場合のみ話者・タイムスタンプ付きで整形し、存在しない場合は
     プレーンな `text` のみを出力し、「話者分離情報が取得できなかった」旨をMarkdown内に明記する
     防御的な実装とする。
  4. 話者分離が実際に機能するかどうかは、ユーザーが実APIを呼び出した際の `sample.raw.json` を
     見て初めて判断できる。これは本タスクの調査目的そのものである。

## 7. ファイルサイズ・時間制限

- 公式Quickstart（Whisper系含む音声文字起こし共通の制限として明記）:
  **音声ファイルは 25MB 以下**である必要がある。
- 25MBを超える場合はAzure Speech（Foundry Tools）のバッチ文字起こしAPIの利用が案内されている
  （本タスクの対象外）。
- `gpt-4o-transcribe-diarize` 固有の追加の時間制限（分単位）は、今回の調査範囲の一次資料では
  明記を確認できなかった。ユーザー指示どおり5〜10分程度の音声から検証する。

## 8. `language` パラメータ

- 汎用の `Transcriptions - Create` API仕様として `language`（ISO-639-1、例: `ja`）が
  明記されており、「入力言語を指定すると精度・速度が向上する」との説明がある。
- `gpt-4o-transcribe-diarize` に特有の言語制約（非対応言語など）は、今回の一次資料からは
  確認できなかった。
- 上記より、汎用仕様に従い `language=ja` を指定する実装とする。

## 9. `gpt-4o-transcribe-diarize` 固有の制約まとめ

- モデルは2025年10月にリリース（Microsoft Foundry Models「What's new」2025年10月項に記載）。
- `/audio` および `/realtime` の両APIから利用可能と公式ドキュメントに記載。
- `response_format=verbose_json` は本モデルでは拒否されることが実例（GitHub Issue）で確認されている。
- 話者分離セグメントがAzure上のREST APIで安定して返るかどうかは、2025-11時点の既知Issueの状況からは
  **未確定**。

## 10. 未確認事項（実API接続テストで確認すべき点）

1. `services.ai.azure.com` 形式のEndpointに対し、`/openai/deployments/{deployment}/audio/transcriptions`
   パスがそのまま機能するか（404等になる場合はホスト名の解釈が誤っている可能性）。
2. `response_format=diarized_json` がAzure上で実際に受理されるか、またレスポンスに話者・開始/終了時刻を
   含むセグメント配列が返るか。
3. `model` フィールドと `deployment-id`（URLパス）の両方を指定する現行実装が、当該デプロイメントに対して
   正しく機能するか。
4. `language=ja` 指定時の精度・エラーの有無。
5. GitHub Issue #38741 の問題が、ユーザーの環境（East US 2 / 2025-10-15モデルバージョン）でも
   再現するか、それとも既に解消されているか。

これらはすべて「実際にAPIを呼び出してみないと判断できない」項目であり、今回のPython実装では
生レスポンスJSONを必ず保存することで、後から検証できるようにする。
