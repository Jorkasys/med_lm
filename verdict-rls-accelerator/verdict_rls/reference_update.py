import asyncio
import json
import logging
from pathlib import Path
import sys


async def refresh_reference(path):
    script = Path(__file__).resolve().parents[1] / "scripts" / "update_reference.py"
    while True:
        process = await asyncio.create_subprocess_exec(sys.executable, str(script), str(path))
        try:
            code = await process.wait()
            if code:
                logging.getLogger("uvicorn.error").warning("Reference update exited with code %s", code)
        finally:
            if process.returncode is None:
                process.terminate()
                await process.wait()
        await asyncio.sleep(3600)


def sync_status(path):
    try:
        return json.loads(path.with_suffix(".sync.json").read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
