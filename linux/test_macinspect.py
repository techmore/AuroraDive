"""All fixtures are synthesized here. No Apple or third-party binary is included or executed."""
import contextlib
import io
import json
import os
import plistlib
import struct
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import macho
import macinspect as mi

ARM64, X86, I386 = 0x0100000C, 0x01000007, 7


def text_command(code, text, header):
    body = text.encode() + b"\0"
    body += b"\0" * (-(header + len(body)) % 8)
    fields = struct.pack("<I", header) + b"\0" * (header - 12)
    return struct.pack("<2I", code, header + len(body)) + fields + body


def dylib(path, code=0x0C):
    return text_command(code, path, 24)


def rpath(path):
    return text_command(0x8000001C, path, 12)


def build(platform=1, minimum=0x000D0300, sdk=0x000E0000):
    return struct.pack("<6I", 0x32, 24, platform, minimum, sdk, 0)


def segment(vmaddr, fileoff):
    return struct.pack("<2I16s4Q4I", 0x19, 72, b"__TEXT", vmaddr, 0x4000, fileoff, 0x4000, 5, 5, 0, 0)


def thin(cpu=ARM64, commands=None, subtype=0, kind=2):
    commands = [build(), segment(0x100000000, 0)] if commands is None else commands
    table = b"".join(commands)
    return struct.pack("<8I", 0xFEEDFACF, cpu, subtype, kind, len(commands), len(table), 0, 0) + table


def fat(*slices, wide=False):
    entry = ">2I2Q2I" if wide else ">5I"
    offset = 8 + struct.calcsize(entry) * len(slices)
    table, body = struct.pack(">2I", 0xCAFEBABF if wide else 0xCAFEBABE, len(slices)), b""
    for data in slices:
        cpu, subtype = struct.unpack_from("<2I", data, 4)
        table += struct.pack(entry, *((cpu, subtype, offset + len(body), len(data), 0) + ((0,) if wide else ())))
        body += data
    return table + body


def elf(machine=183, interpreter=None):
    loader = (interpreter or "").encode() + b"\0"
    head = b"\x7fELF\x02\x01\x01" + b"\0" * 9 + struct.pack(
        "<2H5I", 2, machine, 1, 0, 0, 64, 0)
    head += struct.pack("<Q", 0) + struct.pack("<I6H", 0, 64, 56, 1 if interpreter else 0, 0, 0, 0)
    assert len(head) == 64
    return head + struct.pack("<2I6Q", 3, 4, 120, 0, 0, len(loader), len(loader), 1) + loader


class Case(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.tmp = Path(temporary.name).resolve()

    def write(self, name, data):
        path = self.tmp / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return path

    def app(self, binary, **info):
        info = {"CFBundleExecutable": "Demo", "CFBundleName": "Demo"} | info
        # The binary format can carry control characters that the XML one refuses.
        self.write("Demo.app/Contents/Info.plist", plistlib.dumps(info, fmt=plistlib.FMT_BINARY))
        self.write("Demo.app/Contents/MacOS/Demo", binary)
        return self.tmp / "Demo.app"

    def host(self, **changes):
        return mi.Host(**{"arch": "aarch64", "page_size": 16384, "nixos": True, "search": [str(self.tmp / "bin")],
                          "home": str(self.tmp / "home"), "root": str(self.tmp / "root")} | changes)

    def scion(self, data=None):
        path = self.write("bin/scion", data or elf())
        path.chmod(0o755)
        self.write("bin/lib/libSystem.B.dylib", b"")
        return path


class ParseTests(Case):
    def test_app(self):
        binary = thin(commands=[
            build(), segment(0x100000000, 0), rpath("/usr/lib/swift"), rpath("@executable_path/../Frameworks"),
            dylib("/System/Library/Frameworks/AppKit.framework/Versions/C/AppKit"),
            dylib("/System/Library/Frameworks/Metal.framework/Metal", 0x80000018),
            dylib("@rpath/Kit.framework/Kit"), dylib("@rpath/libswiftCore.dylib"),
            dylib("@executable_path/../Frameworks/Gone.framework/Gone"), dylib("/opt/homebrew/lib/libx.dylib")])
        path = self.app(binary, LSMinimumSystemVersion="13.3", CFBundleShortVersionString="2.1")
        self.write("Demo.app/Contents/Frameworks/Kit.framework/Kit", b"")
        program = macho.inspect(path)
        item, = program.slices
        self.assertEqual((program.name, program.version, program.plist_min_os), ("Demo", "2.1", "13.3"))
        self.assertEqual((item.arch, item.platform, item.min_os, item.sdk), ("arm64", "macOS", "13.3", "14.0"))
        self.assertEqual([(lib.name, lib.kind, lib.location) for lib in item.libraries], [
            ("AppKit", "required", "system"), ("Metal", "weak", "system"), ("Kit", "required", "bundled"),
            ("libswiftCore.dylib", "required", "system"), ("Gone", "required", "missing"),
            ("libx.dylib", "required", "external")])

    def test_helper_uses_outer_app(self):
        self.write("Demo.app/Contents/Frameworks/Kit.framework/Kit", b"")
        helper = thin(commands=[build(), rpath("@executable_path/../../../"), dylib("@rpath/Kit.framework/Kit")])
        path = self.write("Demo.app/Contents/Frameworks/Helper.app/Contents/MacOS/Helper", helper)
        for target in (path, path.parents[2]):
            self.assertEqual(macho.inspect(target).slices[0].libraries[0].location, "bundled")

    def test_universal(self):
        for wide in (False, True):
            with self.subTest(wide=wide):
                path = self.write("tool", fat(thin(X86), thin(), thin(subtype=0x80000002), wide=wide))
                self.assertEqual([s.arch for s in macho.parse(path)], ["x86_64", "arm64", "arm64e"])

    def test_old_formats(self):
        old = struct.pack("<4I", 0x24, 16, 0x000A0904, 0)
        item, = macho.parse(self.write("old", thin(X86, [old])))
        self.assertEqual((item.platform, item.min_os, item.sdk), ("macOS", "10.9.4", None))
        ppc = struct.pack(">7I", 0xFEEDFACE, 18, 0, 2, 0, 0, 0)
        self.assertEqual(macho.parse(self.write("ppc", ppc))[0].arch, "ppc")

    def test_page_alignment(self):
        good, = macho.parse(self.write("a", thin()))
        bad, = macho.parse(self.write("b", thin(X86, [build(), segment(0x100001000, 0x1000)])))
        self.assertTrue(good.aligned(16384))
        self.assertTrue(bad.aligned(4096))
        self.assertFalse(bad.aligned(16384))
        self.assertIsNone(macho.parse(self.write("c", thin(commands=[])))[0].aligned(16384))

    def test_hostile_files(self):
        valid = fat(thin(X86), thin())
        cases = {
            "empty": b"", "text": b"hello world", "script": b"#!/bin/sh\n", "elf": elf(),
            "java": b"\xca\xfe\xba\xbe\x00\x00\x00\x41" + b"\0" * 64,
            "cut": valid[:-10], "header": thin()[:20],
            "huge table": struct.pack("<8I", 0xFEEDFACF, ARM64, 0, 2, 1, 0xFFFFFFF0, 0, 0),
            "many commands": struct.pack("<8I", 0xFEEDFACF, ARM64, 0, 2, 0xFFFFFFFF, 16, 0, 0) + b"\0" * 16,
            "zero command": thin(commands=[struct.pack("<2I", 0x0C, 0)]),
            "overrun": thin(commands=[struct.pack("<2I", 0x0C, 4096)]),
            "string": thin(commands=[struct.pack("<6I", 0x0C, 24, 9999, 0, 0, 0)]),
            "short": thin(commands=[struct.pack("<2I", 0x32, 8)]),
            "nested fat": fat(thin())[:28] + fat(thin()),
        }
        for name, data in cases.items():
            with self.subTest(name), self.assertRaises(macho.InspectError):
                macho.parse(self.write("bad", data))
        for size in range(len(valid)):  # Every truncation fails cleanly.
            with self.assertRaises(macho.InspectError):
                macho.parse(self.write("bad", valid[:size]))

    def test_fifo_does_not_hang(self):
        os.mkfifo(self.tmp / "pipe")
        with self.assertRaisesRegex(macho.InspectError, "regular"):
            macho.parse(self.tmp / "pipe")

    def test_bundle_problems(self):
        self.write("secret", thin())
        with self.assertRaisesRegex(macho.InspectError, "outside"):
            macho.inspect(self.app(thin(), CFBundleExecutable="../../../secret"))
        path = self.app(thin())
        self.write("Demo.app/Contents/Info.plist", b"<not a plist")
        program = macho.inspect(path)
        self.assertEqual(Path(program.executable).name, "Demo")
        self.assertEqual(len(program.warnings), 2)
        (self.tmp / "folder").mkdir()
        with self.assertRaisesRegex(macho.InspectError, "not an app bundle"):
            macho.inspect(self.tmp / "folder")
        with self.assertRaisesRegex(macho.InspectError, "archive"):
            macho.inspect(self.write("App.dmg", b"x"))


class RuntimeTests(Case):
    def test_missing(self):
        # /opt is looked up below the fake root, so the real system cannot leak in.
        self.assertIsNone(mi.find_scion(self.host()).path)
        self.assertIsNone(mi.find_darling(self.host()).path)

    def test_scion(self):
        self.scion()
        found = mi.find_scion(self.host())
        self.assertEqual((found.kind, found.problems, found.unknowns), ("executable", [], []))
        self.scion(elf(62))
        self.assertIn("built for x86_64", mi.find_scion(self.host()).problems[0])

    def test_scion_name_collision(self):
        self.scion()
        (self.tmp / "bin/lib/libSystem.B.dylib").unlink()
        found = mi.find_scion(self.host())
        self.assertEqual(found.kind, "unidentified")
        self.assertIn("networking", found.unknowns[0])

    def test_nixos_stub_loader(self):
        loader = "/lib/ld-linux-aarch64.so.1"
        self.scion(elf(interpreter=loader))
        self.assertIn("does not exist", mi.find_scion(self.host()).problems[0])
        stub = self.write("root/store/abc-stub-ld-aarch64", b"")
        (self.tmp / "root/lib").mkdir()
        (self.tmp / "root" / loader[1:]).symlink_to(stub)
        self.assertIn("stub loader", mi.find_scion(self.host()).problems[0])

    def test_scion_flatpak(self):
        base = self.tmp / "home/.local/share/flatpak/app/io.github.inigo99.Scion"
        (base / "aarch64/master").mkdir(parents=True)
        (base / "current").symlink_to("aarch64/master")
        found = mi.find_scion(self.host())
        self.assertEqual((found.kind, found.problems), ("Flatpak", []))
        self.assertIn("is for aarch64", mi.find_scion(self.host(arch="x86_64")).problems[0])

    def test_darling_needs_setuid(self):
        self.write("root/opt/darling/bin/darling", elf()).chmod(0o755)
        found = mi.find_darling(self.host())
        self.assertIn("setuid", found.problems[0])
        self.assertIn("security.wrappers", found.problems[0])


class VerdictTests(Case):
    def results(self, data, host=None, installed=True):
        program = macho.inspect(self.write("tool", data))
        runtimes = [mi.Runtime(n, f"/x/{n.lower()}" if installed else None, "executable" if installed else None)
                    for n in ("Scion", "Darling")]
        return mi.evaluate(program, runtimes, host or self.host())

    def status(self, *args, **kwargs):
        return [r.status for r in self.results(*args, **kwargs)]

    def test_architectures(self):
        intel = self.host(arch="x86_64", page_size=4096)
        self.assertEqual(self.status(thin()), ["candidate", "candidate"])
        self.assertEqual(self.status(thin(X86)), ["blocked", "uncertain"])
        self.assertEqual(self.status(thin(I386)), ["blocked", "uncertain"])
        self.assertEqual(self.status(thin(X86), intel), ["candidate", "candidate"])
        self.assertEqual(self.status(thin(), intel), ["candidate", "uncertain"])
        self.assertEqual(self.status(thin(subtype=2)), ["uncertain", "uncertain"])
        self.assertEqual(self.status(thin(), self.host(arch="riscv64")), ["uncertain", "uncertain"])

    def test_bundled_frameworks(self):
        for name, status in (("Kit", "candidate"), ("Electron Framework", "uncertain"),
                             ("Brave Browser Framework", "uncertain")):
            self.write(f"{name}.framework/{name}", b"")
            link = dylib(f"@executable_path/{name}.framework/{name}")
            result = self.results(thin(commands=[build(), link]))[0]
            self.assertEqual(result.status, status)
            self.assertRegex(" ".join(result.unknowns), "not examined|Chromium")

    def test_missing_runtime(self):
        self.assertEqual(self.status(thin(), installed=False), ["needs-runtime"] * 2)
        # Installing Scion would not help an Intel program here, so do not suggest it.
        self.assertEqual(self.status(thin(X86), installed=False), ["blocked", "needs-runtime"])

    def test_universal_picks_native_slice(self):
        for installed in (True, False):
            for result in self.results(fat(thin(X86), thin()), installed=installed):
                self.assertEqual(result.arch, "arm64")
        self.assertNotIn("SCION_ARCH", self.results(fat(thin(X86), thin()))[0].next[0])
        doubtful = thin(X86, [build(), dylib("@rpath/Gone")])
        intel = self.host(arch="x86_64", page_size=4096)
        self.assertIn("SCION_ARCH=arm64", self.results(fat(doubtful, thin()), intel)[0].next[0])

    def test_not_runnable(self):
        locked = struct.pack("<6I", 0x2C, 24, 0, 4096, 1, 0)
        for data in (thin(kind=6), thin(commands=[build(2)]), thin(commands=[build(), locked])):
            self.assertEqual(self.status(data), ["blocked", "blocked"])

    def test_uncertainty(self):
        self.assertIn("16 KB", " ".join(self.results(thin())[0].unknowns))
        self.assertEqual(self.results(thin(), self.host(page_size=4096))[0].unknowns, [])
        self.assertIn("#4583", " ".join(self.results(thin(X86))[1].unknowns))
        self.assertEqual(self.status(thin(commands=[build(), segment(0x1000, 0)])), ["uncertain"] * 2)
        self.assertEqual(self.status(thin(commands=[segment(0, 0)])), ["uncertain"] * 2)
        gone = [build(), dylib("@rpath/Gone.framework/Gone")]
        self.assertEqual(self.status(thin(commands=gone)), ["uncertain"] * 2)
        weak = [build(), dylib("@rpath/Gone.framework/Gone", 0x80000018)]
        self.assertEqual(self.status(thin(commands=weak)), ["candidate"] * 2)
        store = [build(), dylib("/System/Library/Frameworks/StoreKit.framework/StoreKit")]
        self.assertEqual(self.status(thin(commands=store)), ["uncertain", "candidate"])


class CommandTests(Case):
    def run_cli(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with patch("macinspect.current_host", return_value=self.host()), \
             contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = mi.main([str(a) for a in args])
        return code, out.getvalue(), err.getvalue()

    def test_report(self):
        code, out, _ = self.run_cli(self.app(thin(), LSMinimumSystemVersion="14.0"))
        self.assertEqual(code, 0)
        for text in ("arm64 executable", "minimum 13.3", "minimum macOS: 14.0", "disagree", "16 KB pages, NixOS",
                     "Scion: not found", "NEEDS A WORKING RUNTIME", "Nothing was executed"):
            self.assertIn(text, out)

    def test_json(self):
        code, out, _ = self.run_cli("--json", self.app(thin()))
        data = json.loads(out)
        self.assertEqual(code, 0)
        self.assertEqual(data["program"]["slices"][0]["arch"], "arm64")
        self.assertIs(data["program"]["slices"][0]["aligned_to_host_pages"], True)
        self.assertEqual([r["status"] for r in data["results"]], ["needs-runtime"] * 2)

    def test_errors(self):
        code, out, err = self.run_cli(self.tmp / "none")
        self.assertEqual((code, out), (2, ""))
        self.assertIn("no such file", err)

    def test_metadata_cannot_control_terminal(self):
        binary = thin(commands=[build(), dylib("/usr/lib/\x1b[2J.dylib")])
        _, out, _ = self.run_cli(self.app(binary, CFBundleIdentifier="a\x1b]0;x\x07\nScion: WORTH TRYING"))
        self.assertNotIn("\x1b", out)
        self.assertNotIn("\nScion: WORTH TRYING", out)

    def test_read_only(self):
        self.scion()
        path = self.app(thin())

        def snapshot():
            return {p: (p.stat().st_mtime_ns, p.stat().st_mode) for p in self.tmp.rglob("*")}
        before = snapshot()
        with patch("subprocess.Popen", side_effect=AssertionError), patch("os.system", side_effect=AssertionError), \
             patch("os.posix_spawn", side_effect=AssertionError), patch("os.execve", side_effect=AssertionError):
            code, out, _ = self.run_cli(path)
        self.assertEqual(code, 0)
        self.assertIn("WORTH TRYING", out)
        self.assertEqual(snapshot(), before)


if __name__ == "__main__":
    unittest.main()
