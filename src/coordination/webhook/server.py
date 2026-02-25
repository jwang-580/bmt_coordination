from __future__ import annotations

import os
from fastapi import FastAPI, Request, Response
from coordination.config import load_settings
from coordination.storage.queue import MessageQueue

app = FastAPI()


@app.get("/webhook")
async def validate(request: Request) -> Response:
    # Microsoft Graph validation handshake
    validation_token = request.query_params.get("validationToken")
    if validation_token:
        return Response(content=validation_token, media_type="text/plain")
    return Response(status_code=400)


@app.post("/webhook")
async def receive(request: Request) -> dict:
    settings = load_settings()
    data_dir = settings.data_dir
    os.makedirs(data_dir, exist_ok=True)
    queue = MessageQueue(os.path.join(data_dir, "queue.jsonl"))

    payload = await request.json()
    for item in payload.get("value", []):
        client_state = item.get("clientState")
        if settings.graph_webhook_validation_token and client_state != settings.graph_webhook_validation_token:
            continue
        resource_data = item.get("resourceData", {})
        message_id = resource_data.get("id")
        if message_id:
            queue.enqueue(message_id)
    return {"status": "ok"}


def main() -> None:
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8088)


if __name__ == "__main__":
    main()
