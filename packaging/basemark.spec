# PyInstaller build: one folder with the console slicer hook and, on Windows, the
# windowed settings app, plus the offline 3D editor. Executables share one _internal folder.
#
#   uv run pyinstaller --noconfirm --clean packaging/basemark.spec
#
# One-folder start-up avoids unpacking ~40 MB to %TEMP% on every PrusaSlicer export
# (and the antivirus re-scan that comes with it), which a one-file build would need.
# UPX stays off: packed executables are a common antivirus false-positive trigger.
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files

HERE = Path(SPECPATH)  # noqa: F821 - provided by PyInstaller; this packaging/ folder
ROOT = HERE.parent
DATAS = collect_data_files("basemark")
DATAS += [(str(ROOT / "THIRD_PARTY_NOTICES.md"), "basemark/assets")]


def build(script, name, console):
    analysis = Analysis(  # noqa: F821
        [str(HERE / script)],
        pathex=[str(ROOT / "src")],
        datas=DATAS,
        noarchive=False,
    )
    executable = EXE(  # noqa: F821
        PYZ(analysis.pure),  # noqa: F821
        analysis.scripts,
        [],
        exclude_binaries=True,
        name=name,
        console=console,
        upx=False,
        disable_windowed_traceback=False,
    )
    return analysis, executable


hook, hook_exe = build("entrypoint.py", "basemark", True)
parts = [hook_exe, hook.binaries, hook.datas]
editor, editor_exe = build("editor3d_entrypoint.py", "printmark-3d", True)
parts += [editor_exe, editor.binaries, editor.datas]
if sys.platform == "win32":
    desktop, desktop_exe = build("desktop_entrypoint.py", "basemark-desktop", False)
    parts += [desktop_exe, desktop.binaries, desktop.datas]

COLLECT(*parts, upx=False, name="BaseMark")  # noqa: F821
