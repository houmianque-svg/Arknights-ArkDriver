"""制作独立的腰带工坊 Windows 包。默认只包含程序生成的示例音效。"""
import argparse
import hashlib
import os
import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import NamedTemporaryFile, TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile

from belt_studio import NAME, VERSION, TUTORIAL, studio_icon
from make_placeholder_wavs import generate_examples
from check_credits import check_attribution

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT/"release"
APP = NAME + ".exe"
GUIDES = (TUTORIAL, "腰带工坊使用教程.pdf", "腰带工坊使用教程.mp4",
          "腰带工坊使用教程.srt", "练习素材/idle.gif", "练习素材/排练配乐.wav", "练习素材/演示原声.wav")
SOURCES = ("belt_studio.py", "stage_bgm.py", "studio_music.py", "asset_studio.py",
           "op_configurator.py", "belt_config.py", "belt_usb.py", "gif_to_frames.py")


def verify(exe, sdroot, work):
    log = Path(work)/"studio-test.log"
    log.unlink(missing_ok=True)
    result = subprocess.run([str(exe), "--selftest", str(sdroot)], cwd=work, timeout=120,
                            env=dict(os.environ, BELT_SELFTEST_LOG=str(log)))
    output = log.read_text("utf8") if log.exists() else ""
    if (result.returncode or "STUDIO PASS" not in output or "ONEDIR PASS" not in output
            or output.count("SELFTEST PASS") < 2):
        raise RuntimeError("工坊自测失败\n" + output[-4000:])
    print(output.strip().splitlines()[-1], flush=True)


def freeze_studio(work, sdroot):
    work = Path(work)
    work.mkdir(parents=True, exist_ok=True)
    hook = work/"studio_log.py"
    hook.write_text("""import os, sys, traceback
if '--selftest' in sys.argv and os.getenv('BELT_SELFTEST_LOG'):
    sys.stdout = sys.stderr = open(os.environ['BELT_SELFTEST_LOG'], 'w', encoding='utf-8', buffering=1)
    def report(*exc):
        traceback.print_exception(*exc, file=sys.stderr)
        sys.stderr.flush()
    sys.excepthook = report
""", "utf8")
    ico = work/"studio.ico"
    studio_icon().save(ico, sizes=[(i, i) for i in (16, 24, 32, 48, 64, 128, 256)])
    subprocess.run([sys.executable, "-m", "PyInstaller", "--onedir", "--contents-directory", "_internal", "--windowed", "--noupx",
                    "--clean", "--noconfirm", "--log-level", "WARN", "--name", NAME,
                    "--runtime-hook", str(hook), "--hidden-import", "_cffi_backend",
                    "--add-data", str(ROOT/"docs"/TUTORIAL) + os.pathsep + ".",
                    "--add-data", str(ROOT/"LICENSE") + os.pathsep + ".",
                    "--icon", str(ico), "--distpath", str(work/"dist"), "--workpath", str(work/"build"),
                    "--specpath", str(work), str(ROOT/"tools/belt_studio.py")], check=True, cwd=work)
    exe = work/"dist"/NAME/APP
    verify(exe, sdroot, work)
    return exe


def demo(dest):
    sd = dest/"sd-card"
    generate_examples(str(sd))
    shutil.copyfile(ROOT/"tools/tester_belt.cfg", sd/"belt.cfg")
    return sd


def runtime_files(exe):
    """校验目录版必须随 EXE 分发的 Tcl/Tk 资源，返回完整运行库清单。"""
    folder = exe.parent / "_internal"
    for rel in ("_tcl_data/init.tcl", "_tcl_data/encoding/gb2312-raw.enc",
                "_tcl_data/tzdata/Asia/Beirut", "_tk_data/tk.tcl", "LICENSE"):
        if not (folder/rel).is_file() or not (folder/rel).stat().st_size:
            raise ValueError(f"运行库缺少 {rel}，请重新构建目录版工坊")
    return [p for p in sorted(folder.rglob("*")) if p.is_file()]


def attach(dest, exe):
    check_attribution()
    runtime = runtime_files(exe)
    shutil.copy2(exe, dest/APP)
    shutil.copytree(exe.parent/"_internal", dest/"_internal")
    (dest/"先读我.txt").write_text(
        "方舟驱动器 · 腰带工坊 " + VERSION + "（Windows 文件夹版）\n"
        "青岛雀食二次元主题餐厅 × 苏牧之丶 · 联合研发\n\n"
        "请先把整个 ZIP 全部解压到新文件夹，再双击腰带工坊.exe。\n"
        "旁边的 _internal 是运行库，不能单独移动 EXE，也不要只复制 EXE。\n"
        "已有素材请点选含 belt.cfg 的目录，保留自己的 sd-card，不要用示例覆盖。\n"
        "更换工坊无需给腰带重新烧录。按 F1 查看教程，按 F2 查看许可。\n",
        encoding="utf-8-sig")
    for name in GUIDES:
        (dest/name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT/"docs"/name, dest/name)
    shutil.copy2(ROOT/"AUTHORS.md", dest/"AUTHORS.md")
    shutil.copy2(ROOT/"LICENSE", dest/"LICENSE")
    return {p.relative_to(exe.parent).as_posix() for p in runtime}


def tools_hash():
    code = b"".join((ROOT/"tools"/p).read_bytes() for p in (*SOURCES, "make_studio_package.py"))
    return hashlib.sha256(code + (ROOT/"requirements.txt").read_bytes()
                          + (ROOT/"LICENSE").read_bytes()
                          + (ROOT/"docs"/TUTORIAL).read_bytes()).hexdigest()


def publish_file(source, dest):
    """在交付目录创建新文件，避免同卷移动时保留私有构建目录的 NTFS 权限。"""
    with NamedTemporaryFile(dir=dest.parent, prefix=".publish-", delete=False) as out:
        stage = Path(out.name)
    try:
        shutil.copyfile(source, stage)
        if hashlib.sha256(stage.read_bytes()).digest() != hashlib.sha256(source.read_bytes()).digest():
            raise OSError("交付文件复制校验失败")
        try:
            stage.replace(dest)
        except PermissionError:
            if not dest.exists() or dest.suffix.lower() != ".zip":
                raise
            # 旧包可能受权限保护或正被占用。保留旧文件，不修改任何访问控制。
            dest = dest.with_name(f"{dest.stem}_新包_{stage.name.removeprefix('.publish-')}{dest.suffix}")
            stage.rename(dest)
            print(f"原压缩包无法替换，新包已另存到 {dest}")
        return dest
    finally:
        stage.unlink(missing_ok=True)


def public_zip(dest, zipped, runtime):
    files = [p for p in dest.rglob("*") if p.is_file()]
    if {p.relative_to(dest).as_posix() for p in runtime_files(dest/APP)} != runtime:
        raise ValueError("运行库文件清单与构建结果不一致")
    for p in files:
        rel = p.relative_to(dest)
        if rel.as_posix() in runtime:
            continue
        if rel.as_posix() in (APP, *GUIDES, "AUTHORS.md", "LICENSE", "先读我.txt"):
            continue
        if rel.as_posix() in ("sd-card/belt.cfg", "sd-card/error.wav"):
            continue
        if (len(rel.parts)==3 and rel.parts[0]=="sd-card" and rel.parts[1] in ("amiya", "kaltsit", "exusiai")
                and p.suffix.lower()==".wav"):
            continue
        raise ValueError(f"公开目录含非示例文件 {rel}")
    with ZipFile(zipped, "w", ZIP_DEFLATED, compresslevel=6) as z:
        for p in sorted(files):
            z.write(p, f"Belt-Studio-{VERSION}/" + p.relative_to(dest).as_posix())
    with ZipFile(zipped) as z:
        if z.testzip() or len(z.namelist()) != len(files):
            raise OSError("公开压缩包校验失败")


def main():
    check_attribution()
    parser = argparse.ArgumentParser()
    parser.add_argument("--build-only", action="store_true", help="只构建并验证程序")
    parser.add_argument("--reuse", action="store_true", help="复用同版代码已验证的程序")
    args = parser.parse_args()
    OUT.mkdir(exist_ok=True)
    cache = ROOT/"tools/_cache/studio/onedir"
    cache.mkdir(parents=True, exist_ok=True)
    archive, stamp = cache/"runtime.zip", cache/"version.txt"
    version = tools_hash()
    with TemporaryDirectory(prefix="belt_pc_", dir=OUT) as td:
        work = Path(td)
        public = work/"public"
        sd = demo(public)
        if (args.reuse and archive.exists() and stamp.exists() and stamp.read_text("ascii") ==
                version + " " + hashlib.sha256(archive.read_bytes()).hexdigest()):
            with ZipFile(archive) as z:
                z.extractall(work/"reuse")
            binary = work/"reuse"/APP
            runtime_files(binary)
            verify(binary, sd, work)
        else:
            binary = freeze_studio(work, sd)
            runtime_files(binary)
            raw = Path(shutil.make_archive(str(work/"runtime"), "zip", binary.parent))
            publish_file(raw, archive)
            stamp.write_text(version + " " + hashlib.sha256(archive.read_bytes()).hexdigest(), "ascii")
        if args.build_only:
            print(archive)
            return
        runtime = attach(public, binary)
        zipped = work/f"Belt-Studio-{VERSION}-Windows-folder.zip"
        public_zip(public, zipped, runtime)
        print(publish_file(zipped, OUT/zipped.name))


if __name__ == "__main__":
    main()
