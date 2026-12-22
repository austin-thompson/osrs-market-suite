import argparse
import sqlite3
from pathlib import Path

import uvicorn
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware

from catalogue import ITEMS, catalogue, pins

app = FastAPI(title="OSRS Market", openapi_url=None)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])
DATABASE = Path.home() / ".osrs-market" / "market.sqlite3"


@app.get("/market.js")
def script():
    return FileResponse(Path(__file__).with_name("market.js"), media_type="text/javascript")


@app.get("/catalogue")
def snapshot():
    return catalogue()


def watchlist(item_id=None, pinned=False):
    try:
        return pins(DATABASE, item_id, pinned)
    except (sqlite3.Error, OSError) as exc:
        raise HTTPException(503, "Watchlist storage unavailable") from exc


@app.get("/pins")
def saved():
    return watchlist()


@app.put("/pins/{item_id}")
@app.delete("/pins/{item_id}")
def change(item_id: int, request: Request):
    if item_id not in ITEMS:
        raise HTTPException(404, "Unknown item")
    return watchlist(item_id, request.method == "PUT")


@app.get("/")
async def home() -> FileResponse:
    return FileResponse(Path(__file__).with_name("index.html"))


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Start OSRS Market on localhost")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("--port must be in 1..65535")
    uvicorn.run(app, host="127.0.0.1", port=args.port, proxy_headers=False)
