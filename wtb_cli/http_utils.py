from __future__ import annotations

import gzip
import io
from typing import Any, Final
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, Request, build_opener


MAX_RESPONSE_BYTES: Final[int] = 5 * 1024 * 1024
_READ_CHUNK_SIZE: Final[int] = 64 * 1024


class NoRedirectHandler(HTTPRedirectHandler):
    def redirect_request(  # type: ignore[override]
        self,
        req: Request,
        fp: Any,
        code: int,
        msg: str,
        headers: Any,
        newurl: str,
    ) -> None:
        raise HTTPError(req.full_url, code, msg or "Redirects are not allowed", headers, fp)


def open_no_redirect(request: Request, timeout: float):
    opener = build_opener(NoRedirectHandler())
    return opener.open(request, timeout=timeout)


def _read_limited(stream: Any, *, max_bytes: int) -> bytes:
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = stream.read(_READ_CHUNK_SIZE)
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            raise ValueError(f"Response body exceeds {max_bytes} bytes")
        chunks.append(chunk)
    return b"".join(chunks)


def read_response_bytes(response: Any, *, max_bytes: int = MAX_RESPONSE_BYTES) -> bytes:
    encoding = (response.headers.get("Content-Encoding") or "").lower().strip()
    if encoding in {"", "identity"}:
        return _read_limited(response, max_bytes=max_bytes)
    if encoding == "gzip":
        compressed = _read_limited(response, max_bytes=max_bytes)
        with gzip.GzipFile(fileobj=io.BytesIO(compressed)) as gzip_file:
            chunks: list[bytes] = []
            total = 0
            while True:
                chunk = gzip_file.read(_READ_CHUNK_SIZE)
                if not chunk:
                    break
                total += len(chunk)
                if total > max_bytes:
                    raise ValueError(f"Decompressed response body exceeds {max_bytes} bytes")
                chunks.append(chunk)
        return b"".join(chunks)
    raise ValueError(f"Unsupported response encoding: {encoding or 'unknown'}")
