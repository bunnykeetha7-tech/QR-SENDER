# Build with: pyinstaller --noconfirm --windowed qr_sender_receiver.spec
from PyInstaller.utils.hooks import collect_submodules
block_cipher = None
a = Analysis(['main.py'], pathex=[], binaries=[], datas=[], hiddenimports=collect_submodules('PySide6'), hookspath=[], hooksconfig={}, runtime_hooks=[], excludes=[], noarchive=False)
pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name='QR-Sender-Receiver', debug=False, bootloader_ignore_signals=False, strip=False, upx=True, console=False)
coll = COLLECT(exe, a.binaries, a.zipfiles, a.datas, strip=False, upx=True, name='QR-Sender-Receiver')
