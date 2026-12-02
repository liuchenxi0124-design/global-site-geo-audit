"""Read-only HTTP collection with public-address pinning and per-origin robots rules."""
import http.client
import ipaddress
import re
import socket
import ssl
import threading
import time
import zlib
from dataclasses import dataclass
from urllib.parse import quote, urljoin, urlsplit, urlunsplit
from protego import Protego

AGENT = "GlobalSiteAudit"
TLS = ssl.create_default_context()
MAX_BYTES = 6 * 1024 * 1024


def clean_url(value):
    value = str(value).strip()
    if not value or len(value) > 4096 or any(ord(c) < 32 for c in value) or "\\" in value:
        raise ValueError("无效网址 / Invalid URL")
    if "://" not in value:
        value = "https://" + value
    u = urlsplit(value)
    if u.scheme not in ("http", "https") or u.username is not None or u.password is not None or u.port not in (None, 80, 443):
        raise ValueError("仅支持普通公开 HTTP(S) 网址 / Public HTTP(S) only")
    host = (u.hostname or "").rstrip(".").encode("idna").decode("ascii").lower()
    if not re.fullmatch(r"[a-z0-9.-]+", host) or "." not in host or host.endswith((".internal", ".localhost", ".local", ".test", ".home", ".onion")):
        raise ValueError("需要公开域名 / Public hostname required")
    netloc = host if u.port in (None, 443 if u.scheme == "https" else 80) else host + ":" + str(u.port)
    return urlunsplit((u.scheme, netloc, quote(u.path or "/", safe="/%:@+!$&'()*,;=-._~"), quote(u.query, safe="&=%/?+.,:;@-_~"), ""))


def public_addresses(host, port):
    entries = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    ips = list(dict.fromkeys(item[4][0] for item in entries))
    if not ips or any(not ipaddress.ip_address(ip).is_global or ipaddress.ip_address(ip).is_multicast for ip in ips):
        raise ValueError("非公开地址 / Non-public network destination")
    return ips


@dataclass
class Response:
    url: str
    code: int
    headers: dict
    body: bytes
    chain: list
    error: str = ""


class Reader:
    def __init__(self, cancel=None):
        self.policies = {}
        self.cancel = cancel or threading.Event()
        self.lock = threading.RLock()

    def check(self):
        if self.cancel.is_set():
            raise InterruptedError("已取消 / Cancelled")

    def single(self, url, limit, timeout):
        u = urlsplit(url)
        port = u.port or (443 if u.scheme == "https" else 80)
        addresses = public_addresses(u.hostname, port)
        last = None
        for ip in addresses[:3]:
            self.check()
            sock = None
            conn = None
            try:
                sock = socket.create_connection((ip, port), timeout)
                if u.scheme == "https":
                    sock = TLS.wrap_socket(sock, server_hostname=u.hostname)
                conn = http.client.HTTPConnection(u.hostname, port, timeout=timeout)
                conn.sock = sock
                path = u.path + ("?" + u.query if u.query else "")
                conn.request("GET", path, headers={"Host": u.netloc, "User-Agent": AGENT + "/1.0", "Accept": "*/*", "Accept-Encoding": "identity", "Connection": "close"})
                res = conn.getresponse()
                headers = {k.lower(): v for k, v in res.getheaders()}
                if res.status in (301, 302, 303, 307, 308):
                    return res.status, headers, b""
                chunks, size, deadline = [], 0, time.monotonic() + timeout
                while size <= limit:
                    self.check()
                    if time.monotonic() > deadline:
                        raise TimeoutError("response time limit")
                    chunk = res.read(min(65536, limit + 1 - size))
                    if not chunk:
                        break
                    chunks.append(chunk)
                    size += len(chunk)
                if size > limit:
                    raise ValueError("响应超过采集上限 / Response exceeds size limit")
                data=b"".join(chunks)
                coding=headers.get("content-encoding","identity").lower()
                if coding in ("gzip","deflate"):
                    decoder=zlib.decompressobj(31 if coding=="gzip" else 15)
                    data=decoder.decompress(data,limit+1)
                    if len(data)>limit or not decoder.eof:raise ValueError("压缩响应过大或不完整 / Compressed response incomplete or oversized")
                    headers.pop("content-encoding",None)
                elif coding not in ("identity",""):
                    raise ValueError("不支持的内容编码 / Unsupported encoding")
                return res.status, headers, data
            except OSError as exc:
                last = exc
            finally:
                if conn:
                    conn.close()
                elif sock:
                    sock.close()
        raise OSError(type(last).__name__ if last else "Connection failed")

    def get(self, url, limit=MAX_BYTES, timeout=8, robots=True):
        chain = []
        try:
            url = clean_url(url)
            for _ in range(6):
                self.check()
                if robots:
                    policy = self.policy(url)
                    if policy["mode"] == "unavailable" or not policy["rules"].can_fetch(url, AGENT):
                        return Response(url, 0, {}, b"", chain, "robots_unavailable" if policy["mode"] == "unavailable" else "robots_disallow")
                code, headers, body = self.single(url, limit, timeout)
                chain.append((url, code))
                if code in (301, 302, 303, 307, 308) and headers.get("location"):
                    url = clean_url(urljoin(url, headers["location"]))
                    continue
                return Response(url, code, headers, body, chain)
            raise ValueError("重定向过多 / Redirect limit")
        except InterruptedError:
            raise
        except (OSError, ValueError, http.client.HTTPException, UnicodeError, zlib.error) as exc:
            return Response(url, 0, {}, b"", chain, str(exc)[:160])

    def policy(self, url):
        u = urlsplit(url)
        origin = f"{u.scheme}://{u.netloc}"
        with self.lock:
            if origin not in self.policies:
                response = self.get(origin+"/robots.txt", limit=1024*1024, timeout=8, robots=False)
                present = response.code == 200 and b"<html" not in response.body[:512].lower()
                missing = response.code in (404, 410)
                mode = "published" if present else "missing" if missing else "unavailable"
                rules = Protego.parse(response.body.decode("utf-8-sig","replace") if present else "")
                self.policies[origin] = {"mode": mode, "code": response.code, "rules": rules, "url": response.url}
            return self.policies[origin]
