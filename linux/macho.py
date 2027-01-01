"""Bounded, read-only Mach-O and .app parsing. Input is untrusted and never executed."""
import os
import plistlib
import stat
import struct
from dataclasses import dataclass, field
from pathlib import Path

MAX_PLIST = 4 << 20
MAX_COMMANDS = 16 << 20
MAX_SLICES = 32  # Java class files share the universal magic but have a larger "count".

CPU = {7: "i386", 0x01000007: "x86_64", 12: "arm", 0x0100000C: "arm64",
       0x0200000C: "arm64_32", 18: "ppc", 0x01000012: "ppc64"}
FILETYPE = {1: "object", 2: "executable", 4: "core dump", 5: "preloaded", 6: "dynamic library",
            7: "dynamic linker", 8: "bundle/plug-in", 9: "library stub", 10: "debug symbols",
            11: "kernel extension", 12: "file set"}
PLATFORM = {1: "macOS", 2: "iOS", 3: "tvOS", 4: "watchOS", 5: "bridgeOS", 6: "Mac Catalyst",
            7: "iOS Simulator", 8: "tvOS Simulator", 9: "watchOS Simulator", 10: "DriverKit",
            11: "visionOS", 12: "visionOS Simulator"}
VERSION_MIN = {0x24: "macOS", 0x25: "iOS", 0x2F: "tvOS", 0x30: "watchOS"}
DYLIB = {0x0C: "required", 0x80000018: "weak", 0x8000001F: "re-export",
         0x20: "lazy", 0x80000023: "upward"}


class InspectError(Exception):
    """The input cannot be inspected; the message is shown to the user."""


@dataclass
class Library:
    path: str
    kind: str
    location: str = "unknown"  # system, bundled, missing or external

    @property
    def name(self):
        for part in self.path.split("/"):
            if part.endswith(".framework"):
                return part[:-len(".framework")]
        return self.path.rsplit("/", 1)[-1]


@dataclass
class Slice:
    arch: str
    filetype: str
    platform: str | None = None
    min_os: str | None = None
    sdk: str | None = None
    libraries: list = field(default_factory=list)
    rpaths: list = field(default_factory=list)
    encrypted: bool = False
    segments: list = field(default_factory=list)  # (vmaddr, fileoff)

    def aligned(self, page):
        """True if every segment can be mapped directly with this page size; None if unknown."""
        if not self.segments or not page:
            return None
        return all(not vm % page and not off % page for vm, off in self.segments)


@dataclass
class Program:
    path: str
    executable: str
    slices: list
    bundle: bool = False
    name: str | None = None
    identifier: str | None = None
    version: str | None = None
    plist_min_os: str | None = None
    warnings: list = field(default_factory=list)


def open_regular(path):
    # O_NONBLOCK keeps a planted FIFO from hanging the inspector.
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_CLOEXEC)
    except (OSError, ValueError) as error:
        raise InspectError(f"cannot read {path}: {getattr(error, 'strerror', None) or error}") from error
    if not stat.S_ISREG(os.fstat(fd).st_mode):
        os.close(fd)
        raise InspectError(f"not a regular file: {path}")
    return os.fdopen(fd, "rb")


def version(value):
    major, minor, patch = value >> 16, value >> 8 & 255, value & 255
    return f"{major}.{minor}" + (f".{patch}" if patch else "")


def _read(stream, offset, size, limit):
    if offset < 0 or offset + size > limit:
        raise InspectError("truncated or corrupt Mach-O: a table points past the end of the file")
    stream.seek(offset)
    data = stream.read(size)
    if len(data) != size:
        raise InspectError("truncated Mach-O")
    return data


def _string(command, offset):
    if not 8 <= offset < len(command):
        raise InspectError("corrupt Mach-O: bad string offset in a load command")
    return command[offset:].split(b"\0", 1)[0].decode("utf-8", "replace")


def _arch(cpu, subtype):
    if cpu == 0x0100000C and subtype & 0xFFFFFF == 2:
        return "arm64e"
    return CPU.get(cpu, f"unknown (cputype {cpu:#x})")


def _slice(stream, base, limit):
    magic = _read(stream, base, 4, limit)
    try:
        order, wide = {b"\xcf\xfa\xed\xfe": ("<", True), b"\xce\xfa\xed\xfe": ("<", False),
                       b"\xfe\xed\xfa\xcf": (">", True), b"\xfe\xed\xfa\xce": (">", False)}[magic]
    except KeyError:
        raise InspectError("not a Mach-O file (or a corrupt slice inside a universal binary)") from None
    cpu, subtype, kind, count, size, _ = struct.unpack(order + "6I", _read(stream, base + 4, 24, limit))
    if size > MAX_COMMANDS or count * 8 > size:
        raise InspectError("corrupt Mach-O: implausible load command table")
    table = _read(stream, base + (32 if wide else 28), size, limit)
    result = Slice(_arch(cpu, subtype), FILETYPE.get(kind, f"unknown type {kind}"))
    platforms, position = [], 0
    for _ in range(count):
        if position + 8 > size:
            raise InspectError("corrupt Mach-O: load commands overrun their table")
        code, length = struct.unpack_from(order + "2I", table, position)
        if length < 8 or position + length > size:
            raise InspectError("corrupt Mach-O: invalid load command size")
        command = table[position:position + length]
        position += length
        try:
            if code in DYLIB:
                offset, = struct.unpack_from(order + "I", command, 8)
                result.libraries.append(Library(_string(command, offset), DYLIB[code]))
            elif code == 0x8000001C:  # LC_RPATH
                offset, = struct.unpack_from(order + "I", command, 8)
                result.rpaths.append(_string(command, offset))
            elif code == 0x32:  # LC_BUILD_VERSION
                platform, minimum, sdk = struct.unpack_from(order + "3I", command, 8)
                platforms.append((PLATFORM.get(platform, f"unknown platform {platform}"), minimum, sdk))
            elif code in VERSION_MIN:
                minimum, sdk = struct.unpack_from(order + "2I", command, 8)
                platforms.append((VERSION_MIN[code], minimum, sdk))
            elif code in (0x21, 0x2C):  # LC_ENCRYPTION_INFO(_64)
                result.encrypted |= bool(struct.unpack_from(order + "3I", command, 8)[2])
            elif code in (0x01, 0x19):  # LC_SEGMENT(_64)
                fields = struct.unpack_from(order + ("4Q" if code == 0x19 else "4I"), command, 24)
                vmaddr, vmsize, fileoff, filesize = fields
                if vmsize and filesize:
                    result.segments.append((vmaddr, fileoff))
        except struct.error:
            raise InspectError("corrupt Mach-O: a load command is too short") from None
    if platforms:
        # Zippered binaries name several platforms; macOS is the one that matters here.
        chosen = next((p for p in platforms if p[0] == "macOS"), platforms[0])
        result.platform, result.min_os = chosen[0], version(chosen[1])
        result.sdk = version(chosen[2]) if chosen[2] else None
    return result


def parse(path):
    """Return the architecture slices of one Mach-O file."""
    with open_regular(path) as stream:
        size = os.fstat(stream.fileno()).st_size
        magic = stream.read(4)
        if magic not in (b"\xca\xfe\xba\xbe", b"\xca\xfe\xba\xbf"):
            if magic[:2] == b"#!":
                raise InspectError(f"{path} is a script, not a Mach-O program")
            if magic == b"\x7fELF":
                raise InspectError(f"{path} is a Linux (ELF) program, not a macOS one")
            return [_slice(stream, 0, size)]
        count, = struct.unpack(">I", _read(stream, 4, 4, size))
        if not 0 < count <= MAX_SLICES:
            raise InspectError("not a universal Mach-O (possibly a Java class file)")
        entry = struct.Struct(">2I2Q2I" if magic[3] == 0xBF else ">5I")
        table = _read(stream, 8, entry.size * count, size)
        slices = []
        for _, _, offset, length, *_ in entry.iter_unpack(table):
            if offset + length > size:
                raise InspectError("truncated or corrupt universal binary: a slice is cut off")
            slices.append(_slice(stream, offset, offset + length))
        return slices


def _locate(path, rpaths, folder, root):
    """Classify an install name without loading it. Only files inside root are probed."""
    def expand(value):
        for token in ("@executable_path", "@loader_path"):  # identical for the main executable
            if value == token or value.startswith(token + "/"):
                return os.path.normpath(f"{folder}/{value[len(token):]}")
        return value

    if path.startswith("@rpath/"):
        choices = [expand(r).rstrip("/") + path[len("@rpath"):] for r in rpaths]
    else:
        choices = [expand(path)]
    system = external = False
    for choice in choices:
        if choice.startswith(("/System/Library/", "/usr/lib/")):
            system = True
            continue
        real = os.path.realpath(choice)
        if os.path.isabs(choice) and Path(real).is_relative_to(root):
            if os.path.isfile(real):
                return "bundled"
        else:
            external = True
    if system:
        return "system"
    return "external" if external else "missing"


def _plist(path, warnings):
    with open_regular(path) as stream:
        data = stream.read(MAX_PLIST + 1)
    try:
        if len(data) > MAX_PLIST:
            raise ValueError("file is too large")
        value = plistlib.loads(data)
        if not isinstance(value, dict):
            raise ValueError("not a dictionary")
        return value
    except Exception as error:  # plistlib raises many types on hostile input
        warnings.append(f"Info.plist could not be parsed ({type(error).__name__}); bundle details are missing")
        return {}


def inspect(target):
    path = Path(os.path.abspath(target))
    warnings, info = [], {}
    if not path.exists():
        raise InspectError(f"no such file or folder: {path}")
    bundle = path.is_dir()
    if bundle:
        root = path.resolve()
        nested = (root / "Contents").is_dir()
        plist = root / "Contents/Info.plist" if nested else root / "Info.plist"
        folder = root / "Contents/MacOS" if nested else root
        if plist.exists():
            info = _plist(plist, warnings)
        elif nested:
            warnings.append("Info.plist is missing; the bundle is incomplete")
        else:
            raise InspectError(f"not an app bundle (no Contents folder or Info.plist): {path}")
        name = info.get("CFBundleExecutable")
        if not isinstance(name, str) or not name:
            try:
                files = [p for p in folder.iterdir() if p.is_file()] if nested else []
            except OSError:
                files = []
            if len(files) != 1:
                raise InspectError("cannot tell which file is the app's executable; pass the Mach-O path directly")
            name = files[0].name
            warnings.append(f"CFBundleExecutable is missing; assuming {name}")
        try:
            executable = (folder / name).resolve()
        except (OSError, ValueError, RuntimeError) as error:
            raise InspectError("CFBundleExecutable is not a usable path") from error
        if not executable.is_relative_to(root):
            raise InspectError("CFBundleExecutable points outside the bundle; refusing to follow it")
    else:
        if path.suffix.lower() in (".dmg", ".zip", ".pkg", ".ipa", ".xip"):
            raise InspectError(f"{path.name} is an archive; extract it and pass the .app inside")
        executable = path.resolve()
        root = executable.parent

    slices = parse(executable)
    # A helper nested in an app links against the outer app's frameworks.
    outer = [p for p in (executable, *executable.parents) if p.suffix.lower() == ".app"]
    root = outer[-1] if outer else root
    for item in slices:
        for library in item.libraries:
            try:
                library.location = _locate(library.path, item.rpaths, executable.parent, root)
            except (OSError, ValueError):
                library.location = "missing"

    def text(key):
        return str(info[key]) if isinstance(info.get(key), (str, int, float)) else None
    return Program(str(path), str(executable), slices, bundle,
                   text("CFBundleDisplayName") or text("CFBundleName"), text("CFBundleIdentifier"),
                   text("CFBundleShortVersionString") or text("CFBundleVersion"),
                   text("LSMinimumSystemVersion"), warnings)
