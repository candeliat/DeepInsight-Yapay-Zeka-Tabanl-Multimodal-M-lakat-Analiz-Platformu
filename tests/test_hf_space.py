"""Credential-free tests for bounded media and the explicit HF package manifest."""
import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parent.parent


def load_module(name, relative):
    spec = importlib.util.spec_from_file_location(name, ROOT / relative)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


probe = load_module("hf_probe", "deploy/huggingface/probe.py")
zero_runtime = load_module("hf_zero_runtime", "deploy/huggingface/zerogpu_runtime.py")
packager = load_module("hf_packager", "scripts/package_hf_space.py")
with patch.dict(sys.modules, {"package_hf_space": packager}):
    uploader = load_module("hf_uploader", "scripts/upload_hf_space.py")


def metadata(duration="10", format_name="mov,mp4,m4a,3gp,3g2,mj2", audio=True):
    return {"format": {"format_name": format_name, "duration": duration},
            "streams": [{"codec_type": "video"}] + ([{"codec_type": "audio"}] if audio else [])}


class MediaSafetyTests(unittest.TestCase):
    def test_sparse_whisper_metadata_is_not_moved_through_cuda_emulation(self):
        alignment = object()

        class Model:
            alignment_heads = alignment

            def to(self, device):
                if self.alignment_heads is not None:
                    raise NotImplementedError("Cannot access storage of SparseTensorImpl")
                self.device = device
                return self

        model = Model()
        self.assertIs(zero_runtime.move_whisper_to_cuda(model), model)
        self.assertEqual(model.device, "cuda")
        self.assertIs(model.alignment_heads, alignment)

    def test_sparse_metadata_restored_even_when_cuda_placement_fails(self):
        alignment = object()
        model = SimpleNamespace(alignment_heads=alignment)
        def fail(device):
            raise RuntimeError("CUDA unavailable")
        model.to = fail
        with self.assertRaises(RuntimeError):
            zero_runtime.move_whisper_to_cuda(model)
        self.assertIs(model.alignment_heads, alignment)

    def test_duration_is_finite_positive_and_bounded(self):
        for duration in [None, "nan", "inf", "-1", "0", "20.01", "unknown"]:
            with self.subTest(duration=duration), self.assertRaises(ValueError):
                probe.check_metadata(metadata(duration=duration))
        self.assertEqual(probe.check_metadata(metadata(duration="20")), (20.0, True))

    def test_playlists_and_missing_audio_are_rejected(self):
        for data in [metadata(format_name="hls"), metadata(format_name=""), metadata(audio=False)]:
            with self.subTest(data=data), self.assertRaises(ValueError):
                probe.check_metadata(data)

    def test_consent_language_and_file_limit_checked_before_decoding(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "sample.wav"
            path.write_bytes(b"sample")
            self.assertEqual(probe.validate_upload(str(path), True, "tr"), path)
            for consent, language in [(False, "tr"), (True, "xx")]:
                with self.assertRaises(ValueError):
                    probe.validate_upload(str(path), consent, language)
            with patch.object(probe, "MAX_BYTES", 2), self.assertRaises(ValueError):
                probe.validate_upload(str(path), True, "tr")
            path.write_bytes(b"")
            with self.assertRaises(ValueError):
                probe.validate_upload(str(path), True, "tr")

    def test_decode_uses_private_copy_and_disables_network_protocols(self):
        calls = []

        def run(command, **kwargs):
            calls.append((command, kwargs))
            return SimpleNamespace(stdout=json.dumps(metadata()))

        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "input with spaces.mp4"
            source.write_bytes(b"sample")
            work = Path(directory) / "work"
            work.mkdir()
            with patch.object(probe.subprocess, "run", side_effect=run):
                media, audio, duration, video = probe.prepare_media(source, work)
            self.assertEqual(media.read_bytes(), b"sample")
            self.assertEqual(media.parent, work)
            self.assertEqual(audio.parent, work)
            self.assertEqual((duration, video), (10.0, True))
            for command, options in calls:
                self.assertEqual(command[command.index("-protocol_whitelist") + 1], "file,pipe")
                self.assertTrue(options["check"])
                self.assertLessEqual(options["timeout"], 30)
                self.assertNotIn("shell", options)
            self.assertEqual(calls[-1][0][calls[-1][0].index("-t") + 1], "20")

    def test_invalid_metadata_does_not_start_decoding(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "input.mp4"
            source.write_bytes(b"sample")
            work = Path(directory) / "work"
            work.mkdir()
            with patch.object(probe.subprocess, "run", return_value=SimpleNamespace(
                stdout=json.dumps(metadata(duration="600")),
            )) as run, self.assertRaises(ValueError):
                probe.prepare_media(source, work)
            self.assertEqual(run.call_count, 1)

    def test_ffprobe_timeout_propagates_without_starting_decoder(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "input.mp4"
            source.write_bytes(b"sample")
            work = Path(directory) / "work"
            work.mkdir()
            with patch.object(probe.subprocess, "run", side_effect=subprocess.TimeoutExpired("ffprobe", 15)) as run:
                with self.assertRaises(subprocess.TimeoutExpired):
                    probe.prepare_media(source, work)
            self.assertEqual(run.call_count, 1)


class PackageTests(unittest.TestCase):
    def test_local_hf_settings_are_literal_and_only_allow_hf_keys(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            token = "hf_" + "a" * 30
            (root / ".env.huggingface.local").write_text(
                f'# local settings\nHF_TOKEN="{token}"\nHF_SPACE_ID=alice/demo\nOTHER_SECRET=ignored\n', encoding="utf-8-sig")
            self.assertEqual(uploader.load_local_hf_settings(root), {"HF_TOKEN": token, "HF_SPACE_ID": "alice/demo"})

    def test_api_manifest_includes_routes_and_excludes_environment_files(self):
        manifest = packager.api_files()
        self.assertIn("app/api/routes/auth.py", manifest)
        self.assertIn("app/core/deployment.py", manifest)
        self.assertEqual(manifest["analysis_ui.py"], "deploy/huggingface/app.py")
        self.assertEqual(manifest["serve.py"], "deploy/huggingface-api/serve.py")
        for target, source in manifest.items():
            self.assertFalse(any(part.startswith(".env") for part in Path(source).parts))
            self.assertFalse("temp_uploads" in source or ".artifacts" in source)

    def test_watch_uploads_changed_sources_and_redacts_remote_error(self):
        token, password = "hf_" + "a" * 30, "local-demo-password"
        runtime = SimpleNamespace(stage="RUNTIME_ERROR", hardware="zero-a10g",
                                  requested_hardware="zero-a10g",
                                  raw={"errorMessage": f"failed {token} {password}"})
        api = SimpleNamespace(get_space_runtime=lambda repo: runtime)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / ".artifacts").mkdir()
            with patch.object(uploader, "ROOT", root), \
                 patch.object(uploader, "source_fingerprint", return_value="new"), \
                 patch.object(uploader, "upload_sources") as upload, \
                 patch.object(uploader.time, "sleep", side_effect=KeyboardInterrupt):
                with self.assertRaises(KeyboardInterrupt):
                    uploader.watch_space(api, "alice/demo", token, password, "old")
            upload.assert_called_once_with(api, "alice/demo")
            content = (root / ".artifacts/hf-remote-status.json").read_text()
            self.assertNotIn(token, content)
            self.assertNotIn(password, content)
            self.assertEqual(json.loads(content)["stage"], "RUNTIME_ERROR")

    def test_token_shape_checked_locally_without_echoing_secret(self):
        valid = "hf_" + "a" * 30
        self.assertEqual(uploader.validate_token(" " + valid + " "), valid)
        for bad in ["hf", "my-token-name", "AWS_ACCESS_KEY_ID", "hf_short", valid + "\nAuthorization"]:
            with self.subTest(bad=bad), self.assertRaises(uploader.SetupError) as caught:
                uploader.validate_token(bad)
            if len(bad) > 3:
                self.assertNotIn(bad, str(caught.exception))

    def test_http_400_failure_log_never_records_response_or_token(self):
        error = RuntimeError("secret-value")
        error.response = SimpleNamespace(status_code=400, text="Authorization: Bearer secret-value")
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with patch.object(uploader, "ROOT", root):
                uploader.record_status("alice/demo", "authentication")
                uploader.record_failure(error)
            contents = (root / ".artifacts/hf-upload-status.json").read_text()
            self.assertNotIn("secret-value", contents)
            state = json.loads(contents)
            self.assertEqual(state["http_status"], 400)
            self.assertEqual(state["result"], "failed")
            self.assertEqual(state["stage"], "authentication")

    def test_uploader_shows_actionable_input_errors_without_library_secret_leaks(self):
        with self.assertRaises(uploader.SetupError) as caught:
            uploader.parse_space("https://huggingface.co/spaces/alice/demo/settings")
        self.assertIn("Files/Settings", uploader.error_message(caught.exception))
        self.assertNotIn("hf_secret", uploader.error_message(ValueError("Authorization: Bearer hf_secret")))
        http_error = RuntimeError("hf_secret")
        http_error.response = SimpleNamespace(status_code=403)
        self.assertIn("write", uploader.error_message(http_error))
        self.assertNotIn("hf_secret", uploader.error_message(http_error))

    def test_uploader_accepts_only_space_root_and_repo_names(self):
        for value in ["alice/demo", "https://huggingface.co/spaces/alice/demo/"]:
            self.assertEqual(uploader.parse_space(value), "alice/demo")
        for value in ["https://evil.example/spaces/alice/demo", "alice/demo/tree/main",
                      "https://huggingface.co/spaces/alice/demo/settings", "../demo", "alice/"]:
            with self.subTest(value=value), self.assertRaises(ValueError):
                uploader.parse_space(value)

    def test_archive_contains_only_explicit_files_even_when_source_has_secrets(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for source in packager.FILES.values():
                target = root / source
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(b"source")
            (root / "backend/.env").write_text("SUPABASE_KEY=do-not-package")
            with patch.object(packager, "ROOT", root):
                packager.package()
            with ZipFile(root / ".artifacts/deepinsight-hf-zerogpu.zip") as archive:
                self.assertEqual(set(archive.namelist()), set(packager.FILES) | {
                    "app/core/__init__.py", "app/services/__init__.py",
                })
                self.assertFalse(any("do-not-package" in archive.read(name).decode(errors="ignore")
                                     for name in archive.namelist()))

    def test_missing_source_fails_before_creating_artifact(self):
        with tempfile.TemporaryDirectory() as directory:
            with patch.object(packager, "ROOT", Path(directory)), self.assertRaises(FileNotFoundError):
                packager.package()
            self.assertFalse((Path(directory) / ".artifacts").exists())


if __name__ == "__main__":
    unittest.main()
