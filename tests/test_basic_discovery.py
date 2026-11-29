"""Unit tests for the Greengrass discovery client (greengrass/thing1/run/basicDiscovery.py).

Run from the repository root with:  python3 -m unittest discover -s tests -v
The AWS IoT Device SDK must be installed (see requirements-dev.txt). No network access is needed.
"""
import importlib.util
import io
import json
import os
import shutil
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest import mock

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), os.pardir))
THING1_SCRIPT = os.path.join(REPO_ROOT, "greengrass", "thing1", "run", "basicDiscovery.py")
THING2_SCRIPT = os.path.join(REPO_ROOT, "greengrass", "thing2", "run", "basicDiscovery.py")


def load_module(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


discovery = load_module(THING1_SCRIPT, "basicDiscovery_thing1")


class FakeClient:
    def __init__(self):
        self.published = []

    def publish(self, topic, payload, qos):
        self.published.append((topic, json.loads(payload), qos))


class BuildMessageTest(unittest.TestCase):
    def test_payload_contains_message_and_sequence(self):
        payload = json.loads(discovery.build_message("Hi", 7))
        self.assertEqual(payload, {"message": "Hi", "sequence": 7})


class ParserTest(unittest.TestCase):
    def setUp(self):
        self.parser = discovery.build_parser()

    def test_defaults(self):
        args = self.parser.parse_args(["-e", "host", "-r", "ca.pem"])
        self.assertEqual(args.mode, "both")
        self.assertEqual(args.interval, 1.0)
        self.assertEqual(args.count, 0)
        self.assertEqual(args.qos, 0)
        self.assertEqual(args.topic, "sdk/test/Python")

    def test_new_options_are_parsed(self):
        args = self.parser.parse_args(["-e", "h", "-r", "ca", "-i", "0.5", "-C", "3", "-q", "1", "-m", "publish"])
        self.assertEqual((args.interval, args.count, args.qos, args.mode), (0.5, 3, 1, "publish"))

    def test_unknown_mode_is_rejected(self):
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            self.parser.parse_args(["-e", "h", "-r", "ca", "-m", "bogus"])

    def test_qos_outside_allowed_values_is_rejected(self):
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            self.parser.parse_args(["-e", "h", "-r", "ca", "-q", "2"])


class ValidateArgsTest(unittest.TestCase):
    def setUp(self):
        self.parser = discovery.build_parser()
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir)
        self.ca = self._touch("root-ca.pem")
        self.cert = self._touch("thing.cert.pem")
        self.key = self._touch("thing.private.key")

    def _touch(self, name):
        path = os.path.join(self.dir, name)
        with open(path, "w") as f:
            f.write("x")
        return path

    def _args(self, *extra):
        base = ["-e", "host", "-r", self.ca, "-c", self.cert, "-k", self.key]
        return self.parser.parse_args(base + list(extra))

    def _assert_rejected(self, args):
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            discovery.validate_args(self.parser, args)

    def test_valid_arguments_pass(self):
        discovery.validate_args(self.parser, self._args())

    def test_missing_certificate_is_rejected(self):
        args = self.parser.parse_args(["-e", "host", "-r", self.ca, "-k", self.key])
        self._assert_rejected(args)

    def test_missing_file_is_rejected(self):
        args = self.parser.parse_args(["-e", "host", "-r", os.path.join(self.dir, "nope"),
                                       "-c", self.cert, "-k", self.key])
        self._assert_rejected(args)

    def test_negative_interval_is_rejected(self):
        self._assert_rejected(self._args("-i", "-1"))

    def test_negative_count_is_rejected(self):
        self._assert_rejected(self._args("-C", "-2"))


class PersistGroupCaTest(unittest.TestCase):
    def test_writes_ca_into_directory(self):
        directory = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, directory)
        path = discovery.persist_group_ca("group-1", "PEM DATA", os.path.join(directory, "groupCA"))
        self.assertTrue(path.startswith(os.path.join(directory, "groupCA", "group-1_CA_")))
        self.assertTrue(path.endswith(".crt"))
        with open(path) as f:
            self.assertEqual(f.read(), "PEM DATA")

    def test_each_call_creates_a_new_file(self):
        directory = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, directory)
        first = discovery.persist_group_ca("g", "a", directory)
        second = discovery.persist_group_ca("g", "b", directory)
        self.assertNotEqual(first, second)


class PublishLoopTest(unittest.TestCase):
    def test_publishes_count_messages_with_increasing_sequence(self):
        client = FakeClient()
        sleeps = []
        with redirect_stdout(io.StringIO()):
            sent = discovery.publish_loop(client, "t/1", "hello", 1, 0.25, 3, sleep=sleeps.append)
        self.assertEqual(sent, 3)
        self.assertEqual([p[1]["sequence"] for p in client.published], [0, 1, 2])
        self.assertTrue(all(p[0] == "t/1" and p[1]["message"] == "hello" and p[2] == 1
                            for p in client.published))
        # No sleep after the last message
        self.assertEqual(sleeps, [0.25, 0.25])

    def test_single_message_does_not_sleep(self):
        client = FakeClient()
        sleeps = []
        with redirect_stdout(io.StringIO()):
            discovery.publish_loop(client, "t", "m", 0, 5, 1, sleep=sleeps.append)
        self.assertEqual(len(client.published), 1)
        self.assertEqual(sleeps, [])


class CopiesTest(unittest.TestCase):
    def test_thing1_and_thing2_scripts_are_identical(self):
        with open(THING1_SCRIPT) as a, open(THING2_SCRIPT) as b:
            self.assertEqual(a.read(), b.read(), "keep both copies of basicDiscovery.py in sync")


if __name__ == "__main__":
    unittest.main()
