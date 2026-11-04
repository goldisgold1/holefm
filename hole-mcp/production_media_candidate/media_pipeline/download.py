"""Original-byte GET transport. Public entry accepts an owned app artifact ID only."""
from __future__ import annotations

import hashlib
import re
import time
from dataclasses import dataclass, field
from typing import Protocol
from urllib.parse import urljoin

from .policy import ExactHosts, Limits, MediaError, validate_endpoints
from .transport import DirectHTTPSConnector, SystemResolver, remaining

IDENTIFIER = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,191}$")
MIMES = frozenset({"image/png", "image/jpeg", "image/webp", "video/mp4", "video/webm",
                   "audio/mpeg", "audio/wav", "audio/flac", "application/octet-stream"})


@dataclass(frozen=True)
class OwnerContext:
    tenant: str
    subject: str
    active: bool = True


@dataclass(frozen=True)
class RecordedArtifact:
    artifact_id: str
    tenant: str
    subject: str
    provider: str
    provider_task_id: str
    output_index: int
    url: str = field(repr=False)


class ArtifactAuthority(Protocol):
    def resolve(self, owner: OwnerContext, artifact_id: str) -> RecordedArtifact:
        """Resolve only an owned, recorded provider result; recheck native rights.

        This is a native authenticated store boundary, not a model-built dict,
        public URL proxy, source scraper or arbitrary account/task selector.
        """


def one_header(headers, name):
    values = [value.strip() for key, value in headers if key.lower() == name]
    if len(values) > 1:
        raise MediaError("ambiguous_response_header")
    return values[0] if values else None


class MediaDownload:
    def __init__(self, response, artifact, mime, length, deadline, limits, clock):
        self.response, self.artifact, self.mime, self.expected_length = response, artifact, mime, length
        self.deadline, self.limits, self.clock = deadline, limits, clock
        self.closed, self.consumed = False, False
        self.size, self.sha256 = 0, None

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()

    def close(self):
        if not self.closed:
            self.closed = True
            self.response.close()

    def __iter__(self):
        if self.consumed or self.closed:
            raise MediaError("media_stream_already_consumed")
        self.consumed = True
        digest = hashlib.sha256()
        try:
            while True:
                remaining(self.deadline, self.clock)
                chunk = self.response.read(min(self.limits.chunk_bytes, self.limits.max_bytes - self.size + 1))
                remaining(self.deadline, self.clock)
                if not isinstance(chunk, bytes):
                    raise MediaError("invalid_media_chunk")
                if not chunk:
                    break
                self.size += len(chunk)
                if self.size > self.limits.max_bytes:
                    raise MediaError("media_size_limit")
                digest.update(chunk)
                yield chunk
            if self.size == 0:
                raise MediaError("empty_media_body")
            if self.expected_length is not None and self.size != self.expected_length:
                raise MediaError("truncated_media_body")
            self.sha256 = digest.hexdigest()
        except MediaError:
            raise
        except (TimeoutError, OSError):
            raise MediaError("media_read_failed") from None
        except Exception:
            raise MediaError("media_response_failed") from None
        finally:
            self.close()

    def receipt(self):
        if self.sha256 is None:
            raise MediaError("complete_media_receipt_required")
        return {"artifact_id": self.artifact.artifact_id, "provider": self.artifact.provider,
                "provider_task_id": self.artifact.provider_task_id, "output_index": self.artifact.output_index,
                "source_url_sha256": hashlib.sha256(self.artifact.url.encode()).hexdigest(),
                "sha256": self.sha256, "bytes": self.size, "mime": self.mime,
                "transforms": [], "original_entity_bytes_preserved": True,
                "durable_storage_confirmed": False}


class MediaDownloader:
    def __init__(self, authority: ArtifactAuthority, *, operator_hosts=(), limits=None, enabled=False,
                 resolver=None, connector=None, clock=time.monotonic):
        if type(enabled) is not bool:
            raise MediaError("explicit_activation_boolean_required")
        self.authority, self.enabled = authority, enabled
        self.hosts = ExactHosts(operator_hosts)
        if enabled and not self.hosts.hosts:
            raise MediaError("exact_host_allowlist_required")
        self.limits, self.clock = limits or Limits(), clock
        # Injection is for offline fixtures/native assembly, never MCP input.
        self.resolver = resolver or SystemResolver(clock=clock)
        self.connector = connector or DirectHTTPSConnector(clock=clock)

    def open(self, owner, artifact_id):
        if not self.enabled:
            raise MediaError("media_downloader_disabled")
        if (not isinstance(owner, OwnerContext) or owner.active is not True or
                not isinstance(owner.tenant, str) or not owner.tenant or
                not isinstance(owner.subject, str) or not owner.subject):
            raise MediaError("unauthorized")
        if not isinstance(artifact_id, str) or not IDENTIFIER.fullmatch(artifact_id):
            raise MediaError("invalid_artifact_identifier")
        try:
            artifact = self.authority.resolve(owner, artifact_id)
        except MediaError:
            raise
        except Exception:
            raise MediaError("artifact_authority_unavailable") from None
        if (not isinstance(artifact, RecordedArtifact) or artifact.artifact_id != artifact_id or
                artifact.tenant != owner.tenant or artifact.subject != owner.subject or
                not isinstance(artifact.provider, str) or
                artifact.provider not in {"wavespeed", "kie", "kling", "aio"} or
                not isinstance(artifact.provider_task_id, str) or not IDENTIFIER.fullmatch(artifact.provider_task_id) or
                type(artifact.output_index) is not int or not 0 <= artifact.output_index <= 7):
            raise MediaError("artifact_not_found")
        deadline = self.clock() + self.limits.total_seconds
        destination = self.hosts.destination(artifact.url)
        for hop in range(self.limits.max_redirects + 1):
            remaining(deadline, self.clock)
            answers = self.resolver.resolve(destination.host, min(deadline, self.clock() + self.limits.dns_seconds))
            remaining(deadline, self.clock)
            endpoints = validate_endpoints(answers)  # ANY private/mixed answer rejects the RRset
            response = None
            try:
                # At most two numeric-address connection attempts per hop. GET
                # retries are collection-only; there is no provider submission.
                last_error = None
                for endpoint in endpoints[:2]:
                    try:
                        response = self.connector.open(destination, endpoint, deadline, self.limits)
                        break
                    except MediaError as exc:
                        last_error = exc
                if response is None:
                    raise last_error or MediaError("no_usable_pinned_address")
                remaining(deadline, self.clock)
                if response.status in {301, 302, 303, 307, 308}:
                    if hop >= self.limits.max_redirects:
                        raise MediaError("redirect_limit")
                    location = one_header(response.headers, "location")
                    if not location:
                        raise MediaError("redirect_location_missing")
                    if (len(location) > 8192 or not location.isascii() or "\\" in location or
                            any(ord(ch) <= 32 or ord(ch) == 127 for ch in location)):
                        raise MediaError("invalid_redirect_location")
                    # Re-validate exact allowlist, scheme, credentials, DNS and
                    # pin for EVERY hop; never forward cookies or authorization.
                    destination = self.hosts.destination(urljoin(destination.url, location))
                    continue
                if response.status != 200:
                    raise MediaError("media_http_status_rejected")
                encoding = one_header(response.headers, "content-encoding")
                if encoding and encoding.lower() != "identity":
                    raise MediaError("encoded_media_body_rejected")
                transfer = one_header(response.headers, "transfer-encoding")
                length = one_header(response.headers, "content-length")
                if transfer and (transfer.lower() != "chunked" or length is not None):
                    raise MediaError("ambiguous_response_framing")
                if length is not None:
                    if not re.fullmatch(r"[0-9]{1,18}", length):
                        raise MediaError("invalid_content_length")
                    length = int(length)
                    if length > self.limits.max_bytes:
                        raise MediaError("media_size_limit")
                content_type = one_header(response.headers, "content-type")
                mime = (content_type or "").split(";", 1)[0].strip().lower()
                if mime not in MIMES:
                    raise MediaError("media_content_type_rejected")
                stream = MediaDownload(response, artifact, mime, length, deadline, self.limits, self.clock)
                response = None  # ownership now belongs to stream/context
                return stream
            finally:
                if response is not None:
                    response.close()
        raise MediaError("redirect_limit")

    def into(self, owner, artifact_id, sink):
        """Sink receives MIME + unmodified chunks, never a caller-selected path.

        Context guarantees socket cleanup even if the storage sink fails/stops.
        This function/URL policy is internal service code; no new MCP tool exists.
        """
        with self.open(owner, artifact_id) as stream:
            result = sink(stream.mime, iter(stream))
            return {"stored": result, "download": stream.receipt()}
