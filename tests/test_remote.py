import io
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import MagicMock, patch

import common  # noqa: F401

from cliproom import remote
from cliproom.cli import main
from cliproom.common import Problem, dump
from cliproom.evaluate import analyze
from cliproom.registry import Registry
from cliproom.share import share
from cliproom.tables import table


def reply(label="1"):
    return {
        "status": "completed",
        "output": [
            {"type": "reasoning"},
            {
                "type": "message",
                "content": [
                    {"type": "output_text", "text": dump({"label": label}).decode()}
                ],
            },
        ],
        "usage": {"input_tokens": 14, "output_tokens": 5},
    }


class Base(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.registry = Registry(self.base / "custom")
        self.registry.init()
        self.prompt = self.registry.resolve()
        self.fixture = analyze(
            table(
                b"title,label,id\nHeadline,1,PRIVATE-ID\nSecond,0,PA2\nThird,1,PA3",
                "a.csv",
            ),
            {},
        )
        self.args = (
            self.fixture["records"],
            self.fixture["dataset"],
            self.prompt,
            remote.DEFAULT_MODEL,
            self.base,
        )
        self.sender = MagicMock(side_effect=lambda *_: reply())
        env = patch.dict(os.environ, {"OPENAI_API_KEY": "fixture-only"}, clear=True)
        env.start()
        self.addCleanup(env.stop)

    def predict(self, count=3, **kw):
        return remote.run(
            *self.args, send=self.sender, max_requests=count, allow=True, **kw
        )


class Prompts(Base):
    def test_copy_and_rollback(self):
        src = self.base / "draft.md"
        src.write_bytes(b"version 3\r\n")
        self.assertEqual(
            self.registry.publish("auto-binary", src, activate=True), "auto-binary@3"
        )
        src.write_bytes(b"changed without publishing")
        self.assertEqual(self.registry.resolve()["text"], "version 3\n")
        self.assertEqual(self.registry.activate(None), "auto-binary@2")
        self.assertEqual(self.registry.activate("auto-binary"), "auto-binary@3")
        self.assertEqual(self.registry.activate("ko-baseline"), "ko-baseline@1")
        self.assertRaises(Problem, self.registry.activate, None)

    def test_safeguards(self):
        folder = self.registry.base
        self.assertRaises(Problem, self.registry.init)
        for name in ("../x", "auto-binary@1", "a.b", "active", "foo/bar"):
            self.assertRaises(
                Problem, self.registry.publish, name, folder / "manifest.json"
            )
        for ref in ("missing", "ko-baseline@999", "a@1@2", "auto-binary@0"):
            self.assertRaises(Problem, self.registry.resolve, ref)
        (folder / "versions/auto-binary-2.md").write_bytes(b"edited")
        self.assertRaises(Problem, self.registry.resolve)

    def test_transaction(self):
        current = self.registry.manifest()
        with patch.object(self.registry, "save", side_effect=OSError):
            self.assertRaises(
                OSError,
                self.registry.publish,
                "new",
                self.registry.base / "versions/ko-baseline-1.md",
            )
        self.assertFalse((self.registry.base / "versions/new-1.md").exists())
        self.assertEqual(self.registry.manifest(), current)
        with self.registry.editing():
            self.assertRaises(Problem, self.registry.activate, None)

    def test_manifest_traversal(self):
        m = self.registry.manifest()
        m["items"][0]["path"] = "../outside.md"
        self.registry.save(m)
        self.assertRaises(Problem, self.registry.resolve)


class Provider(Base):
    def test_opt_in(self):
        self.assertRaises(
            Problem, remote.run, *self.args, send=self.sender, max_requests=3
        )
        self.assertRaises(Problem, self.predict, 5001)
        self.assertRaises(Problem, self.predict, 0)
        with patch.dict(os.environ, {}, clear=True):
            self.assertRaises(Problem, self.predict)
        self.sender.assert_not_called()

    def test_quota_and_resume(self):
        self.assertRaises(Problem, self.predict, 1)
        self.assertEqual(self.sender.call_count, 1)
        got = self.predict(2)
        self.assertEqual(got["options"]["calls"], 3)
        self.assertEqual(self.sender.call_count, 3)
        again = self.predict()
        self.assertEqual(again, got)
        self.assertEqual(self.sender.call_count, 3)
        self.assertEqual(got["options"]["reported_tokens"], {"input": 42, "output": 15})
        body, key = self.sender.call_args_list[0].args
        self.assertEqual(key, "fixture-only")
        self.assertEqual(body["input"], "[기사]\n\n제목: Headline\n\n내용: ")
        self.assertNotIn("PRIVATE-ID", str(body))
        self.assertFalse(body["store"])
        self.assertTrue(body["text"]["format"]["strict"])
        file = (self.base / "progress.jsonl").read_text()
        for marker in (
            "PRIVATE-ID",
            "Headline",
            "fixture-only",
            self.prompt["text"][:16],
        ):
            self.assertNotIn(marker, file)

    def test_confirm_after_timeout(self):
        self.sender.side_effect = [
            reply("0"),
            Problem("통신 오류"),
            reply("1"),
            reply("0"),
        ]
        self.assertRaises(Problem, self.predict)
        self.assertRaisesRegex(Problem, "retry-uncertain", self.predict)
        self.assertEqual(self.sender.call_count, 2)
        result = self.predict(retry=True)
        self.assertEqual([r["value"] for r in result["answers"]], [0, 1, 0])
        self.assertEqual(result["options"]["calls"], 4)

    def test_torn_checkpoint(self):
        self.assertRaises(Problem, self.predict, 1)
        p = self.base / "progress.jsonl"
        p.write_bytes(p.read_bytes().rstrip())
        self.assertRaises(Problem, self.predict)
        self.assertEqual(self.sender.call_count, 1)

    def test_no_implicit_remote_or_legacy_parameters(self):
        with (
            redirect_stderr(io.StringIO()),
            redirect_stdout(io.StringIO()),
            patch.object(remote, "run") as fn,
        ):
            self.assertEqual(main(["run", "--provider", "openai"]), 2)
            self.assertEqual(main(["run", "--allow-send", "--max-requests", "1"]), 2)
            self.assertEqual(main(["run", "--output-dir", str(self.base / "new")]), 0)
            self.assertRaises(SystemExit, main, ["run", "--temperature", "0.5"])
        fn.assert_not_called()

    def test_changed_settings(self):
        self.assertRaises(Problem, self.predict, 1)
        self.args[2]["sha"] = "0" * 64
        self.assertRaises(Problem, self.predict)
        self.args[0][0]["title"] = "another"
        self.assertRaises(Problem, self.predict)
        self.assertEqual(self.sender.call_count, 1)

    def test_overlapping_run(self):
        with remote.hold(self.base):
            self.assertRaises(Problem, self.predict)
        self.sender.assert_not_called()

    def test_invalid_refusal_and_truncation(self):
        self.assertEqual(remote.interpret(reply("0"))["value"], 0)
        for data in (
            None,
            [],
            reply(False),
            reply("2"),
            reply(1),
            reply(""),
            reply("0 "),
            reply() | {"status": "incomplete"},
            reply()
            | {"output": [{"type": "message", "content": [{"type": "refusal"}]}]},
            {"status": "completed", "output": reply()["output"] * 2},
        ):
            self.assertIsNone(remote.interpret(data)["value"])

    @patch("cliproom.remote.http.client.HTTPSConnection")
    def test_transport_no_retries_or_redirects(self, host):
        conn = host.return_value
        response = conn.getresponse.return_value
        for status in (307, 401, 403, 404, 429, 500):
            response.status = status
            self.assertRaises(Problem, remote.request, {}, "example")
        response.status = 200
        response.read.return_value = dump(reply())
        self.assertEqual(remote.request({}, "example"), reply())
        self.assertEqual(conn.request.call_count, 7)
        self.assertEqual(host.call_args.args, ("api.openai.com",))
        self.assertEqual(conn.request.call_args.args, ("POST", "/v1/responses"))
        self.assertEqual(conn.close.call_count, 7)


class Wandb(Base):
    def test_only_aggregates(self):
        sdk = MagicMock()
        values = share(self.fixture, self.base, sdk=sdk)
        self.assertTrue(all(type(v) in (int, float) for v in values.values()))
        self.assertEqual(sdk.init.call_args.kwargs["mode"], "offline")
        self.assertTrue(sdk.Settings.call_args.kwargs["disable_git"])
        self.assertFalse(sdk.Settings.call_args.kwargs["save_code"])
        recorded = str(sdk.mock_calls)
        self.assertNotIn("PRIVATE-ID", recorded)
        self.assertNotIn("Headline", recorded)
        self.assertNotIn("log_artifact", recorded)

    def test_opt_in(self):
        sdk = MagicMock()
        self.assertRaises(Problem, share, self.fixture, self.base, True, True, sdk)
        os.environ["WANDB_API_KEY"] = "fixture-only"
        self.assertRaises(Problem, share, self.fixture, self.base, True, False, sdk)
        sdk.init.assert_not_called()
        share(self.fixture, self.base, True, True, sdk)
        self.assertEqual(sdk.init.call_args.kwargs["mode"], "online")
