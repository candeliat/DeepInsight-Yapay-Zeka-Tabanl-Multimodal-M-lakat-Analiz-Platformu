"""Yük testi için OpenAI uyumlu sahte LLM. Süreler canlıdaki llm_usage ölçümlerine yakın.
Çalıştırma (bu klasörden): python -m uvicorn sahte_llm:app --port 8999"""
import asyncio, json, os, random, time
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, StreamingResponse

app = FastAPI()
SCALE = float(os.getenv("FAKE_LLM_SCALE", "1"))  # 0 = gecikmesiz
QUESTION = "Bir REST API tasarlarken sürümlemeyi nasıl yaparsınız ve geriye dönük uyumluluğu nasıl korursunuz?"
EVAL = {"technical_score": 72, "confidence_score": 65, "vocabulary_score": 70, "feedback": "Yük testi değerlendirmesi.",
        "strengths": ["Açık anlatım"], "improvements": ["Örnek verin"]}
calls = {"n": 0, "active": 0, "peak": 0}


def delay(p50: float) -> float:
    return random.lognormvariate(0, 0.45) * p50 * SCALE


def usage():
    return {"prompt_tokens": 800, "completion_tokens": 120, "total_tokens": 920}


@app.get("/stats")
def stats():
    return calls


@app.post("/v1/chat/completions")
async def chat(req: Request):
    body = await req.json()
    calls["n"] += 1; calls["active"] += 1; calls["peak"] = max(calls["peak"], calls["active"])
    try:
        wants_json = bool(body.get("response_format")) or "JSON" in json.dumps(body.get("messages", [])[-1:], ensure_ascii=False)
        content = json.dumps(EVAL, ensure_ascii=False) if wants_json else QUESTION
        model = body.get("model", "fake")
        if body.get("stream"):
            async def gen():
                await asyncio.sleep(delay(1.5))  # ilk parça
                words = content.split(" ")
                step = delay(3.0) / max(len(words), 1)
                for i, w in enumerate(words):
                    chunk = {"id": "x", "object": "chat.completion.chunk", "created": int(time.time()), "model": model,
                             "choices": [{"index": 0, "delta": {"content": (w if i == 0 else " " + w)}, "finish_reason": None}]}
                    yield f"data: {json.dumps(chunk, ensure_ascii=False)}\n\n"
                    await asyncio.sleep(step)
                end = {"id": "x", "object": "chat.completion.chunk", "created": int(time.time()), "model": model,
                       "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}], "usage": usage()}
                yield f"data: {json.dumps(end)}\n\ndata: [DONE]\n\n"
            return StreamingResponse(gen(), media_type="text/event-stream")
        await asyncio.sleep(delay(12.0 if wants_json else 5.0))
        return JSONResponse({"id": "x", "object": "chat.completion", "created": int(time.time()), "model": model,
                             "choices": [{"index": 0, "message": {"role": "assistant", "content": content}, "finish_reason": "stop"}],
                             "usage": usage()})
    finally:
        calls["active"] -= 1
