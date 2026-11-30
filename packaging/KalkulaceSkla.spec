# PyInstaller – sestavení aplikace do složky dist/KalkulaceSkla (spouštět z kořene projektu)
# pyinstaller --noconfirm packaging/KalkulaceSkla.spec
import os

ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))

# Nepoužívané části Qt – zmenší instalaci o desítky MB
EXCLUDES = [
    "PySide6.QtNetwork", "PySide6.QtQml", "PySide6.QtQuick", "PySide6.QtQuickWidgets", "PySide6.QtPdf",
    "PySide6.QtSvg", "PySide6.QtSql", "PySide6.QtTest", "PySide6.QtXml", "PySide6.QtDBus",
    "PySide6.QtOpenGL", "PySide6.QtOpenGLWidgets", "PySide6.QtMultimedia", "PySide6.QtWebEngineCore",
    "tkinter", "unittest", "pydoc", "pytest", "numpy", "yaml", "gi", "PIL.ImageQt", "PIL.ImageTk",
]

a = Analysis(
    [os.path.join(ROOT, "run.py")],
    pathex=[ROOT],
    datas=[
        (os.path.join(ROOT, "assets", "fonts"), os.path.join("assets", "fonts")),
        (os.path.join(ROOT, "assets", "icon.ico"), "assets"),
        (os.path.join(ROOT, "data", "sklova.db"), "data"),
        (os.path.join(ROOT, "config.ini"), "."),
    ],
    excludes=EXCLUDES,
    noarchive=False,
)

# Vyhodit softwarové OpenGL, Qt překlady (kromě češtiny) a nepotřebné pluginy
def keep(entry):
    name = entry[0].replace("\\", "/").lower()
    if "opengl32sw" in name or "d3dcompiler" in name:
        return False
    if "/translations/" in name and not ("_cs" in name or "_en" in name):
        return False
    for lib in ("qt6qml", "qt6quick", "qt6pdf", "qt6virtualkeyboard", "qt6svg", "qt6network",
                "qt6opengl", "qt6wayland", "qt6wl", "qt6eglfs"):
        if lib in name.rsplit("/", 1)[-1]:
            return False
    for plugin in ("/plugins/qmltooling", "/imageformats/qpdf", "/imageformats/qsvg", "/plugins/iconengines",
                   "/plugins/wayland", "/plugins/egldeviceintegrations", "/plugins/platformthemes", "/plugins/networkinformation", "/plugins/tls",
                   "/plugins/generic", "/plugins/platforminputcontexts"):
        if plugin in name:
            return False
    return True

a.binaries = [b for b in a.binaries if keep(b)]
a.datas = [d for d in a.datas if keep(d)]

pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, [],
    exclude_binaries=True,
    name="KalkulaceSkla",
    icon=os.path.join(ROOT, "assets", "icon.ico"),
    console=False,
    version=os.path.join(SPECPATH, "version_info.txt") if os.path.exists(os.path.join(SPECPATH, "version_info.txt")) else None,
)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name="KalkulaceSkla")
