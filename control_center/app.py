import asyncio
import contextlib
import hashlib
import json
import os
import time
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from monitor import Monitor, artifact_files, ROOT, redact

from terminal import router
MONITOR=Monitor()
PORT=8765

def permitted_host(host):
    return host in {"127.0.0.1:8765","localhost:8765"}

def permitted_origin(origin):
    return origin is None or origin in {"http://127.0.0.1:8765","http://localhost:8765"}

async def sampling():
    while True:
        try:
            await asyncio.to_thread(MONITOR.sample)
        except Exception as exc:
            MONITOR.data={"at":None,"monitor_error":redact(exc)}
        await asyncio.sleep(5)

@asynccontextmanager
async def lifespan(app):
    worker=asyncio.create_task(sampling())
    shadow=asyncio.create_task(shadow_loop()) if market_hub.enabled else None
    observer=asyncio.create_task(alpha_loop())
    yield
    observer.cancel()
    if shadow:shadow.cancel()
    worker.cancel()
    with contextlib.suppress(asyncio.CancelledError):
        await worker

async def shadow_loop():
    while True:
        started=time.monotonic()
        try:
            await asyncio.to_thread(market_hub.record_runtime)
        except Exception as exc:
            import logging
            logging.warning("shadow failed %s",type(exc).__name__)
        await asyncio.sleep(max(1,60-time.monotonic()+started))

app=FastAPI(lifespan=lifespan,docs_url=None,redoc_url=None,openapi_url=None)

import alpha_api
async def alpha_loop():
    while True:
        try:await asyncio.to_thread(alpha_api.record)
        except Exception as exc:
            import logging
            logging.warning("alpha observation %s",type(exc).__name__)
        await asyncio.sleep(20)

app.include_router(router)
app.include_router(alpha_api.router)
import market_hub
if market_hub.enabled:app.include_router(market_hub.router)

@app.middleware("http")
async def local_only(request:Request, call_next):
    if not permitted_host(request.headers.get("host","")) or not permitted_origin(request.headers.get("origin")):
        return JSONResponse({"detail":"仅允许本机同源访问"},status_code=403)
    if request.method not in {"GET","HEAD"} and not (request.method=="POST" and request.url.path=="/api/v3/alpha/switch"):
        return JSONResponse({"detail":"只读接口"},status_code=405)
    response=await call_next(request)
    response.headers["X-Content-Type-Options"]="nosniff"
    response.headers["Cache-Control"]="no-store"
    response.headers["Content-Security-Policy"]="default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; connect-src 'self' ws://127.0.0.1:8765 ws://localhost:8765; img-src 'self' data:; frame-ancestors 'none'"
    return response

@app.get("/api/health")
def health():
    return {"service":"CESH Control Center","pid":os.getpid(),"readonly":True,"port":PORT}

@app.get("/api/snapshot")
def snapshot():
    return MONITOR.data

@app.get("/api/logs")
def logs(module:str="",level:str="",task:str="",since:str="",until:str="",q:str=""):
    rows=MONITOR.data.get("logs",[])
    return [r for r in rows if (not module or r["module"]==module) and
        (not level or r["level"]==level) and (not task or task.lower() in r["task"].lower()) and
        (not since or r["at"] and r["at"]>=since) and (not until or r["at"] and r["at"]<=until) and
        (not q or q.lower() in r["message"].lower())]

def registered():
    return {hashlib.sha256(str(p.resolve()).encode()).hexdigest()[:24]:p for p in artifact_files()}

@app.get("/api/artifacts")
def artifacts():
    return [dict(id=key,name=p.name,size=p.stat().st_size,relative=str(p.relative_to(ROOT.parent)))
            for key,p in registered().items()]

@app.get("/api/artifacts/{key}")
def artifact(key:str):
    file=registered().get(key)
    if file is None:
        raise HTTPException(404,"文件未登记")
    if file.stat().st_size>2_000_000:
        raise HTTPException(413,"文件超过预览上限，请本地打开")
    return JSONResponse({"name":file.name,"text":redact(file.read_text(encoding="utf8",errors="replace"))})

@app.websocket("/ws")
async def socket(ws:WebSocket):
    if not permitted_host(ws.headers.get("host","")) or not permitted_origin(ws.headers.get("origin")):
        await ws.close(code=1008)
        return
    await ws.accept()
    try:
        while True:
            await ws.send_json(MONITOR.data)
            await asyncio.sleep(5)
    except (WebSocketDisconnect,RuntimeError):
        return

if (ROOT/"dist/assets").exists():
    app.mount("/assets",StaticFiles(directory=ROOT/"dist/assets"),name="assets")

@app.get("/")
def index():
    if not (ROOT/"dist/index.html").exists():
        raise HTTPException(503,"前端尚未构建")
    return FileResponse(ROOT/"dist/index.html")

if __name__=="__main__":
    import uvicorn
    uvicorn.run(app,host="127.0.0.1",port=PORT,log_level="warning")
