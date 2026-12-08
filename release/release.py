"""
Build (and optionally publish) a RefBoard release.

    python release\\release.py build            # dist\\feed\\: app zip, runtime zip, latest.json
    python release\\release.py publish          # bump version, build, upload to the GitHub "feed" release, commit+push
    python release\\release.py publish --notes "Ne değişti"

Feed = GitHub release with the fixed tag "feed" (overwritten each time). Installed copies read
latest.json from it, download what changed and switch to it on their next start.
The runtime zip (embedded Python + packages) only changes when Python or requirements change,
so most updates download just the small app zip. First installs use get-refboard.ps1 (no exe to build or sign).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path

SRC = Path(__file__).resolve().parent.parent
REL = SRC / "release"
DIST = SRC / "dist"
FEED = DIST / "feed"
CACHE = SRC / ".release-cache"
REPO = "krstalacam/RefBoard"
TAG = "feed"
CSC = Path(r"C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe")

APP_FILES = ["server.py", "exporter.py", "pinterest_importer.py", "updater.py", "refboard_cli.py",
             "AGENT_GUIDE.md", "RefBoard.ico", "release/version.json"]
LAUNCHER_SOURCES = ["launcher_src.cs", "launcher_install.cs", "launcher_setup.cs"]
LAUNCHER_REFS = ["Microsoft.Web.WebView2.Core.dll", "Microsoft.Web.WebView2.WinForms.dll", "System.Windows.Forms.dll",
                 "System.Drawing.dll", "System.Core.dll", "System.Web.Extensions.dll", "System.IO.Compression.dll",
                 "System.IO.Compression.FileSystem.dll"]
SHELL_FILES = ["Microsoft.Web.WebView2.Core.dll", "Microsoft.Web.WebView2.WinForms.dll", "WebView2Loader.dll", "RefBoard.ico"]


def sh(cmd: list[str], **kw) -> subprocess.CompletedProcess:
    print("  $", " ".join(str(c) for c in cmd))
    return subprocess.run([str(c) for c in cmd], check=True, **kw)


def sha256(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def load_version() -> dict:
    return json.loads((REL / "version.json").read_text(encoding="utf-8"))


def bump_version() -> dict:
    v = load_version()
    major, minor, patch = (int(x) for x in v["version"].split("."))
    v = {"version": f"{major}.{minor}.{patch + 1}", "sequence": int(v["sequence"]) + 1}
    (REL / "version.json").write_text(json.dumps(v, indent=2) + "\n", encoding="utf-8")
    return v


# ---------------- runtime: embedded Python + packages ----------------
def runtime_id() -> str:
    pyver = ".".join(map(str, sys.version_info[:3]))
    req = (REL / "requirements.txt").read_text(encoding="utf-8")
    return hashlib.sha256(f"{pyver}\n{req}".encode()).hexdigest()[:12]


def build_runtime(rid: str) -> Path:
    out = FEED / f"refboard-runtime-{rid}.zip"
    if out.exists():
        return out
    pyver = ".".join(map(str, sys.version_info[:3]))
    tag = f"{sys.version_info[0]}{sys.version_info[1]}"
    CACHE.mkdir(exist_ok=True)
    embed = CACHE / f"python-{pyver}-embed-amd64.zip"
    if not embed.exists():
        url = f"https://www.python.org/ftp/python/{pyver}/python-{pyver}-embed-amd64.zip"
        print(f"  indiriliyor: {url}")
        urllib.request.urlretrieve(url, embed)
    work = CACHE / f"runtime-{rid}"
    shutil.rmtree(work, ignore_errors=True)
    with zipfile.ZipFile(embed) as z:
        z.extractall(work)
    # The ._pth file fixes sys.path for the embedded interpreter: add site-packages, enable site.
    pth = work / f"python{tag}._pth"
    lines = [l for l in pth.read_text(encoding="utf-8").splitlines() if l.strip() and l.strip() != "#import site"]
    pth.write_text("\n".join(lines + ["Lib\\site-packages", "import site"]) + "\n", encoding="utf-8")
    sh([sys.executable, "-m", "pip", "install", "--disable-pip-version-check", "--no-compile",
        "--target", work / "Lib" / "site-packages", "--only-binary=:all:", "--platform", "win_amd64",
        "--python-version", f"{sys.version_info[0]}.{sys.version_info[1]}", "--implementation", "cp",
        "-r", REL / "requirements.txt"])
    for junk in (work / "Lib" / "site-packages").glob("*/__pycache__"):
        shutil.rmtree(junk, ignore_errors=True)
    shutil.rmtree(work / "Lib" / "site-packages" / "bin", ignore_errors=True)
    _zip_dir(work, out)
    return out


# ---------------- app + launcher ----------------
def compile_cs(out: Path, sources: list[Path], refs: list[str], icon: Path, extra: tuple = ()) -> None:
    sh([CSC, "-nologo", "-target:winexe", "-optimize", f"-out:{out}", f"-win32icon:{icon}",
        *[f"-r:{r}" for r in refs], *extra, *sources], cwd=SRC)


def build_app(version: str) -> Path:
    stage = DIST / "stage" / version
    shutil.rmtree(stage, ignore_errors=True)
    stage.mkdir(parents=True)
    for rel in APP_FILES:
        (stage / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(SRC / rel, stage / rel)
    shutil.copytree(SRC / "static", stage / "static")
    shell = stage / "shell"
    shell.mkdir()
    for f in SHELL_FILES:
        shutil.copy2(SRC / f, shell / f)
    compile_cs(shell / "RefBoard.exe", [SRC / f for f in LAUNCHER_SOURCES], LAUNCHER_REFS, SRC / "RefBoard.ico")
    out = FEED / f"refboard-app-{version}.zip"
    _zip_dir(stage, out)
    return out


def _zip_dir(src: Path, out: Path) -> None:
    tmp = out.with_suffix(".zip.tmp")
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for p in sorted(src.rglob("*")):
            if p.is_file() and "__pycache__" not in p.parts:
                z.write(p, p.relative_to(src).as_posix())
    tmp.replace(out)


def build(notes: str = "") -> dict:
    v = load_version()
    FEED.mkdir(parents=True, exist_ok=True)
    print(f"RefBoard {v['version']} (sıra {v['sequence']}) derleniyor…")
    rid = runtime_id()
    rt = build_runtime(rid)
    app = build_app(v["version"])
    latest = {
        "version": v["version"], "sequence": v["sequence"], "notes": notes,
        "app": {"file": app.name, "sha256": sha256(app), "size": app.stat().st_size},
        "runtime": {"id": rid, "file": rt.name, "sha256": sha256(rt), "size": rt.stat().st_size},
    }
    (FEED / "latest.json").write_text(json.dumps(latest, indent=2), encoding="utf-8")
    for old in FEED.glob("refboard-app-*.zip"):
        if old != app:
            old.unlink()
    (FEED / "RefBoard-Setup.exe").unlink(missing_ok=True)
    for old in FEED.glob("refboard-runtime-*.zip"):
        if old != rt:
            old.unlink()
    print(f"Hazır: {FEED}")
    return latest


# ---------------- publish ----------------
def publish(latest: dict) -> None:
    gh = shutil.which("gh") or "gh"
    have = subprocess.run([gh, "release", "view", TAG, "-R", REPO, "--json", "assets", "-q", ".assets[].name"],
                          capture_output=True, text=True)
    if have.returncode != 0:
        sh([gh, "release", "create", TAG, "-R", REPO, "--title", "RefBoard",
            "--notes", "Kurulum: README'deki tek satırlık komut. Kurulan RefBoard kendini buradan günceller."])
        assets = set()
    else:
        assets = set(have.stdout.split())
    uploads = [FEED / latest["app"]["file"]]
    if latest["runtime"]["file"] not in assets:
        uploads.insert(0, FEED / latest["runtime"]["file"])
    sh([gh, "release", "upload", TAG, "-R", REPO, "--clobber", *uploads])
    sh([gh, "release", "upload", TAG, "-R", REPO, "--clobber", FEED / "latest.json"])  # last: points at the files above
    keep = {latest["app"]["file"], latest["runtime"]["file"], "latest.json"}
    for name in assets - keep:
        if name.lower().startswith("refboard-"):  # old zips and the retired RefBoard-Setup.exe
            sh([gh, "release", "delete-asset", TAG, name, "-R", REPO, "-y"])
    sh([gh, "release", "edit", TAG, "-R", REPO, "--title", f"RefBoard {latest['version']}"])


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["build", "publish"])
    ap.add_argument("--notes", default="")
    ap.add_argument("--no-bump", action="store_true", help="publish the current version number as is")
    ap.add_argument("--no-sign", action="store_true", help="commit release bump without GPG signing")
    a = ap.parse_args()
    if a.cmd == "build":
        build(a.notes)
        return
    if not a.no_bump:
        v = bump_version()
        print(f"Sürüm: {v['version']}")
    latest = build(a.notes)
    publish(latest)
    if (SRC / ".git").exists():
        subprocess.run(["git", "add", "release/version.json"], cwd=SRC, check=True)
        sign_flag = "--no-gpg-sign" if a.no_sign else "-S"
        subprocess.run(["git", "commit", sign_flag, "-m", f"Release {latest['version']}"], cwd=SRC, check=True)
        subprocess.run(["git", "push"], cwd=SRC, check=True)
    print(f"Yayınlandı: RefBoard {latest['version']}")


if __name__ == "__main__":
    main()
