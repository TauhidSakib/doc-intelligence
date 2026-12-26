"""Detect file type from magic bytes, never from the (user-controlled) extension alone."""
import zipfile
from io import BytesIO

ALLOWED_EXT = {".pdf", ".jpg", ".jpeg", ".png", ".tif", ".tiff", ".xlsx", ".xls", ".csv"}


class UnsupportedFile(ValueError):
    pass


MAX_UNZIPPED = 300 * 1024 * 1024  # a real AP register unpacks to a few MB


def sniff(data: bytes, filename: str = "") -> tuple[str, str]:
    """Return (file_type, mime). file_type in pdf|image|xlsx|xls|csv. Raises UnsupportedFile."""
    head = data[:8]
    name = filename.lower()
    if not data:
        raise UnsupportedFile("empty file")
    if head.startswith(b"%PDF"):
        return "pdf", "application/pdf"
    if head.startswith(b"\x89PNG"):
        return "image", "image/png"
    if head.startswith(b"\xff\xd8\xff"):
        return "image", "image/jpeg"
    if head[:4] in (b"II*\x00", b"MM\x00*"):
        return "image", "image/tiff"
    if head.startswith(b"PK\x03\x04"):
        try:
            with zipfile.ZipFile(BytesIO(data)) as z:
                infos = z.infolist()
                unpacked = sum(i.file_size for i in infos)
                if len(infos) > 10_000 or unpacked > MAX_UNZIPPED or unpacked > 200 * max(len(data), 1):
                    raise UnsupportedFile("workbook expands to an unsafe size (possible zip bomb)")
                if any(n.startswith("xl/") for n in z.namelist()):
                    return "xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        except zipfile.BadZipFile as e:
            raise UnsupportedFile("corrupted zip/xlsx container") from e
        raise UnsupportedFile("zip archive that is not an Excel workbook")
    if head.startswith(b"\xd0\xcf\x11\xe0"):
        return "xls", "application/vnd.ms-excel"
    # %PDF header may be preceded by junk in some scanner outputs
    if b"%PDF" in data[:1024]:
        return "pdf", "application/pdf"
    if name.endswith(".csv") or name.endswith(".txt"):
        sample = data[:4096]
        if b"\x00" in sample:
            raise UnsupportedFile("binary data in a .csv file")
        return "csv", "text/csv"
    raise UnsupportedFile("unsupported or unrecognised file format")
