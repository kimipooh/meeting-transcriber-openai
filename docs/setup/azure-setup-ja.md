# Azure セットアップガイド（初回利用者向け）

このガイドは、このプロジェクトを初めて使う人が、Microsoft Azure / Microsoft Foundry上に `gpt-4o-transcribe-diarize` を利用できる環境を作り、`.env` を設定して最小限の動作確認を行うまでの手順を説明します。

> 本ガイドは2026年8月頃の状態で確認しています。Azure PortalおよびMicrosoft Foundryのメニュー名称・画面構成は変更されることがあります。記載内容と実際の画面が異なる場合は、最新のMicrosoft公式ドキュメント（[References](#references)）を優先してください。

READMEにはAzure Portalの詳細な操作手順を多くは記載していません。Azureの初期セットアップはこのガイドを参照してください。

- [README.md](../../README.md)（English）
- [README-ja.md](../../README-ja.md)（日本語）

---

## 目次

1. [Azureアカウント / Subscription](#step-1-azureアカウント--subscription)
2. [最初にBudgetを設定する](#step-2-最初にbudgetを設定する)
3. [Resource Group作成](#step-3-resource-group作成)
4. [Azure OpenAI / Microsoft Foundry resource作成](#step-4-azure-openai--microsoft-foundry-resource作成)
5. [Network設定](#step-5-network設定)
6. [モデル利用可能リージョンを確認する](#step-6-モデル利用可能リージョンを確認する)
7. [Microsoft FoundryでモデルをDeploy](#step-7-microsoft-foundryでモデルをdeploy)
8. [Endpoint / API Key / Deployment nameの確認](#step-8-endpoint--api-key--deployment-nameの確認)
9. [`.env`の作成](#step-9-envの作成)
10. [最小テスト](#step-10-最小テスト)
11. [Cost Analysisの確認](#step-11-cost-analysisの確認)
12. [BudgetとCost Analysisの違い](#step-12-budgetとcost-analysisの違い)
13. [初期セットアップチェックリスト](#step-13-初期セットアップチェックリスト)
14. [References](#references)

---

## STEP 1: Azureアカウント / Subscription

Microsoft Azureを利用するには、Microsoftアカウントと、その上に紐づくAzure Subscription（契約）が必要です。

1. [Azure Portal](https://portal.azure.com/) へサインインします。
2. 初めてAzureを利用する場合は、案内に従って利用可能な契約方式（Subscriptionの種類）を選択します。
3. このプロジェクトのように継続的に利用する想定であれば、従量課金型（Pay-As-You-Go）のSubscriptionが扱いやすい選択肢です。
4. 組織のAzure環境を利用する場合は、個人で契約方式を選ばず、所属組織の支払い方法・管理ルールに従ってください。

利用可能な契約方式やサインアップ画面はMicrosoft側の提供状況によって変わるため、「無料枠が必須である」「特定の契約方式でなければ使えない」といった断定はできません。契約内容は必ずAzure Portal上の最新の案内で確認してください。

> Azure Portalの画面名称や契約選択肢は変更されることがあります。

---

## STEP 2: 最初にBudgetを設定する

**Azure OpenAI / Microsoft Foundryを試す前に、Cost Managementで月次Budget（予算）とアラート通知を設定することを強く推奨します。**

手順の概要:

1. Azure Portalで対象のSubscriptionまたはResource Groupを開きます。
2. 左メニューまたは検索から `Cost Management` を開きます。
3. `Budgets` を選択します。
4. `Add`（作成）を選択します。
5. 月次予算額を設定します。
6. Alert threshold（通知しきい値）を設定します。
7. 通知先メールアドレスを設定します。

初回テスト用途の設定例（あくまで一例です）:

```text
Monthly budget: 利用者が許容できる小額
Alert: 50%
Alert: 80%
Alert: 100%
```

予算額そのものは、利用者・組織の判断によって大きく異なります。次のように、固定の推奨額は設定しないでください。

```text
例: JPY 1,000
例: JPY 5,000
例: 組織内で承認された月額
```

このプロジェクトの初期利用時には、月次Budgetを作成し、80%到達時にメール通知を受け取る設定を行いました。この「まず予算と通知を設定してから試す」という考え方を、利用開始前の最初のステップとして推奨します。

### 注意: Budgetは支出上限ではありません

```text
注意:
Azure Cost ManagementのBudgetは支出上限ではありません。
設定額や通知しきい値を超えても、通常はAzure OpenAIリソースやAPI利用が自動停止するわけではありません。
Budgetは主にコスト監視と通知のための仕組みです。
```

Budget Alertは「利用を止める仕組み」ではなく「気づくための仕組み」です。実際に利用を止めたい場合は、リソースの無効化・削除や、アクセス制御など、別の手段が必要になります。

---

## STEP 3: Resource Group作成

Azure PortalからResource Groupを作成します。

公開用の例として、次のような名前を使用できます。

```text
Resource group:
rg-meeting-transcriber
```

リージョンの例としては、

```text
Japan East
Japan West
East US
East US 2
```

などが候補になり得ますが、**Resource Groupのリージョンと、Azure OpenAIモデルのデプロイ可能リージョンは別の話です。** Resource Group自体はほとんどのリージョンで作成できますが、目的のモデルをその中でデプロイできるとは限りません（詳細はSTEP 6を参照）。

タグ（Tags）の設定は任意です。管理しやすくするために、次のような汎用的なタグを付けても構いません。

```text
project = meeting-transcriber
environment = development
```

---

## STEP 4: Azure OpenAI / Microsoft Foundry resource作成

Azure PortalまたはMicrosoft Foundry Portalから、Azure OpenAIモデルを利用できるリソースを作成します。

> Azure OpenAI関連のリソースやPortalの名称（「Azure OpenAI」「Microsoft Foundry」「Foundry resource」「Azure OpenAI resource」等）は、Microsoft側の提供時期・世代によって表記が異なることがあります。特定の画面名称に過度に依存せず、Azure Portalまたは[Microsoft Foundry Portal](https://ai.azure.com/)から「Azure OpenAIモデルを使えるリソースを新規作成する」操作を探してください。

公開用の例として、次のようなリソース名を使用できます。

```text
Resource name:
aoai-meeting-transcriber
```

Pricing tier（価格レベル）については、このプロジェクトで確認できている範囲では、Azure OpenAI系リソースの標準的な価格レベルを選択すれば問題ありません。詳細な料金体系は、必ずAzure Portal上の最新表示、または[Microsoft公式ドキュメント](#references)で確認してください。

---

## STEP 5: Network設定

リソース作成時、またはリソース作成後に、ネットワークアクセスの設定画面が表示されることがあります。代表的な選択肢は次のとおりです。

- Public network access（すべてのネットワークから、または許可した条件下でアクセスを許可）
- Selected networks（特定のネットワーク・IPレンジのみ許可）
- Private endpoint（プライベートネットワーク経由でのみアクセス）

個人開発や初期検証では、Public network accessを選択して進める場合もあります。ただし、

> 本番運用や組織での利用では、所属組織のセキュリティポリシーに従ってください。

「すべてのネットワークからのアクセスを常に推奨する」という意味ではありません。組織で利用する場合は、必ず情報システム部門・セキュリティ担当者の方針を確認してください。

---

## STEP 6: モデル利用可能リージョンを確認する

**重要な注意点として、利用したいモデルがすべてのAzureリージョンで利用できるわけではありません。**

このプロジェクトでは、

```text
gpt-4o-transcribe-diarize
```

を使用します。このモデルが利用可能なリージョンは、Microsoft側の提供状況によって変わり続けます。そのため、

> Resourceを作成する前、または追加のResourceを作成する前に、Microsoftの最新ドキュメントやFoundry Portal上のモデルカタログで、対象モデルのリージョンavailability（利用可能リージョン）を確認してください。

特定のリージョンを「常に正しい」ものとして固定しないでください。

このプロジェクトを構築した際には、目的のモデルが既存Resourceのリージョンで利用できないケースがあったため、対応リージョンで別Resourceを作成し直すという経験をしました。この経験を一般化すると、次のようになります。

```text
目的モデルが現在のResourceのリージョンで利用できない場合は、
対応リージョンに別Resourceを作成する必要があります。
```

（このガイドでは、実際に使用した具体的なResource名やリージョンは記載しません。）

---

## STEP 7: Microsoft FoundryでモデルをDeploy

Microsoft Foundry Portalで、対象モデルをデプロイします。おおまかな流れは次のとおりです（Portalの世代により表記は異なります）。

```text
Foundry Portal
→ Models / Models + endpoints
→ Deploy model / Deploy base model
→ 対象モデルを検索
→ Deployment settings
→ Deploy
```

このプロジェクトでは、次のモデルをデプロイします。

```text
gpt-4o-transcribe-diarize
```

deployment name（デプロイ名）は任意の文字列を設定できますが、分かりやすさのためにモデル名と同じ名前にする例を示します。

```text
gpt-4o-transcribe-diarize
```

なお、次の3つは異なる概念です。混同しないよう注意してください。

- **model name**（例: `gpt-4o-transcribe-diarize`）: Microsoftが提供するモデルそのものの名前
- **model version**（例: このプロジェクトで確認した時点では `2025-10-15`）: モデルの提供バージョン。将来変更される可能性があります
- **deployment name**: 自分のリソース内で、そのモデルに付けた任意の呼び出し名（`.env` の `AZURE_FOUNDRY_DEPLOYMENT` に設定する値）

モデルバージョンは将来変更される可能性があるため、固定値を記載する場合は必ず「確認時点」を併記してください（上記は本プロジェクトの実装確認時点の例です）。

---

## STEP 8: Endpoint / API Key / Deployment nameの確認

Azure Portal / Foundry Portalから、プログラムから接続するために必要な次の値を確認します。

```text
AZURE_FOUNDRY_ENDPOINT
AZURE_FOUNDRY_API_KEY
AZURE_FOUNDRY_DEPLOYMENT
```

（変数名は本プロジェクトの `.env.example` に合わせています。）

公開用の設定例:

```dotenv
AZURE_FOUNDRY_ENDPOINT=https://YOUR-RESOURCE-NAME.services.ai.azure.com
AZURE_FOUNDRY_API_KEY=YOUR_API_KEY
AZURE_FOUNDRY_DEPLOYMENT=YOUR_DEPLOYMENT_NAME
```

- `AZURE_FOUNDRY_ENDPOINT` は `https://<resource-host>` の形式で、末尾にパスやクエリを含めません。
- `AZURE_FOUNDRY_API_KEY` は、リソースの「キーとエンドポイント」（Keys and Endpoint）のような画面で発行されているキーです。
- `AZURE_FOUNDRY_DEPLOYMENT` は、STEP 7で設定したdeployment nameです。

**実際のendpoint・API key・deployment nameは、このガイドや他の公開ドキュメントに記載しないでください。**

### API keyに関するセキュリティ上の注意

- API keyをGitへcommitしないでください。
- `.env` はGit管理対象外です（本リポジトリの `.gitignore` で除外されています）。
- `.env.example` にはプレースホルダーのみを記載し、実値を書かないでください。
- READMEやIssue、コミットメッセージにAPI keyを貼り付けないでください。
- keyが漏洩した疑いがある場合は、Azure Portal側で速やかにキーをrotate（再発行）してください。

組織・本番用途では、API keyの代わりにMicrosoft Entra IDによるkeyless認証（キーレス認証）の利用も検討してください。ただし、現在のこのプロジェクトの実装はAPI key方式のみに対応しているため、本ガイドの基本手順もAPI key方式を前提としています。

---

## STEP 9: `.env`の作成

READMEのセットアップ手順と同様に、`.env.example` をコピーして `.env` を作成します。

```bash
cp .env.example .env
```

作成した `.env` を編集し、STEP 8で確認した値を設定します。

```dotenv
AZURE_FOUNDRY_ENDPOINT=...
AZURE_FOUNDRY_API_KEY=...
AZURE_FOUNDRY_DEPLOYMENT=...
```

`.env` は実際の認証情報を含むため、Gitに管理させないでください（本リポジトリでは `.gitignore` により除外済みです）。誤って `git add -f` 等で追加しないよう注意してください。

---

## STEP 10: 最小テスト

セットアップが完了したら、短い音声ファイルで動作確認します。

```bash
python transcribe.py your-short-test-audio.m4a
```

実行結果として、次のファイルが生成されれば成功です。

```text
your-short-test-audio.raw.json
your-short-test-audio.transcript.md
```

コマンドラインオプションの詳細は、READMEおよび次のコマンドで確認できます。

```bash
python transcribe.py --help
```

**動作確認には、著作権・プライバシー上問題のない短いダミー音声を使用してください。実際の会議音声や個人情報を含む音声ファイルを、このリポジトリへ追加しないでください。**

---

## STEP 11: Cost Analysisの確認

セットアップおよびテスト後は、実際に発生した課金状況を確認します。

```text
Azure Portal
→ Resource Group または Subscription
→ Cost Management
→ Cost Analysis
```

このプロジェクトのREADMEには、2026-08-21時点の実測参考値として、長時間音声を処理した際のおおよそのコスト目安が掲載されています。実測例についてはREADMEの「Observed cost estimate」（[README.md](../../README.md)）／「実測コストの目安」（[README-ja.md](../../README-ja.md)）を参照してください。本ガイドでは同じ数値を繰り返し詳しく説明しません。

---

## STEP 12: BudgetとCost Analysisの違い

初めて利用する場合、BudgetとCost Analysisの役割を混同しやすいため、簡単に整理します。

| 機能 | 用途 |
|---|---|
| Budget | 月額などの予算目標を設定する |
| Budget Alert | 一定割合に達したとき通知する |
| Cost Analysis | 実際に発生したコストを確認・分析する |

```text
Budgetを超えてもサービスは自動停止しない
```

繰り返しになりますが、Budget / Budget Alertは「支出を止める仕組み」ではなく、「気づくための仕組み」です。実際の課金状況は、必ずCost Analysisで確認してください。

---

## STEP 13: 初期セットアップチェックリスト

```markdown
## 初期セットアップチェックリスト

- [ ] Azure Subscriptionを確認した
- [ ] 月次Budgetを設定した
- [ ] 50% / 80% / 100%等の通知を設定した
- [ ] Resource Groupを作成した
- [ ] 対象モデルの利用可能リージョンを確認した
- [ ] Azure OpenAI / Foundry resourceを作成した
- [ ] `gpt-4o-transcribe-diarize`をdeployした
- [ ] endpointを確認した
- [ ] API keyを確認した
- [ ] deployment nameを確認した
- [ ] `.env`を作成した
- [ ] `.env`がGit管理対象外であることを確認した
- [ ] 短い音声でテストした
- [ ] Cost Analysisで課金を確認した
```

---

## References

以下はMicrosoft公式ドキュメントの参照先です。Azure Portal / Foundry Portalの構成変更に伴い、リンク先のページ構成やURLが変わる場合があります。リンクが古くなっている場合は、[Microsoft Learn](https://learn.microsoft.com/) 上で該当トピックを再検索してください。

- Azureアカウント / Subscriptionの概要: <https://learn.microsoft.com/azure/cost-management-billing/manage/create-subscription>
- Azure Cost Management Budgets: <https://learn.microsoft.com/azure/cost-management-billing/costs/tutorial-acm-create-budgets>
- Azure OpenAI / Azure AI Foundryのリソース作成: <https://learn.microsoft.com/azure/ai-services/openai/how-to/create-resource>
- モデルのデプロイ: <https://learn.microsoft.com/azure/ai-services/openai/concepts/deployment-types>
- 音声文字起こし（speech-to-text / transcription）関連: <https://learn.microsoft.com/azure/ai-services/openai/whisper-quickstart>
- Azure OpenAIの認証・endpoint・key: <https://learn.microsoft.com/azure/ai-services/openai/reference>

第三者ブログ等は主要な根拠にしていません。実際の作業前に、必ず上記リンク先の最新版を確認してください。
