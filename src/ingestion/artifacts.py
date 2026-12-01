"""Download official CMS files and retain a byte-preserving, hashed snapshot."""

import gzip
import hashlib
import logging
import os
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from http.client import IncompleteRead, RemoteDisconnected
from pathlib import Path, PurePosixPath
from tempfile import NamedTemporaryFile
from urllib.error import HTTPError, URLError
from urllib.parse import unquote, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
from zlib import error as CompressionError

LOGGER = logging.getLogger(__name__)
CMS_HOSTS = {"data.cms.gov", "cms.gov", "www.cms.gov", "downloads.cms.gov"}
MEDIA_TYPES = {"csv": "text/csv", "json": "application/json", "pdf": "application/pdf", "zip": "application/zip"}
RETRYABLE_STATUS = {408, 429, 500, 502, 503, 504}
CHUNK_SIZE = 128 * 1024


class IngestionError(Exception):
    """An input or ingestion operation could not be validated."""


def utc_now() -> str:
    return datetime.now(UTC).isoformat(timespec="microseconds")


def verify_cms_url(url: str) -> None:
    parsed = urlsplit(url)
    if parsed.scheme != "https" or parsed.netloc.lower() not in CMS_HOSTS:
        raise IngestionError(f"Expected an official HTTPS CMS source URL, received {url!r}")


class CmsRedirects(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        verify_cms_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


@dataclass(frozen=True)
class Artifact:
    requested_url: str
    resolved_url: str
    extracted_at_utc: str
    sha256: str
    byte_count: int
    format: str
    http_last_modified: str | None

    def __post_init__(self) -> None:
        if len(self.sha256) != 64 or any(char not in "0123456789abcdef" for char in self.sha256):
            raise IngestionError("Invalid artifact SHA-256")
        if self.format not in MEDIA_TYPES or self.byte_count <= 0:
            raise IngestionError("Invalid artifact format or byte count")

    @property
    def storage_encoding(self) -> str:
        return "gzip" if self.format in {"csv", "json"} else "identity"

    @property
    def path(self) -> Path:
        extension = f"{self.format}.gz" if self.storage_encoding == "gzip" else self.format
        return Path("raw", "artifacts", self.sha256, f"source.{extension}")

    @property
    def source_filename(self) -> str:
        return PurePosixPath(unquote(urlsplit(self.resolved_url).path)).name

    def open(self, data_dir: Path):
        path = data_dir / self.path
        return gzip.open(path, "rb") if self.storage_encoding == "gzip" else path.open("rb")

    def verify(self, data_dir: Path) -> None:
        digest = hashlib.sha256()
        size = 0
        try:
            with self.open(data_dir) as source:
                for chunk in iter(lambda: source.read(CHUNK_SIZE), b""):
                    digest.update(chunk)
                    size += len(chunk)
        except (OSError, EOFError, CompressionError) as error:
            raise IngestionError(f"Cannot read snapshot artifact {self.path}: {error}") from error
        if size != self.byte_count or digest.hexdigest() != self.sha256:
            raise IngestionError(f"Snapshot checksum or byte count mismatch for {self.path}")


class CmsDownloader:
    """Stream CMS bytes to disk, retrying transient HTTP and network errors."""

    def __init__(self, data_dir: Path, timeout: float, retries: int) -> None:
        self.data_dir = data_dir
        self.timeout = timeout
        self.retries = retries
        self.opener = build_opener(CmsRedirects())

    def fetch(self, url: str, file_format: str) -> Artifact:
        verify_cms_url(url)
        if file_format not in MEDIA_TYPES:
            raise IngestionError(f"Unsupported CMS artifact format: {file_format!r}")
        for attempt in range(self.retries + 1):
            delay = min(2 ** min(attempt, 4), 10)
            try:
                return self._download(url, file_format)
            except HTTPError as error:
                reason = f"HTTP {error.code} {error.reason}"
                retry_after = error.headers.get("Retry-After", "") if error.headers else ""
                error.close()
                if error.code not in RETRYABLE_STATUS:
                    raise IngestionError(f"{url}: {reason}") from error
                if retry_after.isascii() and retry_after.isdecimal() and len(retry_after) <= 4:
                    delay = max(delay, min(int(retry_after), 30))
            except (URLError, TimeoutError, IncompleteRead, RemoteDisconnected, ConnectionError) as error:
                reason = str(error)
            if attempt < self.retries:
                LOGGER.warning("%s: %s. Retrying in %s seconds.", url, reason, delay)
                time.sleep(delay)
        raise IngestionError(f"{url}: {reason} after {self.retries + 1} attempt(s)")

    def _download(self, url: str, file_format: str) -> Artifact:
        request = Request(url, headers={
            "User-Agent": "Healthcare-Operations-Financial-Intelligence/0.1",
            "Accept-Encoding": "identity",
            "Accept": MEDIA_TYPES[file_format],
        })
        with self.opener.open(request, timeout=self.timeout) as response:
            resolved_url = response.geturl()
            verify_cms_url(resolved_url)
            if response.headers.get_content_type() == "text/html":
                raise IngestionError(f"{url}: CMS returned HTML in place of a {file_format} file")
            if response.headers.get("Content-Encoding", "identity").lower() != "identity":
                raise IngestionError(f"{url}: CMS returned an unexpected HTTP content encoding")

            expected_size = response.headers.get("Content-Length")
            if expected_size is not None and not expected_size.isdecimal():
                raise IngestionError(f"{url}: CMS returned an invalid Content-Length header")
            raw_dir = self.data_dir / "raw"
            raw_dir.mkdir(parents=True, exist_ok=True)
            with NamedTemporaryFile(dir=raw_dir, delete=False) as temp:
                temporary_path = Path(temp.name)
                try:
                    if file_format in {"csv", "json"}:
                        with gzip.GzipFile(filename="", fileobj=temp, mode="wb", mtime=0) as stored:
                            digest, size = self._copy_response(response, stored, file_format)
                    else:
                        digest, size = self._copy_response(response, temp, file_format)
                    temp.close()
                    if expected_size is not None and size != int(expected_size):
                        raise IncompleteRead(b"", max(0, int(expected_size) - size))
                    if not size:
                        raise IngestionError(f"{url}: CMS returned an empty file")
                    artifact = Artifact(
                        url, resolved_url, utc_now(), digest, size, file_format,
                        response.headers.get("Last-Modified"),
                    )
                    destination = self.data_dir / artifact.path
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    if destination.is_file():
                        try:
                            artifact.verify(self.data_dir)
                        except IngestionError:
                            LOGGER.warning("Restoring damaged local artifact at %s", artifact.path)
                        else:
                            return artifact
                    os.replace(temporary_path, destination)
                    return artifact
                finally:
                    temp.close()
                    temporary_path.unlink(missing_ok=True)

    @staticmethod
    def _copy_response(response, stored, file_format: str) -> tuple[str, int]:
        digest = hashlib.sha256()
        size = 0
        for chunk in iter(lambda: response.read(CHUNK_SIZE), b""):
            if size == 0 and file_format == "pdf" and not chunk.startswith(b"%PDF-"):
                raise IngestionError(f"{response.geturl()}: CMS documentation is not a valid PDF")
            stored.write(chunk)
            digest.update(chunk)
            size += len(chunk)
        return digest.hexdigest(), size
