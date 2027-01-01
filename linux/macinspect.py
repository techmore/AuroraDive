"""Inspect a macOS app or Mach-O file and estimate whether this Linux host could run it."""
import argparse
import json
import os
import platform
import shlex
import shutil
import stat
import struct
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path

from macho import InspectError, inspect, open_regular

# Upstream facts below were checked on this date. See MAC-APPS.md for sources.
FACTS_DATE = "2026-12-31"
ARCH = {"arm64": "aarch64", "amd64": "x86_64"}
ELF = {62: "x86_64", 183: "aarch64", 3: "i386", 40: "arm"}
RANK = {"candidate": 0, "uncertain": 1, "needs-runtime": 2, "blocked": 3}
LABEL = {"candidate": "WORTH TRYING", "uncertain": "UNCERTAIN",
         "needs-runtime": "NEEDS A WORKING RUNTIME", "blocked": "NOT SUPPORTED"}

# (host, runtime, guest) -> (support, explanation)
SUPPORT = {
    ("aarch64", "Scion", "arm64"): ("yes", "Scion's ARM Linux build runs arm64 programs"),
    ("aarch64", "Scion", "x86_64"): ("no", "Scion on ARM Linux does not run Intel programs"),
    ("x86_64", "Scion", "x86_64"): ("yes", "Scion runs x86_64 programs natively on this CPU"),
    ("x86_64", "Scion", "arm64"): ("yes", "Scion translates arm64 programs on this CPU"),
    ("aarch64", "Darling", "arm64"): ("yes", "Darling has an arm64 Linux build that runs arm64 programs"),
    ("aarch64", "Darling", "x86_64"): ("maybe", "Darling emulates x86_64 on arm64 hosts; this path is new"),
    ("aarch64", "Darling", "i386"): ("maybe", "Darling's i386 support on arm64 hosts is in flux upstream"),
    ("aarch64", "Darling", "ppc"): ("maybe", "Darling documents PowerPC for x86_64 hosts only"),
    ("x86_64", "Darling", "x86_64"): ("yes", "Darling runs x86_64 programs natively on this CPU"),
    ("x86_64", "Darling", "i386"): ("maybe", "Darling runs i386 programs if built with 32-bit support"),
    ("x86_64", "Darling", "ppc"): ("maybe", "Darling runs PowerPC only in builds with that option"),
    ("x86_64", "Darling", "arm64"): ("maybe", "Darling's arm64 support on x86_64 hosts was not confirmed"),
}
SCION_GAPS = {"AVFoundation", "CFNetwork", "CloudKit", "CoreImage", "Network", "StoreKit"}
BROWSER = {"Electron Framework", "Chromium Embedded Framework", "Brave Browser Framework"}
METAL = {"Metal", "MetalKit", "MetalFX"}


@dataclass
class Host:
    arch: str
    page_size: int
    nixos: bool
    search: list
    home: str
    root: str = "/"


@dataclass
class Runtime:
    name: str
    path: str | None = None
    kind: str | None = None
    problems: list = field(default_factory=list)
    unknowns: list = field(default_factory=list)


@dataclass
class Result:
    runtime: str
    status: str
    arch: str | None
    reasons: list
    unknowns: list
    next: list


def current_host():
    try:
        nixos = Path("/etc/NIXOS").exists() or "\nID=nixos\n" in "\n" + Path("/etc/os-release").read_text()
    except OSError:
        nixos = False
    machine = platform.machine()
    return Host(ARCH.get(machine, machine), os.sysconf("SC_PAGE_SIZE"), nixos,
                os.environ.get("PATH", "").split(os.pathsep), str(Path.home()))


def check_elf(path, host, runtime):
    """Read the runtime's ELF header. Wrapper scripts and unreadable files stay unknown."""
    try:
        with open_regular(path) as stream:
            head = stream.read(64)
            if head[:4] != b"\x7fELF":
                runtime.unknowns.append("the launcher is a wrapper or script, so its CPU architecture is unknown")
                return
            order = "<" if head[5] == 1 else ">"
            machine, = struct.unpack_from(order + "H", head, 18)
            arch = ELF.get(machine, f"ELF machine {machine}")
            if arch != host.arch:
                runtime.problems.append(f"the installed runtime is built for {arch}, not {host.arch}")
            if head[4] != 2:
                return
            offset, = struct.unpack_from(order + "Q", head, 32)
            size, count = struct.unpack_from(order + "2H", head, 54)
            stream.seek(offset)
            table = stream.read(size * count)
            for index in range(count):
                kind, _, start, _, _, length = struct.unpack_from(order + "2I4Q", table, index * size)
                if kind != 3:  # PT_INTERP
                    continue
                stream.seek(start)
                loader = stream.read(min(length, 4096)).split(b"\0")[0].decode("utf-8", "replace")
                real = os.path.realpath(os.path.join(host.root, loader.lstrip("/")))
                if not os.path.exists(real):
                    runtime.problems.append(f"its dynamic loader {loader} does not exist on this system")
                elif "stub-ld" in real:
                    runtime.problems.append("it is a generic Linux binary, and this NixOS has only the stub loader; "
                                            "use the Flatpak, nix-ld, an FHS environment or a Nix package")
    except (InspectError, OSError, struct.error):
        runtime.unknowns.append("the launcher could not be read, so its CPU architecture is unknown")


def find_scion(host, explicit=None):
    runtime = Runtime("Scion")
    path = explicit or shutil.which("scion", path=os.pathsep.join(host.search))
    if path:
        runtime.path, runtime.kind = os.path.abspath(path), "executable"
        real = Path(os.path.realpath(path))
        if real.name.endswith(".AppImage"):
            runtime.kind = "AppImage"
            if host.nixos:
                runtime.unknowns.append("AppImages may need appimage-run or FUSE setup on NixOS")
        elif not any((base / "libSystem.B.dylib").is_file()
                     for base in (real.parent / "lib", real.parent / "../lib/scion/lib", real.parent / "../lib/scion")):
            # nixpkgs#scion is an unrelated networking project with the same command name.
            runtime.kind = "unidentified"
            runtime.unknowns.append("a command named 'scion' exists but its macOS libraries were not found beside it; "
                                    "it may be the unrelated SCION networking tool")
        check_elf(real, host, runtime)
        return runtime
    for base in (Path(host.home) / ".local/share/flatpak", Path(host.root) / "var/lib/flatpak"):
        app = base / "app/io.github.inigo99.Scion"
        if app.is_dir():
            runtime.path, runtime.kind = str(app), "Flatpak"
            if not (app / "current").exists():
                runtime.unknowns.append("the Flatpak installation looks incomplete")
            elif (arch := Path(os.path.realpath(app / "current")).parent.name) != host.arch:
                runtime.problems.append(f"the installed Flatpak is for {arch}, not {host.arch}")
            break
    return runtime


def find_darling(host, explicit=None):
    runtime = Runtime("Darling")
    path = explicit or shutil.which("darling", path=os.pathsep.join(
        host.search + [os.path.join(host.root, "opt/darling/bin")]))
    if path:
        runtime.path, runtime.kind = os.path.abspath(path), "executable"
        try:
            info = os.stat(path)
            if not (info.st_mode & stat.S_ISUID and info.st_uid == 0):
                runtime.problems.append("the darling launcher is not setuid root, which upstream requires"
                                        + ("; on NixOS that needs security.wrappers" if host.nixos else ""))
        except OSError:
            runtime.unknowns.append("the launcher's permissions could not be read")
        check_elf(os.path.realpath(path), host, runtime)
    return runtime


def install_hint(name, host):
    if name == "Scion":
        if host.nixos:
            return ("Review Scion at https://github.com/inigo99/scion/releases. On NixOS its Flatpak "
                    f"(scion-<version>-{host.arch}.flatpak) avoids the dynamic loader problem. "
                    "Do not use nixpkgs#scion; that is a networking tool.")
        return f"Get the {host.arch} build from https://github.com/inigo99/scion/releases"
    hint = "Review https://docs.darlinghq.org/build-instructions.html. Install needs root and a setuid launcher in /opt/darling."
    return hint + (" No tested NixOS recipe was found; expect extra packaging work." if host.nixos else "")


def launch_hint(runtime, item, host, program):
    if runtime.name == "Darling":
        return "Start `darling shell` and follow https://docs.darlinghq.org to open the program inside it."
    if not program.path.isprintable() or not runtime.path.isprintable():
        return "Rename the path to remove control characters before launching it."
    command = ("flatpak run io.github.inigo99.Scion" if runtime.kind == "Flatpak"
               else shlex.quote(runtime.path))
    # Scion defaults to x86_64 in universal programs on Intel hosts, and to arm64 on ARM ones.
    if host.arch == "x86_64" and item.arch == "arm64" and any(s.arch == "x86_64" for s in program.slices):
        command = (command.replace("flatpak run", "flatpak run --env=SCION_ARCH=arm64", 1)
                   if runtime.kind == "Flatpak" else "SCION_ARCH=arm64 " + command)
    return f"If you trust the program, try: {command} {shlex.quote(program.path)}"


def assess(item, runtime, host, program):
    reasons, unknowns, status = [], [], "candidate"

    def blocked(reason):
        return Result(runtime.name, "blocked", item.arch, [reason], [], [])

    if item.filetype != "executable":
        return blocked(f"this is a Mach-O {item.filetype}, not a program that can be started")
    if item.platform not in (None, "macOS", "Mac Catalyst"):
        return blocked(f"built for {item.platform}, not macOS")
    if item.encrypted:
        return blocked("the executable is encrypted (typical of App Store copies); get a build from the developer")
    support, why = SUPPORT.get((host.arch, runtime.name, item.arch),
                              ("maybe" if item.arch == "arm64e" or host.arch not in ("aarch64", "x86_64") else "no",
                               f"no documented support in {runtime.name} for {item.arch} programs on {host.arch}"))
    if support == "no":
        return blocked(why)
    reasons.append(why)
    if support == "maybe":
        status = "uncertain"

    if item.platform is None:
        status = "uncertain"
        unknowns.append("the binary does not name its platform")
    elif item.platform == "Mac Catalyst":
        status = "uncertain"
        unknowns.append("Mac Catalyst apps need iOS frameworks; support was not confirmed")
    names = {lib.name for lib in item.libraries if lib.location == "system"}
    if runtime.name == "Scion" and (gaps := sorted(names & SCION_GAPS)):
        status = "uncertain"
        unknowns.append("Scion documents these as absent or limited: " + ", ".join(gaps))
    if names & METAL:
        unknowns.append("uses Metal, which needs a working Vulkan driver"
                        + (" (Scion asks for Vulkan 1.3)" if runtime.name == "Scion" else ""))
    bundled = {lib.name for lib in item.libraries if lib.location == "bundled"}
    if bundled & BROWSER:
        status = "uncertain"
        unknowns.append("built on Chromium, whose framework and helper processes need far more than the "
                        "libraries listed above")
    elif bundled:
        unknowns.append("bundled libraries have requirements of their own, which were not examined")
    missing = [lib for lib in item.libraries if lib.location in ("missing", "external")
               and lib.kind in ("required", "re-export", "upward")]
    if missing:
        status = "uncertain"
        unknowns.append("required libraries not found in the app: " + ", ".join(lib.path for lib in missing))

    if host.page_size > 4096:
        size = f"{host.page_size // 1024} KB"
        if item.arch not in ("arm64", "arm64e"):
            status = "uncertain"
            unknowns.append(f"{item.arch} programs expect 4 KB pages and this host uses {size}"
                            + ("; Darling issue #4583 raises an unverified x86 problem"
                               if runtime.name == "Darling" and item.arch in ("x86_64", "i386") else ""))
        elif item.aligned(host.page_size) is False:
            status = "uncertain"
            unknowns.append(f"some segments are not aligned to this host's {size} pages")
        else:
            unknowns.append(f"no upstream statement was found that {runtime.name} is tested on {size}-page Linux hosts")

    if runtime.path is None:
        return Result(runtime.name, "needs-runtime", item.arch,
                      reasons + [f"{runtime.name} was not found on this system"], unknowns,
                      [install_hint(runtime.name, host)])
    unknowns += runtime.unknowns
    if runtime.problems:
        return Result(runtime.name, "needs-runtime", item.arch, reasons + runtime.problems, unknowns,
                      ["Fix the installed runtime first.", install_hint(runtime.name, host)])
    if runtime.kind == "unidentified":
        return Result(runtime.name, "needs-runtime", item.arch, reasons, unknowns,
                      ["Confirm what that command is, or pass the right one with --scion PATH.",
                       install_hint("Scion", host)])
    return Result(runtime.name, status, item.arch, reasons, unknowns, [launch_hint(runtime, item, host, program)])


def evaluate(program, runtimes, host):
    """One result per runtime, from the slice with the fewest obstacles."""
    def rank(result):
        # Without a runtime every slice says needs-runtime, so break ties on known doubts, then native code.
        native = ARCH.get(result.arch, result.arch) == host.arch
        return RANK[result.status], not native, len(result.unknowns)
    return [min((assess(item, runtime, host, program) for item in program.slices), key=rank)
            for runtime in runtimes]


def clean(value):
    """Escape control characters so file metadata cannot drive the terminal."""
    return "".join(c if c.isprintable() else c.encode("unicode_escape", "surrogatepass").decode() for c in str(value))


def version_key(value):
    try:
        parts = [int(p) for p in value.split(".")]
    except ValueError:
        return None
    return parts + [0] * (3 - len(parts))


def report(program, runtimes, results, host):
    lines = []

    def add(text="", indent=0):
        lines.append(" " * indent + clean(text))

    add(f"{'App' if program.bundle else 'File'}: {program.name or Path(program.path).name}"
        + (f" {program.version}" if program.version else ""))
    if program.identifier:
        add(f"Identifier: {program.identifier}")
    add(f"Executable: {program.executable}")
    for item in program.slices:
        add()
        add(f"{item.arch} {item.filetype}")
        add(f"Platform: {item.platform or 'unknown'}, minimum {item.min_os or 'unknown'}, SDK {item.sdk or 'unknown'}", 2)
        fit = {True: "aligned", False: "not aligned", None: "unknown"}[item.aligned(host.page_size)]
        add(f"Segments for {host.page_size // 1024} KB pages: {fit}", 2)
        for location, title in (("system", "System libraries"), ("bundled", "Bundled libraries"),
                                ("missing", "Libraries not found"), ("external", "Libraries outside the app")):
            found = [lib.name + (" (weak)" if lib.kind == "weak" else "")
                     for lib in item.libraries if lib.location == location]
            if found:
                add(f"{title}: {', '.join(dict.fromkeys(found))}", 2)
        if not item.libraries:
            add("Linked libraries: none recorded", 2)
    add()
    declared = program.plist_min_os
    if declared:
        add(f"Info.plist minimum macOS: {declared}")
        built = {s.min_os for s in program.slices if s.platform == "macOS"}
        if any(version_key(b) != version_key(declared) for b in built):
            add("Note: the plist and executable disagree on the minimum; assume the newer one.")
    for warning in program.warnings:
        add(f"Warning: {warning}")
    add(f"Host: Linux {host.arch}, {host.page_size // 1024} KB pages{', NixOS' if host.nixos else ''}")
    for runtime in runtimes:
        add(f"{runtime.name}: {f'{runtime.path} ({runtime.kind})' if runtime.path else 'not found'}")
    for result in results:
        add()
        add(f"{result.runtime}: {LABEL[result.status]}" + (f" ({result.arch})" if len(program.slices) > 1 else ""))
        for prefix, items in (("", result.reasons), ("Unknown: ", result.unknowns), ("Next: ", result.next)):
            for text in items:
                add(f"- {prefix}{text}", 2)
    add()
    for limit in LIMITS:
        add(limit)
    return "\n".join(lines)


LIMITS = [
    "Nothing was executed. This is an estimate from file headers, not a compatibility guarantee.",
    "Not checked: individual APIs, libraries used by bundled frameworks or helpers, code loaded at run time, "
    "signatures, and whether a runtime provides the minimum macOS version.",
    f"Runtime support facts were reviewed {FACTS_DATE} and can change quickly.",
]


def main(argv=None):
    parser = argparse.ArgumentParser(prog="mac-inspect", description=__doc__,
                                     epilog="Exit status: 0 inspected (any verdict), 2 could not inspect.")
    parser.add_argument("path", help="a .app folder or a Mach-O file")
    parser.add_argument("--json", action="store_true", help="print machine-readable output")
    parser.add_argument("--scion", metavar="PATH", help="Scion launcher to check instead of searching")
    parser.add_argument("--darling", metavar="PATH", help="Darling launcher to check instead of searching")
    args = parser.parse_args(argv)
    for option in (args.scion, args.darling):
        if option and not os.path.isfile(option):
            parser.error(f"runtime not found: {clean(option)}")
    host = current_host()
    try:
        program = inspect(args.path)
    except (InspectError, OSError) as error:
        print(f"mac-inspect: {clean(error)}", file=sys.stderr)
        return 2
    runtimes = [find_scion(host, args.scion), find_darling(host, args.darling)]
    results = evaluate(program, runtimes, host)
    if args.json:
        slices = []
        for item in program.slices:
            data = asdict(item)
            del data["segments"]
            slices.append(data | {"aligned_to_host_pages": item.aligned(host.page_size)})
        print(json.dumps({"program": asdict(program) | {"slices": slices},
                          "host": {"arch": host.arch, "page_size": host.page_size, "nixos": host.nixos},
                          "runtimes": [asdict(r) for r in runtimes], "results": [asdict(r) for r in results],
                          "limits": LIMITS}, indent=2))
    else:
        print(report(program, runtimes, results, host))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
