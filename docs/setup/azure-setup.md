# Azure Setup Guide (First-Time Users)

This guide walks a first-time user through preparing Microsoft Azure / Microsoft Foundry so that `gpt-4o-transcribe-diarize` is available, configuring `.env`, and running a minimal verification of this tool.

> This guide was verified around August 2026. Azure Portal and Microsoft Foundry menu names can change. If a menu differs from what is described here, refer to the current Microsoft documentation ([References](#references)).

The README intentionally does not cover detailed Azure Portal navigation. Use this guide for first-time Azure setup.

Existing v1.2.0 users can continue using their current `gpt-4o-transcribe-diarize` deployment, endpoint, and API key unchanged. No change is required unless they also want to use `gpt-transcribe`.

- [README.md](../../README.md) (English)
- [README-ja.md](../../README-ja.md) (Japanese)

---

## Contents

1. [Azure account / subscription](#step-1-azure-account--subscription)
2. [Set a budget first](#step-2-set-a-budget-first)
3. [Create a resource group](#step-3-create-a-resource-group)
4. [Create an Azure OpenAI / Microsoft Foundry resource](#step-4-create-an-azure-openai--microsoft-foundry-resource)
5. [Network settings](#step-5-network-settings)
6. [Check model region availability](#step-6-check-model-region-availability)
7. [Deploy the model in Microsoft Foundry](#step-7-deploy-the-model-in-microsoft-foundry)
8. [Get the endpoint / API key / deployment name](#step-8-get-the-endpoint--api-key--deployment-name)
9. [Create `.env`](#step-9-create-env)
10. [Minimal test](#step-10-minimal-test)
11. [Check Cost Analysis](#step-11-check-cost-analysis)
12. [Budget vs. Cost Analysis](#step-12-budget-vs-cost-analysis)
13. [Initial setup checklist](#step-13-initial-setup-checklist)
14. [References](#references)

---

## STEP 1: Azure account / subscription

Using Microsoft Azure requires a Microsoft account and an Azure subscription associated with it.

1. Sign in to the [Azure Portal](https://portal.azure.com/).
2. If you are new to Azure, follow the on-screen guidance to choose an available subscription offer.
3. For ongoing use of this tool, a Pay-As-You-Go subscription is generally a convenient choice.
4. If you are using an organization's Azure environment, follow your organization's payment method and governance rules instead of choosing an offer yourself.

Available subscription offers and the sign-up flow depend on what Microsoft currently offers, so this guide does not claim that a free tier is required or that only one specific offer works. Always confirm the current options directly in the Azure Portal.

> Azure Portal screen names and subscription options can change over time.

---

## STEP 2: Set a budget first

**Before trying Azure OpenAI / Microsoft Foundry, it is strongly recommended to set a monthly budget and alerts in Cost Management.**

General steps:

1. Open the target subscription or resource group in the Azure Portal.
2. Open `Cost Management`.
3. Select `Budgets`.
4. Select `Add`.
5. Set a monthly budget amount.
6. Set alert thresholds.
7. Set a notification email address.

An example for initial testing (this is only an example):

```text
Monthly budget: a small amount you personally find acceptable
Alert: 50%
Alert: 80%
Alert: 100%
```

The actual budget amount varies widely by user and organization. Do not treat any of the following as a fixed recommendation:

```text
e.g. JPY 1,000
e.g. JPY 5,000
e.g. an amount approved within your organization
```

When this tool was first used, a monthly budget was created with an email alert configured at the 80% threshold. This guide recommends the same mindset — set a budget and alerts before you start testing.

### Note: a budget is not a spending cap

```text
Note:
An Azure Cost Management budget is not a spending cap.
Exceeding the configured amount or an alert threshold does not normally
stop your Azure OpenAI resource or API usage automatically.
A budget is primarily a cost-monitoring and notification mechanism.
```

Budget alerts are a way to notice spending, not a way to stop it. If you actually need to stop usage, you need a separate mechanism, such as disabling or deleting the resource, or restricting access.

---

## STEP 3: Create a resource group

Create a resource group from the Azure Portal.

A generic example name for public documentation:

```text
Resource group:
rg-meeting-transcriber
```

Example region candidates include:

```text
Japan East
Japan West
East US
East US 2
```

**The resource group's region and the region(s) where a given Azure OpenAI model can be deployed are two separate things.** A resource group itself can be created in most regions, but that does not guarantee the target model can be deployed there (see STEP 6).

Tags are optional. You may use generic tags for organization, such as:

```text
project = meeting-transcriber
environment = development
```

---

## STEP 4: Create an Azure OpenAI / Microsoft Foundry resource

Create a resource that can use Azure OpenAI models, from the Azure Portal or the Microsoft Foundry Portal.

> Naming for Azure OpenAI-related resources and portals ("Azure OpenAI", "Microsoft Foundry", "Foundry resource", "Azure OpenAI resource", etc.) has varied across Microsoft's product generations. Rather than relying on one specific screen name, look for the option to create a new resource that can use Azure OpenAI models, either in the Azure Portal or in the [Microsoft Foundry Portal](https://ai.azure.com/).

A generic example name for public documentation:

```text
Resource name:
aoai-meeting-transcriber
```

For the pricing tier, selecting the standard tier available for Azure OpenAI-type resources has been sufficient for this tool. Always confirm current pricing details in the Azure Portal or the [official Microsoft documentation](#references).

---

## STEP 5: Network settings

During or after resource creation, you may see a network access configuration screen. Typical options include:

- Public network access (allow access from all networks, or under conditions you configure)
- Selected networks (allow only specific networks / IP ranges)
- Private endpoint (access only through a private network)

For individual development or initial evaluation, some users choose Public network access. However:

> For production or organizational use, follow your organization's security policy.

This is not a blanket recommendation to always allow access from all networks. If you are using this within an organization, confirm the policy with your IT/security team first.

---

## STEP 6: Check model region availability

**An important point: the model you want is not available in every Azure region.**

This tool uses:

```text
gpt-4o-transcribe-diarize
```

Region availability for this model changes as Microsoft's rollout continues. Therefore:

> Before creating a resource — or before creating an additional resource — check the target model's region availability in the current Microsoft documentation or in the Foundry Portal's model catalog.

Do not treat any specific region as permanently correct.

As of 2026-08-21, this tool's Azure / Microsoft Foundry environment successfully deployed both `gpt-4o-transcribe-diarize` and `gpt-transcribe` in East US 2. This confirms only that environment; it is not a claim that East US 2 is the only region that works. Model and region availability can change with quota, subscription, and Microsoft's rollout, so check the current model catalog in the Foundry Portal at setup time.

While building this tool, the target model was not available in the region of an existing resource, so a new resource had to be created in a different, supported region. Generalized, the lesson is:

```text
If the target model is not available in your current resource's region,
you will need to create a separate resource in a supported region.
```

(This guide intentionally does not record the specific resource names or regions actually used.)

---

## STEP 7: Deploy the model in Microsoft Foundry

Deploy the target model from the Microsoft Foundry Portal. The general flow (naming varies by portal generation) is:

```text
Foundry Portal
→ Models / Models + endpoints
→ Deploy model / Deploy base model
→ search for the target model
→ Deployment settings
→ Deploy
```

This tool deploys:

```text
gpt-4o-transcribe-diarize
```

The deployment name can be any string you choose; for clarity, many users set it to the same name as the model:

```text
gpt-4o-transcribe-diarize
```

Note that these three are distinct concepts:

- **model name** (e.g. `gpt-4o-transcribe-diarize`): the name of the model Microsoft provides
- **model version** (e.g. `2025-10-15` as confirmed when this tool's implementation was verified): the model's release version, which may change in the future
- **deployment name**: the name you assign to that model within your own resource (the value you set in `AZURE_FOUNDRY_DEPLOYMENT`)

Because model versions can change over time, always state "as of" a specific date when citing a fixed version number (the value above reflects when this tool's implementation was verified).

### Optional: add a `gpt-transcribe` deployment

To use `gpt-transcribe` for multilingual original-language transcription without speaker diarization, add a second deployment to the same existing Azure OpenAI / Microsoft Foundry resource or project. Follow the same general flow as above:

```text
Foundry Portal
→ Models / Models + endpoints
→ Deploy model / Deploy base model
→ search for gpt-transcribe
→ Deployment settings
→ Deploy
```

Choose a separate deployment name. The current working configuration for this tool has two deployments in the same Foundry project: `gpt-4o-transcribe-diarize` for speaker diarization and `gpt-transcribe` for multilingual original-language transcription. When both deployments are in the same resource or project, they share the endpoint and API key; only the deployment name differs by model.

**A deployment name does not need to match a model name.** Whatever deployment name you choose in Microsoft Foundry is the value to place in `AZURE_FOUNDRY_TRANSCRIBE_DEPLOYMENT`.

As with the model in STEP 6, `gpt-transcribe` availability depends on the model catalog, region, and quota. It may not be deployable in every resource or region; check the current Foundry Portal or Microsoft documentation before planning to use it.

---

## STEP 8: Get the endpoint / API key / deployment name

From the Azure Portal / Foundry Portal, retrieve the values needed to connect programmatically:

```text
AZURE_FOUNDRY_ENDPOINT
AZURE_FOUNDRY_API_KEY
AZURE_FOUNDRY_DEPLOYMENT
AZURE_FOUNDRY_TRANSCRIBE_DEPLOYMENT
```

(These variable names match this tool's `.env.example`.)

Example configuration for public documentation:

```dotenv
AZURE_FOUNDRY_ENDPOINT=https://example...
AZURE_FOUNDRY_API_KEY=your-api-key

AZURE_FOUNDRY_DEPLOYMENT=gpt-4o-transcribe-diarize
AZURE_FOUNDRY_TRANSCRIBE_DEPLOYMENT=gpt-transcribe
```

- `AZURE_FOUNDRY_ENDPOINT` uses the form `https://<resource-host>`, with no path or query string.
- `AZURE_FOUNDRY_API_KEY` is one of the keys shown on a screen such as "Keys and Endpoint" for the resource.
- `AZURE_FOUNDRY_DEPLOYMENT` is the deployment name you set in STEP 7.
- `AZURE_FOUNDRY_TRANSCRIBE_DEPLOYMENT` is the optional `gpt-transcribe` deployment name.

The deployment values shown above are examples of names chosen in Foundry, not fixed literal values. Substitute the deployment name or names you chose; a deployment name does not need to match its model name.

**Never write a real endpoint, API key, or deployment name into this guide or any other public document.**

### API key security notes

- Never commit an API key to Git.
- `.env` is not tracked by Git (excluded via this repository's `.gitignore`).
- Keep `.env.example` limited to placeholders; never fill in real values.
- Never paste an API key into a README, an issue, or a commit message.
- If a key may have leaked, rotate it in the Azure Portal immediately.

For organizational or production use, also consider keyless authentication via Microsoft Entra ID instead of an API key. This tool's current implementation only supports the API key method, so the basic steps in this guide assume API key authentication.

---

## STEP 9: Create `.env`

As in the README setup instructions, copy `.env.example` to create `.env`:

```bash
cp .env.example .env
```

Edit `.env` and set the values you gathered in STEP 8:

```dotenv
AZURE_FOUNDRY_ENDPOINT=https://example...
AZURE_FOUNDRY_API_KEY=your-api-key

AZURE_FOUNDRY_DEPLOYMENT=gpt-4o-transcribe-diarize
AZURE_FOUNDRY_TRANSCRIBE_DEPLOYMENT=gpt-transcribe
```

These deployment values are examples only. Replace them with the deployment name or names you chose in Foundry. `AZURE_FOUNDRY_TRANSCRIBE_DEPLOYMENT` is needed only when using `--model gpt-transcribe`.

`.env` contains real credentials and must not be tracked by Git (it is already excluded via `.gitignore` in this repository). Be careful not to force-add it (e.g. `git add -f`).

---

## STEP 10: Minimal test

Once setup is complete, verify the configuration with a short audio file.

```bash
python transcribe.py your-short-test-audio.m4a
```

Success is indicated by these generated files:

```text
your-short-test-audio.raw.json
your-short-test-audio.transcript.md
```

For CLI option details, see the README and:

```bash
python transcribe.py --help
```

**Use a short dummy audio file with no copyright or privacy concerns for this test. Do not add real meeting audio or any audio containing personal information to this repository.**

---

## STEP 11: Check Cost Analysis

After setup and testing, check the actual charges incurred:

```text
Azure Portal
→ Resource Group or Subscription
→ Cost Management
→ Cost Analysis
```

This tool has an observed cost estimate as of August 21, 2026, from processing a long meeting recording. See the "Observed cost estimate" section in [speaker diarization and long audio](../speaker-diarization.md) (or "実測コストの目安" in [話者分離と長時間音声](../speaker-diarization-ja.md)) for that reference figure — it is not repeated in detail here.

---

## STEP 12: Budget vs. Cost Analysis

First-time users often confuse Budget and Cost Analysis. A short summary:

| Feature | Purpose |
|---|---|
| Budget | Set a spending target, e.g. monthly |
| Budget Alert | Notify you when a threshold is reached |
| Cost Analysis | Review and analyze costs actually incurred |

```text
Exceeding a budget does not automatically stop the service.
```

To repeat: a budget or budget alert is a way to notice spending, not a way to stop it. Always check Cost Analysis for the actual billing status.

---

## STEP 13: Initial setup checklist

```markdown
## Initial Setup Checklist

- [ ] Confirmed the Azure subscription
- [ ] Set a monthly budget
- [ ] Set alerts at 50% / 80% / 100% (or similar)
- [ ] Created a resource group
- [ ] Checked the target model's region availability
- [ ] Created an Azure OpenAI / Foundry resource
- [ ] Deployed `gpt-4o-transcribe-diarize`
- [ ] (Optional) Deployed `gpt-transcribe`
- [ ] Confirmed the endpoint
- [ ] Confirmed the API key
- [ ] Confirmed the deployment name
- [ ] Created `.env`
- [ ] Confirmed `.env` is excluded from Git
- [ ] Tested with a short audio file
- [ ] Checked charges in Cost Analysis
```

---

## References

The following are official Microsoft documentation references. Because the Azure Portal and Foundry Portal are restructured over time, exact page layouts and URLs may change. If a link is stale, search for the topic again on [Microsoft Learn](https://learn.microsoft.com/).

- Azure account / subscription overview: <https://learn.microsoft.com/azure/cost-management-billing/manage/create-subscription>
- Azure Cost Management budgets: <https://learn.microsoft.com/azure/cost-management-billing/costs/tutorial-acm-create-budgets>
- Creating an Azure OpenAI / Azure AI Foundry resource: <https://learn.microsoft.com/azure/ai-services/openai/how-to/create-resource>
- Model deployment: <https://learn.microsoft.com/azure/ai-services/openai/concepts/deployment-types>
- Speech-to-text / transcription: <https://learn.microsoft.com/azure/ai-services/openai/whisper-quickstart>
- Azure OpenAI authentication / endpoints / keys: <https://learn.microsoft.com/azure/ai-services/openai/reference>

Third-party blogs are not used as primary sources here. Always confirm the current version of the linked pages before doing real work.
