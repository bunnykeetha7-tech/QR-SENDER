"""QR Sender desktop receiver. Polls the durable REST queue; WebSocket is optional."""
import sys, os, json, hashlib, tempfile
from pathlib import Path
import httpx
from urllib.parse import urlsplit
from PySide6.QtCore import QObject, QTimer, Signal, Qt, QUrl
from PySide6.QtGui import QPixmap, QDesktopServices, QIcon
from PySide6.QtWidgets import QApplication,QMainWindow,QWidget,QVBoxLayout,QHBoxLayout,QLabel,QPushButton,QLineEdit,QListWidget,QListWidgetItem,QFileDialog,QMessageBox,QSystemTrayIcon,QMenu,QDialog,QSlider,QScrollArea

CONFIG=Path.home()/".qr-sender"/"receiver.json"
class Worker(QObject):
    updated=Signal(list,str)
    def __init__(self,base,token,dest): super().__init__();self.base=base.rstrip('/');self.token=token;self.dest=Path(dest)
    def headers(self):return {"Authorization":f"Bearer {self.token}"}
    def poll(self):
        try:
            if not self.base.strip():raise ValueError("Enter the public API HTTPS URL before connecting")
            parsed=urlsplit(self.base)
            if parsed.scheme!="https" and parsed.hostname not in {"localhost","127.0.0.1","::1"}:raise ValueError("Use HTTPS for a non-local QR Sender server")
            self.dest.mkdir(parents=True,exist_ok=True)
            with httpx.Client(timeout=60) as c:
                c.post(self.base+"/api/receiver/connect",headers=self.headers()).raise_for_status()
                pending=c.get(self.base+"/api/receiver/pending",headers=self.headers()).json()
                for item in pending:
                    base=self.dest.resolve();safe_name=Path(item["filename"].replace("\\","/")).name
                    final=base/safe_name
                    if final.parent!=base:raise ValueError("Unsafe filename received")
                    # Re-acknowledge a previously saved file after a lost response; never create a duplicate.
                    if final.exists() and hashlib.sha256(final.read_bytes()).hexdigest()==item["checksum"]:
                        c.post(self.base+f"/api/receiver/acknowledge/{item['id']}",headers=self.headers(),json={"checksum":item["checksum"]}).raise_for_status();item["local_path"]=str(final);continue
                    if final.exists():final=base/(final.stem+"-"+str(item['id'])+final.suffix)
                    r=c.get(self.base+f"/api/receiver/download/{item['id']}",headers=self.headers());r.raise_for_status()
                    fd,temp_name=tempfile.mkstemp(prefix=".qr-sender-",suffix=".part",dir=base);temp=Path(temp_name)
                    try:
                        with os.fdopen(fd,"wb") as stream:stream.write(r.content)
                        digest=hashlib.sha256(temp.read_bytes()).hexdigest()
                        if digest!=item["checksum"]:raise ValueError("File checksum mismatch")
                        os.replace(temp,final)
                    finally:temp.unlink(missing_ok=True)
                    c.post(self.base+f"/api/receiver/acknowledge/{item['id']}",headers=self.headers(),json={"checksum":digest}).raise_for_status();item["local_path"]=str(final)
                self.updated.emit(pending,"Connected · checked just now")
        except Exception as e:self.updated.emit([],f"Offline · retrying ({e})")


class PreviewDialog(QDialog):
    def __init__(self, items, index, parent=None):
        super().__init__(parent); self.items=items; self.index=index; self.zoom=1.0; self.player=None
        self.setWindowTitle("QR Sender file preview"); self.resize(900,650)
        layout=QVBoxLayout(self); top=QHBoxLayout(); self.title=QLabel(); top.addWidget(self.title); top.addStretch()
        self.prev=QPushButton("Previous"); self.prev.clicked.connect(lambda:self.show_item(self.index-1)); top.addWidget(self.prev)
        self.next=QPushButton("Next"); self.next.clicked.connect(lambda:self.show_item(self.index+1)); top.addWidget(self.next)
        self.full=QPushButton("Full screen"); self.full.clicked.connect(self.toggle_fullscreen); top.addWidget(self.full); layout.addLayout(top)
        self.canvas=QWidget();self.canvas_layout=QVBoxLayout(self.canvas);self.canvas_layout.setContentsMargins(0,0,0,0)
        scroll=QScrollArea();scroll.setWidgetResizable(True);scroll.setWidget(self.canvas);layout.addWidget(scroll)
        self.info=QLabel();layout.addWidget(self.info);self.show_item(index)
    def clear_canvas(self):
        while self.canvas_layout.count():
            item=self.canvas_layout.takeAt(0);widget=item.widget()
            if widget:widget.deleteLater()
        self.player.stop() if self.player else None
        self.player=None
    def show_item(self,index):
        if not self.items:return
        self.index=index%len(self.items);item=self.items[self.index];path=Path(item["local_path"]);self.clear_canvas()
        self.title.setText(item.get("filename",path.name));self.info.setText(f"{path.name} · {path.stat().st_size/1048576:.2f} MB")
        ext=path.suffix.lower()
        if ext in {".jpg",".jpeg",".png",".webp",".gif"}:
            self.pixmap=QPixmap(str(path));self.image=QLabel(alignment=Qt.AlignmentFlag.AlignCenter);self.canvas_layout.addWidget(self.image);self.scale_image()
            zoom=QSlider(Qt.Orientation.Horizontal);zoom.setRange(25,400);zoom.setValue(100);zoom.valueChanged.connect(self.set_zoom);self.canvas_layout.addWidget(zoom)
        elif ext in {".mp4",".webm",".mov"}:
            try:
                from PySide6.QtMultimedia import QMediaPlayer,QAudioOutput
                from PySide6.QtMultimediaWidgets import QVideoWidget
                self.player=QMediaPlayer(self);self.audio=QAudioOutput(self);self.video=QVideoWidget();self.player.setAudioOutput(self.audio);self.player.setVideoOutput(self.video);self.canvas_layout.addWidget(self.video)
                controls=QHBoxLayout();self.play=QPushButton("Play / Pause");self.play.clicked.connect(lambda:self.player.pause() if self.player.playbackState()==QMediaPlayer.PlaybackState.PlayingState else self.player.play());controls.addWidget(self.play)
                self.seek=QSlider(Qt.Orientation.Horizontal);self.seek.sliderMoved.connect(self.player.setPosition);self.player.positionChanged.connect(self.seek.setValue);self.player.durationChanged.connect(lambda d:self.seek.setRange(0,d));controls.addWidget(self.seek)
                controls.addWidget(QLabel("Volume"));volume=QSlider(Qt.Orientation.Horizontal);volume.setRange(0,100);volume.setValue(70);volume.valueChanged.connect(lambda v:self.audio.setVolume(v/100));controls.addWidget(volume);self.canvas_layout.addLayout(controls)
                self.player.errorOccurred.connect(lambda *_:self.info.setText("This video codec is not supported by the installed Qt multimedia backend. Open the file in a media player that supports this codec."))
                self.player.setSource(QUrl.fromLocalFile(str(path)));self.player.play()
            except ImportError:self.canvas_layout.addWidget(QLabel("Video playback is unavailable in this PySide6 installation."))
        elif ext==".pdf":
            try:
                from PySide6.QtPdf import QPdfDocument
                from PySide6.QtPdfWidgets import QPdfView
                self.pdf=QPdfDocument(self);self.pdf.load(str(path));view=QPdfView();view.setDocument(self.pdf);self.canvas_layout.addWidget(view)
                if self.pdf.status()!=QPdfDocument.Status.Ready:self.info.setText("The PDF could not be rendered by the installed Qt PDF component.")
            except ImportError:
                self.canvas_layout.addWidget(QLabel("PDF preview support is unavailable. Opening the system PDF viewer."));QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))
        else:self.canvas_layout.addWidget(QLabel("No preview is available for this file type."))
        self.prev.setEnabled(len(self.items)>1);self.next.setEnabled(len(self.items)>1)
    def set_zoom(self,value):
        self.zoom=value/100;self.scale_image()
    def scale_image(self):
        if hasattr(self,"image") and not self.pixmap.isNull():self.image.setPixmap(self.pixmap.scaled(self.pixmap.size()*self.zoom,Qt.AspectRatioMode.KeepAspectRatio,Qt.TransformationMode.SmoothTransformation))
    def toggle_fullscreen(self):self.showNormal() if self.isFullScreen() else self.showFullScreen()
    def keyPressEvent(self,event):
        if event.key()==Qt.Key.Key_Right:self.show_item(self.index+1)
        elif event.key()==Qt.Key.Key_Left:self.show_item(self.index-1)
        else:super().keyPressEvent(event)

class Window(QMainWindow):
    def __init__(self):
        super().__init__();self.setWindowTitle("QR Sender Receiver");self.resize(720,500);self.worker=None;self.items=[];self.received=[];self.poll_inflight=False;self.timer=QTimer(self);self.timer.timeout.connect(self.check)
        root=QWidget();layout=QVBoxLayout(root);head=QHBoxLayout();head.addWidget(QLabel("QR SENDER"));self.status=QLabel("Not connected");head.addWidget(self.status);layout.addLayout(head)
        self.url=QLineEdit(os.environ.get("QR_SENDER_API_URL",""));self.url.setPlaceholderText("Public API HTTPS URL (for example: https://api.your-domain)");self.device=QLineEdit(os.environ.get("COMPUTERNAME","This computer"));self.token=QLineEdit();self.token.setPlaceholderText("Receiver device token");self.token.setEchoMode(QLineEdit.Password)
        for w in (self.url,self.device,self.token):layout.addWidget(w)
        row=QHBoxLayout();self.folder=QLineEdit(str(Path.home()/"QR Sender"));choose=QPushButton("Choose folder");choose.clicked.connect(self.choose_folder);row.addWidget(self.folder);row.addWidget(choose);layout.addLayout(row)
        self.list=QListWidget();self.list.itemDoubleClicked.connect(self.open_preview);layout.addWidget(self.list);buttons=QHBoxLayout();connect=QPushButton("Connect / Register device");connect.clicked.connect(self.connect_device);self.auto=QPushButton("Check now");self.auto.clicked.connect(self.check);buttons.addWidget(connect);buttons.addWidget(self.auto);layout.addLayout(buttons);self.setCentralWidget(root)
        self.tray=QSystemTrayIcon(self);self.tray.setToolTip("QR Sender Receiver");menu=QMenu();menu.addAction("Open",self.showNormal);menu.addAction("Quit",QApplication.instance().quit);self.tray.setContextMenu(menu);self.tray.show()
        if CONFIG.exists():
            try:d=json.loads(CONFIG.read_text());self.url.setText(d.get("api",self.url.text()));self.folder.setText(d.get("folder",self.folder.text()))
            except Exception:pass
    def choose_folder(self):
        p=QFileDialog.getExistingDirectory(self,"Choose destination",self.folder.text())
        if p:self.folder.setText(p);self.save()
    def save(self):
        CONFIG.parent.mkdir(parents=True,exist_ok=True);CONFIG.write_text(json.dumps({"api":self.url.text(),"folder":self.folder.text()}))
    def connect_device(self):
        if not self.token.text().strip():
            QMessageBox.information(self,"Register device","Sign in to the web dashboard first. Receiver-token issuance uses POST /api/receiver/register with your owner access token; paste its device_token here.")
            self.token.setFocus();return
        self.save();self.timer.start(5000);self.check()
    def check(self):
        if not self.token.text() or self.poll_inflight:return
        self.poll_inflight=True;self.status.setText("Connecting…");self.worker=Worker(self.url.text(),self.token.text(),self.folder.text());self.worker.updated.connect(self.show_update);QThreadPool.start_task(self.worker.poll)
    def show_update(self,items,status):
        self.poll_inflight=False;self.status.setText(status)
        for item in items:
            if "local_path" in item and all(old.get("id")!=item.get("id") for old in self.received):self.received.append(item)
        self.list.clear()
        for item in self.received:
            row=QListWidgetItem(f"{item['filename']}  ·  {item['size']/1048576:.2f} MB  ·  {item.get('customer_name') or 'Guest'}  ·  {item.get('order_id') or 'No order ID'}")
            row.setData(Qt.ItemDataRole.UserRole,item["local_path"]);ext=Path(item["filename"]).suffix.lower()
            if ext in {".jpg",".jpeg",".png",".webp",".gif"}:
                pix=QPixmap(item["local_path"])
                if not pix.isNull():row.setIcon(QIcon(pix.scaled(48,48,Qt.AspectRatioMode.KeepAspectRatio,Qt.TransformationMode.SmoothTransformation)))
            self.list.addItem(row)
        if items:self.tray.showMessage("QR Sender","New files saved and verified",QSystemTrayIcon.Information,4000)
    def open_preview(self,row):
        path=row.data(Qt.ItemDataRole.UserRole)
        if not path or not Path(path).is_file():return
        supported=[item for item in self.received if Path(item["local_path"]).is_file() and Path(item["filename"]).suffix.lower() in {".jpg",".jpeg",".png",".webp",".gif",".mp4",".webm",".mov",".pdf",".txt"}]
        index=next((i for i,item in enumerate(supported) if item["local_path"]==path),0)
        PreviewDialog(supported,index,self).exec()

class QThreadPool:
    """Run blocking HTTP polling outside the UI thread."""
    @staticmethod
    def start_task(fn):
        import threading;threading.Thread(target=fn,daemon=True).start()

if __name__=="__main__":
    app=QApplication(sys.argv);w=Window();w.show();sys.exit(app.exec())
