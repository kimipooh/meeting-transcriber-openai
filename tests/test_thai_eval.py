import hashlib, io, json, os, subprocess, sys, tempfile, unittest, zipfile
from pathlib import Path
from tools.thai_eval.align import cross_check_time_markers, estimate_span
from tools.thai_eval.cer import format_alignment, levenshtein
from tools.thai_eval.docx_extract import DEFAULT_SPEAKER_ROLES, extract_reference
from tools.thai_eval.glossary import find_terms, load_glossary
from tools.thai_eval.hypothesis import HypothesisError, discover_runs, load_hypothesis
from tools.thai_eval.manifest import build_manifest, sha256_file, write_json
from tools.thai_eval.normalize import NORMALIZATION_VERSION, normalize_text


def make_docx(path, paragraphs):
    body = "".join("<w:p><w:r><w:t>%s</w:t></w:r></w:p>" % p for p in paragraphs)
    xml = (
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>%s</w:body></w:document>'
        % body
    ).encode()
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("[Content_Types].xml", "<Types/>")
        z.writestr("_rels/.rels", "<Relationships/>")
        z.writestr("word/document.xml", xml)


class ThaiEvalTests(unittest.TestCase):
    def test_normalize(self):
        self.assertEqual(NORMALIZATION_VERSION, "thai-norm/1")
        self.assertEqual(normalize_text("ＡＢＣ１２３"), "abc123")
        self.assertEqual(normalize_text("a  \t\n b", "strict"), "a b")
        self.assertEqual(normalize_text("a  \t\n b"), "ab")
        self.assertEqual(normalize_text("๒๕๐๓"), "2503")
        self.assertEqual(normalize_text("กรุงเทพฯ ๆ ผมชื่อ"), "กรุงเทพฯๆผมชื่อ")
        self.assertEqual(normalize_text("a.,!?()", "strict"), "a.,!?()")
        self.assertEqual(normalize_text("a.,!?()"), "a")
        with self.assertRaises(ValueError):
            normalize_text("x", "bad")

    def test_cer_known_values(self):
        for ref, hyp, s, d, i in [
            ("abc", "abc", 0, 0, 0),
            ("abc", "abd", 1, 0, 0),
            ("abc", "ab", 0, 1, 0),
            ("abc", "abcd", 0, 0, 1),
            ("abc", "", 0, 3, 0),
            ("กิน", "กัน", 1, 0, 0),
        ]:
            result = levenshtein(ref, hyp)
            self.assertEqual(
                (result["substitutions"], result["deletions"], result["insertions"]),
                (s, d, i),
            )
            self.assertEqual(result["distance"], s + d + i)
        self.assertEqual(len("กิน"), 3)
        self.assertIsNone(levenshtein("", "abc")["cer"])

    def test_docx_extraction(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "r.docx")
            make_docx(
                path,
                [
                    "Interview 1",
                    "Question: เว้",
                    "ผู้ให้สัมภาษณ์: ทดสอบ //ชี้รูป(นาที 2.16 )// ต่อ",
                    "พูดเกี่ยวกับรูปภาพ นาที 2.51",
                    "Question:: แนะนำ",
                    "-จบคลิป-",
                    "Interview 2",
                    "Question: ทดสอบ (นาที2.15)",
                    "ผู้ให้สัมภาษณ์: เขาบอกว่า (อันนี้จริง)",
                ],
            )
            data = extract_reference(path)
            units = data["units"]
            self.assertEqual([u["index"] for u in units], list(range(9)))
            self.assertEqual([u["kind"] for u in units][0], "section_heading")
            self.assertEqual(units[3]["kind"], "photo_note")
            self.assertEqual(units[5]["kind"], "clip_end")
            self.assertEqual(units[1]["speaker_role"], "interviewer")
            self.assertEqual(units[2]["speaker_role"], "unknown")
            self.assertEqual(
                DEFAULT_SPEAKER_ROLES, {"question": "interviewer", "q": "interviewer"}
            )
            self.assertEqual(units[7]["time_markers"][0]["section"], "Interview 2")
            self.assertNotIn("ชี้รูป", units[2]["source_text"])
            self.assertIn("(อันนี้จริง)", units[8]["source_text"])
            self.assertTrue(data["kept_parentheticals"])

    def test_hypothesis_and_discovery(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = os.path.join(tmp, "x.raw.json")
            Path(p).write_text(
                '{"segments":[{"text":"ก"},{"text":"ข"}]}', encoding="utf-8"
            )
            self.assertEqual(load_hypothesis(p)["text"], "ก ข")
            for name, content in [("bad", "{"), ("array", "[]"), ("none", "{}")]:
                q = os.path.join(tmp, name)
                Path(q).write_text(content)
                with self.assertRaises(HypothesisError):
                    load_hypothesis(q)
            for name in ("a", "b", "empty"):
                os.mkdir(os.path.join(tmp, name))
            Path(os.path.join(tmp, "a", "a.raw.json")).write_text('{"text":"x"}')
            Path(os.path.join(tmp, "b", "b.raw.json")).write_text('{"text":"x"}')
            self.assertEqual([r["model"] for r in discover_runs(tmp)], ["a", "b"])

    def test_alignment_and_cross_check(self):
        units = [
            {
                "index": i,
                "kind": "utterance",
                "source_text": "ทดสอบข้อความ" + chr(0x0E01 + i) * 8 + "ภาษาไทย",
                "time_markers": (
                    [{"seconds": 700, "section": "Interview 1"}] if i == 7 else []
                ),
            }
            for i in range(20)
        ]
        hyp = "".join(u["source_text"] for u in units[7:13])
        result = estimate_span(units, hyp)
        self.assertLessEqual(abs(result["start_index"] - 7), 1)
        self.assertGreater(result["score"], 0.5)
        self.assertTrue(cross_check_time_markers(units, 7, 12, 600, 300)["agrees"])
        self.assertFalse(cross_check_time_markers(units, 7, 12, 0, 100)["agrees"])
        self.assertEqual(estimate_span(units, "ฮฮฮฮฮฮ")["confidence"], "low")

    def test_glossary_manifest_and_cli(self):
        glossary = load_glossary("tools/thai_eval/data/glossary-example.json")
        self.assertTrue(find_terms("วัด", "วัด", glossary)[0]["exact_match"])
        with tempfile.TemporaryDirectory() as tmp:
            f = os.path.join(tmp, "x")
            Path(f).write_bytes(b"abc")
            self.assertEqual(sha256_file(f), hashlib.sha256(b"abc").hexdigest())
            out = os.path.join(tmp, "x.json")
            write_json(out, {"x": "ไทย"})
            self.assertEqual(Path(out).read_bytes()[:1], b"{")
            self.assertTrue(Path(out).read_bytes().endswith(b"\n"))
            manifest = build_manifest(reference={"source": "x"})
            self.assertNotIn(os.path.expanduser("~"), json.dumps(manifest))
            docx = os.path.join(tmp, "x.docx")
            make_docx(docx, ["Interview 1", "Question: ทดสอบ"])
            od = os.path.join(tmp, "out")
            run = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "tools.thai_eval",
                    "extract-reference",
                    "--docx",
                    docx,
                    "--out-dir",
                    od,
                ],
                capture_output=True,
                text=True,
            )
            self.assertEqual(run.returncode, 0, run.stderr)
            hyp = os.path.join(tmp, "h.raw.json")
            Path(hyp).write_text('{"text":"ทดสอบ"}')
            run = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "tools.thai_eval",
                    "evaluate",
                    "--reference-json",
                    os.path.join(od, "reference.units.json"),
                    "--hypothesis",
                    hyp,
                    "--model",
                    "test",
                    "--out-dir",
                    od,
                ],
                capture_output=True,
                text=True,
            )
            self.assertEqual(run.returncode, 0, run.stderr)
            self.assertIn("model=test", run.stdout)

    def test_cer_edge_cases_and_alignment(self):
        expected = [0.0, 1 / 3, 1 / 3, 1 / 3, 1.0, 1 / 3]
        cases = [
            ("abc", "abc"),
            ("abc", "abd"),
            ("abc", "ab"),
            ("abc", "abcd"),
            ("abc", ""),
            ("กิน", "กัน"),
        ]
        for (reference, hypothesis), cer in zip(cases, expected):
            self.assertEqual(levenshtein(reference, hypothesis)["cer"], cer)
        empty = levenshtein("", "abc")
        self.assertIsNone(empty["cer"])
        self.assertEqual(empty["error"], "empty reference")
        self.assertEqual(levenshtein("abc", "")["cer"], 1.0)
        with self.assertRaises(ValueError):
            levenshtein("a" * 5001, "b" * 5000, with_alignment=True)
        rendered = format_alignment(
            levenshtein("abc", "adc", with_alignment=True)["alignment"]
        )
        self.assertIn("REF abc", rendered)
        self.assertIn("HYP adc", rendered)
        self.assertIn(" ^ ", rendered)

    def test_normalization_preserves_thai_marks_and_symbols(self):
        tone = "ก่า"
        self.assertEqual(normalize_text(tone, "strict"), tone)
        self.assertEqual(normalize_text(tone), tone)
        self.assertIn("ๆ", normalize_text("ๆ"))
        self.assertIn("ฯ", normalize_text("กรุงเทพฯ"))

    def test_span_evidence_and_candidates(self):
        units = []
        for index in range(20):
            units.append(
                {
                    "index": index,
                    "kind": "utterance",
                    "source_text": "ภาษาไทย" + chr(0x0E01 + index) * 8,
                    "time_markers": [],
                }
            )
        units[10]["time_markers"] = [{"seconds": 700, "section": "Interview 1"}]
        units.append(
            {
                "index": 11,
                "kind": "photo_note",
                "source_text": "",
                "time_markers": [{"seconds": 893, "section": "Interview 1"}],
            }
        )
        hypothesis = "".join(
            unit["source_text"] for unit in units[7:13] if unit["kind"] == "utterance"
        )
        result = estimate_span(
            units, hypothesis, clip_offset_seconds=600, clip_duration_seconds=300
        )
        self.assertLessEqual(abs(result["start_index"] - 7), 1)
        self.assertGreaterEqual(result["end_index"], 12)
        self.assertEqual(result["confidence"], "high")
        self.assertIn("time-markers", result["confidence_basis"])
        self.assertEqual(result["time_marker_span"]["last_seconds"], 893)
        starts = [candidate["start_index"] for candidate in result["candidates"]]
        self.assertTrue(all(abs(a - b) >= 5 for a, b in zip(starts, starts[1:])))

    def test_glossary_context_and_misses(self):
        glossary = {
            "schema_version": 1,
            "terms": [
                {"id": "term", "source_text": "วัด", "category": "place"},
                {"id": "absent", "source_text": "จังหวัด", "category": "place"},
            ],
        }
        reports = find_terms("คำ วัด อยู่", "ไม่เกี่ยว", glossary, "คำ วัด อยู่")
        self.assertEqual(len(reports), 1)
        self.assertIsNone(reports[0]["hypothesis_candidate"])
        self.assertEqual(reports[0]["reference_context"], "คำ วัด อยู่")
        exact = find_terms("วัด", "วัด", glossary)
        self.assertEqual(exact[0]["edit_distance"], 0)

    def test_discovery_json_and_force(self):
        with tempfile.TemporaryDirectory() as tmp:
            empty = os.path.join(tmp, "empty")
            os.mkdir(empty)
            self.assertEqual(discover_runs(empty), [])
            run_dir = os.path.join(tmp, "model")
            os.mkdir(run_dir)
            raw = os.path.join(run_dir, "model.raw.json")
            meta = os.path.join(run_dir, "model.meta.json")
            Path(raw).write_text('{"text":"ทดสอบ"}', encoding="utf-8")
            self.assertIsNone(discover_runs(tmp)[0]["meta_json"])
            Path(meta).write_text('{"input":{"name":"clip.m4a"}}', encoding="utf-8")
            discovered = discover_runs(tmp)[0]
            self.assertEqual(discovered["meta_json"], meta)
            self.assertEqual(discovered["audio_name"], "clip.m4a")
            reference = os.path.join(tmp, "reference.json")
            write_json(
                reference,
                {"units": [{"index": 0, "kind": "utterance", "source_text": "ทดสอบ"}]},
            )
            out_dir = os.path.join(tmp, "out")
            command = [
                sys.executable,
                "-m",
                "tools.thai_eval",
                "evaluate",
                "--reference-json",
                reference,
                "--hypothesis",
                raw,
                "--model",
                "model",
                "--out-dir",
                out_dir,
            ]
            self.assertEqual(
                subprocess.run(command, capture_output=True, text=True).returncode, 0
            )
            denied = subprocess.run(command, capture_output=True, text=True)
            self.assertEqual(denied.returncode, 1)
            self.assertIn("use --force", denied.stderr)
            self.assertEqual(
                subprocess.run(
                    command + ["--force"], capture_output=True, text=True
                ).returncode,
                0,
            )

    def test_strict_text_preserves_turn_separator(self):
        from tools.thai_eval.cli import _text

        reference = {
            "units": [
                {"index": 0, "kind": "utterance", "source_text": "first"},
                {"index": 1, "kind": "utterance", "source_text": "second"},
            ]
        }
        self.assertEqual(_text(reference, None, "strict"), "first second")
        self.assertEqual(_text(reference, None, "evaluation"), "firstsecond")

    def test_baseline_manifest_glossary_and_bom(self):
        with tempfile.TemporaryDirectory() as tmp:
            reference = os.path.join(tmp, "reference.json")
            write_json(
                reference,
                {
                    "source": "reference.docx",
                    "source_sha256": "source",
                    "units": [
                        {"index": 80, "kind": "utterance", "source_text": "วัด"},
                        {"index": 81, "kind": "utterance", "source_text": "จังหวัด"},
                    ],
                },
            )
            runs = os.path.join(tmp, "runs")
            os.mkdir(runs)
            for model, text in (("one", "วัด"), ("two", "จังหวัด")):
                directory = os.path.join(runs, model)
                os.mkdir(directory)
                Path(os.path.join(directory, model + ".raw.json")).write_text(
                    json.dumps({"text": text}), encoding="utf-8"
                )
            audio = os.path.join(tmp, "clip.m4a")
            parent = os.path.join(tmp, "parent.m4a")
            Path(audio).write_bytes(b"clip")
            Path(parent).write_bytes(b"parent")
            location = os.path.join(tmp, "location.json")
            write_json(
                location,
                {"offset_seconds": 12.5, "method": "envelope-xcorr", "score": 0.9},
            )
            glossary = os.path.join(tmp, "glossary.json")
            write_json(
                glossary,
                {
                    "schema_version": 1,
                    "terms": [{"id": "wat", "source_text": "วัด", "category": "place"}],
                },
            )
            span_json = os.path.join(tmp, "span.json")
            write_json(
                span_json,
                {
                    "start_index": 80,
                    "end_index": 81,
                    "method": "char-ngram-dice",
                    "confidence": "high",
                    "score": 0.9,
                    "margin": 0.1,
                },
            )
            out = os.path.join(tmp, "out")
            command = [
                sys.executable,
                "-m",
                "tools.thai_eval",
                "evaluate-baseline",
                "--reference-json",
                reference,
                "--span",
                "80:81",
                "--span-json",
                span_json,
                "--runs-dir",
                runs,
                "--out-dir",
                out,
                "--audio",
                audio,
                "--parent-audio",
                parent,
                "--clip-location-json",
                location,
                "--glossary",
                glossary,
            ]
            completed = subprocess.run(command, capture_output=True, text=True)
            self.assertEqual(completed.returncode, 0, completed.stderr)
            manifest = json.loads(
                Path(os.path.join(out, "evaluation.manifest.json")).read_text()
            )
            self.assertEqual(manifest["audio"]["sha256"], sha256_file(audio))
            self.assertEqual(manifest["audio"]["parent"]["sha256"], sha256_file(parent))
            self.assertEqual(manifest["audio"]["parent"]["offset_seconds"], 12.5)
            self.assertEqual(manifest["reference"]["span_confidence"], "high")
            self.assertEqual(manifest["reference"]["span_score"], 0.9)
            report = json.loads(
                Path(os.path.join(out, "glossary-report.json")).read_text()
            )
            self.assertEqual(
                [item["model"] for item in report["models"]], ["one", "two"]
            )
            self.assertEqual(
                Path(os.path.join(out, "summary.md")).read_bytes()[:3], b"\xef\xbb\xbf"
            )
