"""Replace small text files without risking the previous contents."""

import contextlib
import errno
import os
import pathlib
import secrets
import stat


class UnencodableTextError(ValueError):
    """Raised when text cannot be encoded as UTF-8.

    The message is plain ASCII, so it can be printed even though the text it
    describes cannot.
    """


def encode_utf8(text: str) -> bytes:
    """Encode `text` as UTF-8, naming the offending line when that fails.

    A lone surrogate is the only thing UTF-8 cannot encode. Python uses one to
    represent each undecodable byte of a file name that is not valid UTF-8.
    """
    try:
        return text.encode("utf-8")
    except UnicodeEncodeError as error:
        line_start = text.rfind("\n", 0, error.start) + 1
        line_end = text.find("\n", error.start)
        line = text[line_start:] if line_end == -1 else text[line_start:line_end]
        raise UnencodableTextError(
            f"value cannot be encoded as UTF-8: {ascii(line)}"
        ) from error


def _copy_ownership_and_mode(descriptor: int, existing: os.stat_result) -> None:
    """Give a new file the owner, group and mode of the file it will replace.

    Restoring ownership is best effort, because only root can give a file to
    another user. Group and owner are set separately so that failing to set
    one does not lose the other. If the group cannot be restored, the group
    permissions are dropped instead of being granted to a different group.
    """
    for uid, gid in ((-1, existing.st_gid), (existing.st_uid, -1)):
        with contextlib.suppress(OSError):
            os.fchown(descriptor, uid, gid)
    mode = stat.S_IMODE(existing.st_mode)
    if os.fstat(descriptor).st_gid != existing.st_gid:
        mode &= ~stat.S_IRWXG
    os.fchmod(descriptor, mode)


def replace_file(path: pathlib.Path, data: bytes) -> None:
    """Make `data` the contents of `path`, or leave `path` untouched.

    The data goes to a temporary file in the same directory, which is then
    renamed over `path`. An existing file keeps its mode, owner and group as
    far as `_copy_ownership_and_mode` can restore them; hard links, ACLs and
    extended attributes are not carried over. A new file gets the usual
    umask-derived mode. The caller must have rejected a symlink at `path`,
    because the rename would replace the link itself.
    """
    try:
        existing = path.stat()
    except FileNotFoundError:
        existing = None
    # A rename needs only directory permission, so without this check it would
    # silently replace a file the user has made read-only.
    if existing is not None and not os.access(path, os.W_OK):
        raise PermissionError(errno.EACCES, os.strerror(errno.EACCES), str(path))

    temporary_path = path.with_name(f".{path.name}.{secrets.token_hex(8)}.tmp")
    # Keep a replacement private until it has the original's permissions.
    descriptor = os.open(
        temporary_path,
        os.O_WRONLY | os.O_CREAT | os.O_EXCL,
        0o666 if existing is None else 0o600,
    )
    try:
        with os.fdopen(descriptor, "wb") as temporary_file:
            if existing is not None:
                _copy_ownership_and_mode(temporary_file.fileno(), existing)
            temporary_file.write(data)
            temporary_file.flush()
            os.fsync(temporary_file.fileno())
        os.replace(temporary_path, path)
    except BaseException:
        with contextlib.suppress(OSError):
            temporary_path.unlink()
        raise
