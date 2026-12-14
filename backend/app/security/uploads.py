from pathlib import Path
import zipfile

from PIL import Image, UnidentifiedImageError

ALLOWED_EXTENSIONS = {"jpg", "jpeg", "png", "webp", "gif", "pdf", "doc", "docx", "xlsx", "txt", "mp4", "webm", "mov"}
DANGEROUS_SUFFIXES = {"exe", "com", "bat", "cmd", "ps1", "js", "mjs", "html", "htm", "svg", "dll", "scr", "vbs", "sh"}
Image.MAX_IMAGE_PIXELS = 50_000_000

def validate_payload(path: Path, name: str, ext: str, head: bytes, size: int) -> str:
    """Validate file signatures/containers and return a server-selected MIME type."""
    if size <= 0:
        raise ValueError("Empty files are not allowed")
    if any(part.lstrip(".").lower() in DANGEROUS_SUFFIXES for part in Path(name.replace("\\", "/")).suffixes[:-1]):
        raise ValueError("Double extensions containing executable or active content are not permitted")
    image_types = {"jpg": ("JPEG", "image/jpeg"), "jpeg": ("JPEG", "image/jpeg"), "png": ("PNG", "image/png"), "webp": ("WEBP", "image/webp"), "gif": ("GIF", "image/gif")}
    if ext in image_types:
        try:
            with Image.open(path) as image:
                expected, mime = image_types[ext]
                if image.format != expected:
                    raise ValueError("File contents do not match the extension")
                image.verify()
        except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as exc:
            raise ValueError("Invalid or unsafe image file") from exc
        return mime
    if ext == "pdf":
        with path.open("rb") as stream:
            stream.seek(max(0, size - 2048)); tail = stream.read(2048)
        if not head.startswith(b"%PDF-") or b"%%EOF" not in tail:
            raise ValueError("Invalid PDF file")
        return "application/pdf"
    if ext == "doc":
        if not head.startswith(bytes.fromhex("D0CF11E0A1B11AE1")):
            raise ValueError("File contents do not match the DOC format")
        return "application/msword"
    if ext in {"docx", "xlsx"}:
        required = "word/document.xml" if ext == "docx" else "xl/workbook.xml"
        try:
            with zipfile.ZipFile(path) as archive:
                infos = archive.infolist()
                if required not in archive.namelist() or len(infos) > 5000:
                    raise ValueError("Invalid Office document")
                expanded = sum(item.file_size for item in infos)
                if expanded > 200 * 1024 * 1024 or expanded > max(size, 1) * 100:
                    raise ValueError("Office document compression ratio is too large")
                if archive.testzip() is not None:
                    raise ValueError("Corrupt Office document")
        except (zipfile.BadZipFile, OSError) as exc:
            raise ValueError("Invalid Office document") from exc
        return "application/vnd.openxmlformats-officedocument.wordprocessingml.document" if ext == "docx" else "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    if ext == "txt":
        with path.open("rb") as stream: sample = stream.read(min(size, 65536))
        if b"\x00" in sample:
            raise ValueError("Text file contains binary data")
        try: sample.decode("utf-8-sig")
        except UnicodeDecodeError as exc: raise ValueError("Text files must use UTF-8 encoding") from exc
        return "text/plain; charset=utf-8"
    if ext in {"mp4", "mov"}:
        if len(head) < 12 or head[4:8] != b"ftyp":
            raise ValueError("File contents do not match MP4/MOV format")
        return "video/mp4" if ext == "mp4" else "video/quicktime"
    if ext == "webm":
        if not head.startswith(bytes.fromhex("1A45DFA3")):
            raise ValueError("File contents do not match WebM format")
        return "video/webm"
    raise ValueError("File type is not permitted")
