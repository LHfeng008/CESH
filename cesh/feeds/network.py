"""Resolve public feed hosts without changing Windows settings; retain TLS hostname."""
import ipaddress
import json
import socket
import ssl
import time
from http.client import HTTPSConnection,HTTPException
from urllib.parse import urlsplit
from urllib.request import urlopen

_cache={}
def connect_host(host):
    try:
        socket.getaddrinfo(host,443,type=socket.SOCK_STREAM)
        return host
    except socket.gaierror:
        cached=_cache.get(host)
        if cached and cached[1]>time.monotonic(): return cached[0]
        with urlopen("https://dns.google/resolve?type=A&name="+host,timeout=5) as r:
            addresses=json.load(r).get("Answer",[])
        for a in addresses:
            if a["type"]==1 and ipaddress.ip_address(a["data"]).is_global:
                _cache[host]=(a["data"],time.monotonic()+min(300,a["TTL"]))
                return a["data"]
        raise

class PublicHTTPS(HTTPSConnection):
    def connect(self):
        sock=socket.create_connection((connect_host(self.host),self.port),self.timeout)
        self.sock=self._context.wrap_socket(sock,server_hostname=self.host)

def fetch(f,url):
    dest=urlsplit(url)
    client=PublicHTTPS(dest.hostname,timeout=20 if f.source=="RPC-ethereum" else 12,context=ssl.create_default_context())
    try:
        body=json.dumps(f.body).encode() if f.body else None
        client.request("POST" if body else "GET",dest.path+("?"+dest.query if dest.query else ""),body,
                       {"User-Agent":"CESH-public-data/2","Content-Type":"application/json"})
        r=client.getresponse()
        payload=r.read()
        wait=r.getheader("Retry-After","0")
        return payload,None if r.status==200 else f"HTTP {r.status}",int(wait) if wait.isdigit() and int(wait)>0 else (120 if r.status in (418,429) else 0)
    except (OSError,ValueError,HTTPException) as e:
        return None,str(e),0
    finally: client.close()
