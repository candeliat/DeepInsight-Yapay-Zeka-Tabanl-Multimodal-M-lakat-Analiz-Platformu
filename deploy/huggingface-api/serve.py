"""Single ASGI process: existing FastAPI routes plus a mounted Gradio GPU app."""
import os
from pathlib import Path

import gradio as gr


def mount_api(demo, username, password, max_bytes):
    # Called by app.py after its ZeroGPU decorators and model initialization.
    from app.main import app as business_api
    return gr.mount_gradio_app(
        business_api, demo.queue(max_size=2, default_concurrency_limit=1),
        path="/analysis", auth=(username, password), max_file_size=max_bytes,
        show_error=False, ssr_mode=False,
        blocked_paths=[str(Path(__file__).resolve().parent / "app")],
    )
