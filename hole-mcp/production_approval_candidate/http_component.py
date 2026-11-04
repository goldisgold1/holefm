"""Pure bounded HTTP adapter. No listener, cookie creation, CORS or route install."""
from dataclasses import dataclass, field
from html import escape
import json
import re
from urllib.parse import parse_qs, urlsplit

from .contracts import ApprovalError
from .service import REVIEW

PREFIX = "/production/review/"  # proposed path only; no existing route is claimed


@dataclass(frozen=True)
class Request:
    method: str
    path: str
    headers: tuple[tuple[str, str], ...] = field(repr=False)
    body: bytes = field(default=b"", repr=False)


@dataclass(frozen=True)
class Response:
    status: int
    headers: tuple[tuple[str, str], ...]
    body: bytes = field(repr=False)


def response(status, content):
    raw = content.encode("utf-8")
    headers = {"Content-Type": "text/html; charset=utf-8", "Content-Length": str(len(raw)), "Cache-Control": "no-store",
               "Pragma": "no-cache", "Referrer-Policy": "no-referrer", "X-Content-Type-Options": "nosniff",
               "X-Frame-Options": "DENY", "Cross-Origin-Resource-Policy": "same-origin",
               "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'"}
    return Response(status, tuple(headers.items()), raw)


class ReviewHTTPComponent:
    def __init__(self, service, *, public_origin, enabled=False):
        if not isinstance(public_origin, str): raise ApprovalError("exact_https_review_origin_required", 503)
        parsed = urlsplit(public_origin)
        if (parsed.scheme != "https" or not parsed.hostname or
                parsed.netloc != parsed.hostname or parsed.path or parsed.query or parsed.fragment or
                not re.fullmatch(r"[a-z0-9.-]+", parsed.hostname)):
            raise ApprovalError("exact_https_review_origin_required", 503)
        if type(enabled) is not bool: raise ApprovalError("explicit_activation_required", 503)
        self.service, self.public_origin, self.host, self.enabled = service, public_origin, parsed.hostname, enabled

    @staticmethod
    def _headers(request):
        if not isinstance(request.headers, (tuple, list)) or len(request.headers) > 32: raise ApprovalError("invalid_http_headers", 400)
        headers, length = {}, 0
        for key, value in request.headers:
            if not isinstance(key, str) or not isinstance(value, str): raise ApprovalError("invalid_http_headers", 400)
            length += len(key) + len(value)
            key = key.lower()
            if key in headers or len(key) > 64 or len(value) > 8192 or length > 16384 or any(ch in key + value for ch in "\r\n\x00"):
                raise ApprovalError("invalid_http_headers", 400)
            headers[key] = value
        return headers

    def handle(self, request):
        if self.enabled is not True: return response(404, "Not found")
        try:
            if not isinstance(request, Request): raise ApprovalError("invalid_http_request", 400)
            if not request.path.startswith(PREFIX) or not REVIEW.fullmatch(request.path[len(PREFIX):]):
                raise ApprovalError("review_not_found", 404)
            headers = self._headers(request)
            if headers.get("host") != self.host: raise ApprovalError("review_host_mismatch", 403)
            if request.method not in {"GET", "POST"}: raise ApprovalError("method_not_allowed", 405)
            if headers.get("sec-fetch-site") not in (None, "same-origin", "none"):
                raise ApprovalError("same_origin_required", 403)
            origin = headers.get("origin")
            if request.method == "POST" and origin != self.public_origin or origin is not None and origin != self.public_origin:
                raise ApprovalError("same_origin_required", 403)
            review_id = request.path[len(PREFIX):]
            if request.method == "GET":
                if request.body or "transfer-encoding" in headers: raise ApprovalError("invalid_http_request", 400)
                view = self.service.browser_review(review_id, headers.get("cookie", ""))
                return response(200, self._render(request.path, view))
            if (headers.get("content-type") not in {"application/x-www-form-urlencoded", "application/x-www-form-urlencoded; charset=utf-8"} or
                    "transfer-encoding" in headers or not re.fullmatch(r"[1-9][0-9]{0,3}", headers.get("content-length", "")) or
                    not isinstance(request.body, bytes) or len(request.body) != int(headers["content-length"]) or not len(request.body) <= 4096):
                raise ApprovalError("bounded_form_required", 400)
            try:
                values = parse_qs(request.body.decode("utf-8"), keep_blank_values=True, strict_parsing=True, max_num_fields=5, errors="strict")
                if any(len(v) != 1 for v in values.values()): raise ValueError()
                form = {k: v[0] for k, v in values.items()}
            except (ValueError, UnicodeError): raise ApprovalError("invalid_decision_form", 400) from None
            result = self.service.browser_decide(review_id, headers.get("cookie", ""), form)
            return response(200, '<!doctype html><meta charset="utf-8"><title>Decision recorded</title><h1>Decision recorded</h1><pre>' +
                            escape(json.dumps(result, ensure_ascii=False, indent=2)) + "</pre><p>No generation or publication was dispatched.</p>")
        except ApprovalError as error:
            return response(error.status, '<!doctype html><meta charset="utf-8"><title>Review unavailable</title><h1>Review unavailable</h1><p>' + escape(error.code) + "</p>")
        except Exception:
            return response(503, "Review unavailable")

    @staticmethod
    def _render(path, review):
        row, package, access = review["row"], review["package"], review["access"]
        paid = row["purpose"] == "paid_batch"
        title = "Review exact paid subset" if paid else "Review task and plan binding"
        parts = ['<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">',
                 "<title>" + title + "</title><style>body{font:16px system-ui;max-width:960px;margin:32px auto;padding:16px}pre{white-space:pre-wrap;overflow-wrap:anywhere;background:#f4f5f7;padding:16px}button{font:inherit;padding:12px;margin:8px}</style>",
                 "<h1>" + title + "</h1><p>Signed in as " + escape(access.owner) + ". Requested by approved client " + escape(access.client_id) + ".</p>",
                 "<p>" + ("Approval records only the displayed ordered jobs and maximum costs." if paid else "This binds the displayed task, brief and plan. It does not approve spending.") +
                 " Generation, publication, experiment decisions and stage changes are separate.</p>",
                 "<p>Proposal digest: <code>" + escape(row["proposal_digest"]) + "</code></p>"]
        projection = json.loads(package.view_json)
        for name in ("task", "brief", "native_plan", "instruction", "ordered_subset", "costs", "caps", "effects"):
            parts += ["<h2>" + escape(name.replace("_", " ").capitalize()) + "</h2><pre>" +
                      escape(json.dumps(projection[name], ensure_ascii=False, indent=2)) + "</pre>"]
        if review["form"] is not None:
            parts.append('<form method="post" action="' + escape(path, quote=True) + '">')
            parts += ['<input type="hidden" name="' + name + '" value="' + escape(value, quote=True) + '">' for name, value in review["form"].items()]
            parts += ['<button type="submit" name="decision" value="approve">' + ("Approve this exact spending limit" if paid else "Confirm this binding only") +
                      '</button><button type="submit" name="decision" value="deny">Deny</button></form>']
        else: parts.append("<p>Recorded decision: " + escape(review["decision"]) + ". Reference: " + escape(review["reference"]) + "</p>")
        return "".join(parts) + "</html>"
