"""用 pywin32 生成系统原生 .lnk 快捷方式（带 LinkTargetIDList，Explorer 才认）。"""
import os
import struct
import win32com.client as w

DESK = r"E:\新建文件夹 (2)"
ITEMS = [
    ("Strata-全力档",   r"E:\stratra\launch-max.bat",   r"E:\stratra\icons\max.ico"),
    ("Strata-中速档",   r"E:\stratra\launch-mid.bat",   r"E:\stratra\icons\mid.ico"),
    ("Strata-轻量档",   r"E:\stratra\launch-light.bat", r"E:\stratra\icons\light.ico"),
    # long 档图标由 tools/make_long_icon.ps1 生成；文件名带版本号是为了让 Explorer 重新加载（旧名会被图标缓存卡住）
    ("Strata-长上下文档", r"E:\stratra\launch-long.bat", r"E:\stratra\icons\long-512k.ico"),
    ("Strata-停止模型", r"E:\stratra\launch-stop.bat",  r"E:\stratra\icons\stop.ico"),
]

sh = w.Dispatch("WScript.Shell")
for name, target, icon in ITEMS:
    p = os.path.join(DESK, name + ".lnk")
    if os.path.exists(p):
        os.remove(p)
    s = sh.CreateShortcut(p)
    s.TargetPath = target
    s.WorkingDirectory = r"E:\stratra"
    s.IconLocation = icon + ",0"
    s.WindowStyle = 1
    s.Description = name
    s.Save()

print("=== verify ===")
allok = True
for name, target, icon in ITEMS:
    p = os.path.join(DESK, name + ".lnk")
    d = open(p, "rb").read()
    flags = struct.unpack("<I", d[20:24])[0]
    has_idlist = bool(flags & 0x1)
    has_linkinfo = bool(flags & 0x2)
    s = sh.CreateShortcut(p)
    ok = (s.TargetPath.lower() == target.lower()
          and has_idlist and has_linkinfo)
    allok &= ok
    print(("PASS " if ok else "FAIL "), name,
          "| size=%d flags=0x%08x IDList=%s LinkInfo=%s" %
          (len(d), flags, has_idlist, has_linkinfo))
print("\nALL PASS" if allok else "\nSOME FAILED")
