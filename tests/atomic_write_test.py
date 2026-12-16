import errno
import os
import pathlib
import stat
import tempfile
import unittest
from unittest import mock

from taurworks import atomic_write


class EncodeUtf8Test(unittest.TestCase):
    def test_encodes_ordinary_and_non_ascii_text(self):
        self.assertEqual(atomic_write.encode_utf8("café\n"), "café\n".encode("utf-8"))

    def test_refuses_lone_surrogate_with_printable_message(self):
        with self.assertRaises(atomic_write.UnencodableTextError) as context:
            atomic_write.encode_utf8('first = 1\nroot = "sub\udcff"\nlast = 2\n')
        message = str(context.exception)
        self.assertTrue(message.isascii())
        self.assertIn('root = "sub\\udcff"', message)
        self.assertNotIn("first", message)
        self.assertNotIn("last", message)


class ReplaceFileTest(unittest.TestCase):
    def setUp(self):
        temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(temp_dir.cleanup)
        self.directory = pathlib.Path(temp_dir.name)
        self.path = self.directory / "config.toml"

    def _assert_only_file_is(self, contents):
        self.assertEqual(self.path.read_bytes(), contents)
        self.assertEqual(list(self.directory.iterdir()), [self.path])

    def test_creates_new_file_with_umask_derived_mode(self):
        previous_umask = os.umask(0o027)
        try:
            atomic_write.replace_file(self.path, b"new\n")
        finally:
            os.umask(previous_umask)
        self._assert_only_file_is(b"new\n")
        self.assertEqual(stat.S_IMODE(self.path.stat().st_mode), 0o640)

    def test_replaces_contents_and_keeps_mode(self):
        for mode in (0o600, 0o644, 0o664):
            with self.subTest(mode=oct(mode)):
                self.path.write_bytes(b"old\n")
                self.path.chmod(mode)
                atomic_write.replace_file(self.path, b"new\n")
                self._assert_only_file_is(b"new\n")
                self.assertEqual(stat.S_IMODE(self.path.stat().st_mode), mode)

    def test_replacement_is_private_until_permissions_are_copied(self):
        self.path.write_bytes(b"old\n")
        self.path.chmod(0o644)
        with mock.patch.object(atomic_write.os, "open", wraps=os.open) as opened:
            atomic_write.replace_file(self.path, b"new\n")
        self.assertEqual(opened.call_args.args[2], 0o600)

    def _replace_with_ownership(self, fchown, resulting_gid):
        """Replace a 0660 file owned by 1234:5678, faking only ownership calls."""
        self.path.write_bytes(b"old\n")
        self.path.chmod(0o660)
        existing = mock.Mock(st_uid=1234, st_gid=5678, st_mode=0o100660)
        descriptor = os.open(self.path, os.O_WRONLY)
        try:
            with (
                mock.patch.object(
                    atomic_write.os, "fchown", side_effect=fchown
                ) as set_,
                mock.patch.object(
                    atomic_write.os,
                    "fstat",
                    return_value=mock.Mock(st_gid=resulting_gid),
                ),
            ):
                atomic_write._copy_ownership_and_mode(descriptor, existing)
        finally:
            os.close(descriptor)
        calls = [call.args[1:] for call in set_.call_args_list]
        return calls, stat.S_IMODE(self.path.stat().st_mode)

    def test_restores_group_and_owner_when_permitted(self):
        calls, mode = self._replace_with_ownership(None, 5678)
        self.assertEqual(calls, [(-1, 5678), (1234, -1)])
        self.assertEqual(mode, 0o660)

    def test_keeps_group_when_owner_cannot_be_restored(self):
        def refuse_owner(descriptor, uid, gid):
            if uid != -1:
                raise PermissionError("not root")

        calls, mode = self._replace_with_ownership(refuse_owner, 5678)
        self.assertIn((-1, 5678), calls)
        self.assertEqual(mode, 0o660)

    def test_drops_group_access_when_group_cannot_be_restored(self):
        # EINVAL is what an unmapped id gives in a Linux user namespace.
        _, mode = self._replace_with_ownership(OSError(errno.EINVAL, "unmapped"), 20)
        self.assertEqual(mode, 0o600)

    def test_failed_write_keeps_previous_contents(self):
        self.path.write_bytes(b"old\n")
        # fsync runs after the data is written, like a disk filling up late.
        with mock.patch.object(atomic_write.os, "fsync", side_effect=OSError("full")):
            with self.assertRaisesRegex(OSError, "full"):
                atomic_write.replace_file(self.path, b"new\n")
        self._assert_only_file_is(b"old\n")

    def test_failed_replace_keeps_previous_contents(self):
        self.path.write_bytes(b"old\n")
        with mock.patch.object(atomic_write.os, "replace", side_effect=OSError("no")):
            with self.assertRaisesRegex(OSError, "no"):
                atomic_write.replace_file(self.path, b"new\n")
        self._assert_only_file_is(b"old\n")

    def test_interrupted_write_removes_temporary_file(self):
        self.path.write_bytes(b"old\n")
        with mock.patch.object(atomic_write.os, "fsync", side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                atomic_write.replace_file(self.path, b"new\n")
        self._assert_only_file_is(b"old\n")

    def test_refuses_unwritable_existing_file(self):
        self.path.write_bytes(b"old\n")
        # Patched rather than chmod'ed so the test also holds when run as root.
        with mock.patch.object(atomic_write.os, "access", return_value=False):
            with self.assertRaises(PermissionError):
                atomic_write.replace_file(self.path, b"new\n")
        self._assert_only_file_is(b"old\n")


if __name__ == "__main__":
    unittest.main()
