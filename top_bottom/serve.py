"""Ownership-safe local launcher and graceful shutdown request."""
import argparse
import asyncio
import secrets
import webbrowser

import httpx
import uvicorn

from .market import ROOT

PORT = 8057
STATE = ROOT / "state"
TOKEN = STATE / "stop-token"


async def serve(landing="/"):
    STATE.mkdir(exist_ok=True)
    with httpx.Client(timeout=2) as client:
        try:
            client.get(f"http://127.0.0.1:{PORT}/api/tb/health")
        except httpx.RequestError:
            pass
        else:
            raise SystemExit(f"Port {PORT} already serves HTTP")
    token = secrets.token_hex(16)
    TOKEN.write_text(token)
    flag = STATE / f"stop-{token}"
    server = uvicorn.Server(uvicorn.Config("top_bottom.app:app",host="127.0.0.1",port=PORT))
    async def monitor():
        while not server.started and not server.should_exit:
            await asyncio.sleep(.2)
        if server.started:
            await asyncio.to_thread(webbrowser.open,f"http://127.0.0.1:{PORT}")
        while not server.should_exit:
            if flag.exists():
                server.should_exit = True
            await asyncio.sleep(.4)
    worker = asyncio.create_task(monitor())
    try:
        await server.serve()
    finally:
        worker.cancel()
        await asyncio.gather(worker,return_exceptions=True)
        flag.unlink(missing_ok=True)
        if TOKEN.exists() and TOKEN.read_text()==token:
            TOKEN.unlink()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action",choices=["start","stop","health","history"])
    parser.add_argument("--wci", action="store_true")
    args = parser.parse_args()
    action = args.action
    if action=="start":
        asyncio.run(serve("/wci" if args.wci else "/"))
    elif action=="stop":
        if not TOKEN.exists():
            raise SystemExit("No launcher-owned server. Use Ctrl+C for a direct Uvicorn process.")
        token = TOKEN.read_text()
        if len(token)!=32 or any(c not in "0123456789abcdef" for c in token):
            raise SystemExit("Invalid stop token")
        (STATE / f"stop-{token}").touch()
        print("Graceful stop requested")
    elif action=="health":
        response = httpx.get(f"http://127.0.0.1:{PORT}/api/tb/health",timeout=5)
        response.raise_for_status()
        print(response.text)
    else:
        webbrowser.open(f"http://127.0.0.1:{PORT}/#download")


if __name__=="__main__":
    main()
