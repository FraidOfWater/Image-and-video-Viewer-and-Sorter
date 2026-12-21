import os, winreg, ctypes

# Creates icons.rc (for compiling with proxy.cpp), and registers the exe with windows open with menu.

name = "Prototype"

base_dir = os.path.dirname(os.path.dirname(__file__))
c_dir = os.path.join(base_dir, "C")
icons_rc_path = os.path.join(c_dir, "icons.rc")
launcher_exe_path = os.path.join(base_dir, f"{name}.exe")

if not os.path.isfile(launcher_exe_path):
    raise FileNotFoundError(f"{name}.exe not found: {launcher_exe_path}")
if not os.path.isfile(icons_rc_path):
    raise FileNotFoundError(f"icons.rc not found: {icons_rc_path}")

# Defining icons.rc (1=default, 2=JPEG, 3=JPG, 4=PNG, 5=WEBP, 6=GIF, ..., 13=MJPEG)
# Counterpart foudn in exe_icons.py, must edit it also.
icon_map = {
    "jpeg": 2,
    "jpg": 3,
    "png": 4,
    "webp": 5,
    "gif": 6,
    "avif": 7,
    "jfif": 8,
    "tif": 9,
    "dds": 10,
    "svg": 11,
    "psd": 12,
    "mjpeg": 13,
    # Video extensions mapped to MJPEG.ico (ID 13)
}

icon_map_for_register = {
    "webm": 13,
    "mp4": 13,
    "m4v": 13,
    "mkv": 13,
    "mov": 13,
    "avi": 13,
}
icon_map_for_register.update(icon_map)

# write icons.rc
with open(icons_rc_path, "w", encoding="utf-8") as f:
    ext_id_pairs = sorted([x for x in icon_map.items()], key=lambda x: x[1])
    buffer = f'1 ICON "Icons/default.ico"\n'
    for i in range(0, len(ext_id_pairs)):
        buffer += f'{ext_id_pairs[i][1]} ICON "Icons/{ext_id_pairs[i][0].upper()}.ico"\n'
    f.writelines(buffer)

# Register Capabilities for Default Apps UI
registered = 0

caps_path = rf"Software\{name}\Capabilities"
with winreg.CreateKey(winreg.HKEY_CURRENT_USER, caps_path) as key:
    winreg.SetValueEx(key, "ApplicationName", 0, winreg.REG_SZ, name)
    winreg.SetValueEx(key, "ApplicationDescription", 0, winreg.REG_SZ, f"{name} file launcher")

with winreg.CreateKey(winreg.HKEY_CURRENT_USER, r"Software\RegisteredApplications") as key:
    winreg.SetValueEx(key, name, 0, winreg.REG_SZ, caps_path)

file_assoc_key = winreg.CreateKey(winreg.HKEY_CURRENT_USER, rf"{caps_path}\FileAssociations")
with file_assoc_key:
    for ext, icon_index in icon_map_for_register.items():
        extension = f".{ext.lower()}"
        progid = f"{name}{extension}"
        resolved_index = icon_index
        try:
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, rf"Software\Classes\{extension}") as key:
                winreg.SetValueEx(key, "", 0, winreg.REG_SZ, progid)
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, rf"Software\Classes\{progid}") as key:
                winreg.SetValueEx(key, "", 0, winreg.REG_SZ, f"{ext.upper()} File")
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, rf"Software\Classes\{progid}\DefaultIcon") as key:
                winreg.SetValueEx(key, "", 0, winreg.REG_SZ, f"{launcher_exe_path},-{resolved_index}")
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, rf"Software\Classes\{progid}\shell\open") as key:
                winreg.SetValueEx(key, "FriendlyAppName", 0, winreg.REG_SZ, name)
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, rf"Software\Classes\{progid}\shell\open\command") as key:
                winreg.SetValueEx(key, "", 0, winreg.REG_SZ, f'"{launcher_exe_path}" "%1"')
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, rf"Software\Classes\{extension}\OpenWithProgids") as key:
                winreg.SetValueEx(key, progid, 0, winreg.REG_NONE, b"")
            winreg.SetValueEx(file_assoc_key, extension, 0, winreg.REG_SZ, progid)
            registered += 1
        except Exception as e:
            print(f"Failed to register {extension}: {e}")

ctypes.windll.shell32.SHChangeNotify(0x08000000, 0, None, None)

print(f"Registered {registered}/{len(icon_map_for_register)} ProgIDs for {launcher_exe_path};")
