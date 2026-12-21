import os, sys, time, threading, importlib, ctypes

start = time.perf_counter()
SERVER_NAME = "MyImageViewerSocket1"
BASE_DIR = os.path.dirname(__file__)
LOCK_FILE = os.path.join(BASE_DIR, "server_online")
TRASH_DIR = os.path.join(BASE_DIR, "trash")
SHOW_SENTINEL = "__SHOW__"
debug_path = None

loaded = {}

def try_for_socket(socket=None):
    if os.path.exists(LOCK_FILE):
        from PyQt6.QtNetwork import QLocalSocket
        socket = QLocalSocket()
        socket.connectToServer(SERVER_NAME)
        if socket.waitForConnected(0): print("Server check (Online):", time.perf_counter() - start); return socket
        else: print("Server check (Offline):", time.perf_counter() - start); return None
    print("Server check (Presumed Offline):", time.perf_counter() - start)

def preload():
    loaded["main"] = importlib.import_module("main")

def set_windows_app_id(app_id: str = "MyStudio.GalleryApp"):
    if sys.platform == "win32":
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(app_id)

def main():
    path = debug_path or (sys.argv[1] if len(sys.argv) > 1 and os.path.exists(sys.argv[1]) else "")
    socket = try_for_socket()
    if socket:
        from PyQt6.QtCore import QTextStream
        payload = path if path else SHOW_SENTINEL
        stream = QTextStream(socket)
        stream << payload
        stream.flush()
        socket.waitForBytesWritten(100)
        socket.disconnectFromServer()
        print("Server send:", time.perf_counter() - start)
        sys.exit(0)

    from PyQt6.QtWidgets import QApplication

    loader = threading.Thread(target=preload)
    loader.start()
    loader.join()
    
    from main import ApplicationWindow
    set_windows_app_id("MyStudio.GalleryApp")
    app = QApplication(sys.argv)
    main_window = ApplicationWindow(SERVER_NAME, LOCK_FILE, start=start)
    main_window.show()
    print("Client created:", time.perf_counter() - start)
    main_window.startup(path)
    sys.exit(app.exec())

if __name__ == "__main__": 
    main()
