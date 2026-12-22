import argparse
from pathlib import Path

import uvicorn
from fastapi import FastAPI
from fastapi.responses import FileResponse

app = FastAPI(title="OSRS Market", openapi_url=None)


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
