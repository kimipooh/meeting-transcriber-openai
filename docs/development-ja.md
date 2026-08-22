# 開発

実装変更時は、少なくとも次を実行してください。

```bash
python3 -m unittest discover -s tests -v
git diff --check
```

実 API テストは費用と外部送信を伴うため、明示的な許可なしに実行しません。mock と実 API 結果を混同しないでください。

raw JSON、chunk raw JSON、元の transcript Markdown、speaker mapping、named transcript は異なる役割を持つ派生物です。後処理で raw JSON や元 transcript を上書きしません。詳細な不変条件、セキュリティ、Markdown BOM 規則、スコープ方針は `AGENTS.md` を正本として参照してください。

speaker matching の研究・校正は通常の文字起こし経路から分離された `evaluate_speaker_matching.py` で行います。研究用データは `docs/research/` と `docs/research/tested/` に留め、公開文書へ実会議内容、個人名、音声パス、ground truth を転載しません。
