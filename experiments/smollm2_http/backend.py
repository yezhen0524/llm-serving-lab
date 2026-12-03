"""Loopback CPU backend for the fixed plain-text greedy workload."""
import hashlib
import json
import os
from pathlib import Path
import torch
from fastapi import FastAPI, HTTPException
from fastapi.responses import StreamingResponse
from transformers import AutoModelForCausalLM, AutoTokenizer
from serving.gateway import ChatRequest

PIN = json.loads(Path(__file__).with_name("pin.json").read_text())
MODEL = PIN["model"]
ROOT = Path(os.environ["MODEL_DIR"])
for name, expected in PIN["files"].items():
    with (ROOT/name).open("rb") as file:
        if hashlib.file_digest(file, "sha256").hexdigest() != expected:
            raise RuntimeError(f"Digest mismatch for {name}")
if set(p.name for p in ROOT.iterdir()) - (set(PIN["files"]) | {"receipt.json"}):
    raise RuntimeError("Unexpected snapshot files")
tok = AutoTokenizer.from_pretrained(ROOT, local_files_only=True, trust_remote_code=False)
model = AutoModelForCausalLM.from_pretrained(ROOT, local_files_only=True, trust_remote_code=False,
    use_safetensors=True, torch_dtype=torch.float32, attn_implementation="eager").eval()
app = FastAPI()


@app.get("/v1/models")
def models():
    return {"data":[{"id": MODEL}]}


def generate(ids, limit):
    generated = []
    cache = None
    current = torch.tensor([ids])
    text = ""
    for index in range(limit):
        with torch.inference_mode():
            output = model(input_ids=current, past_key_values=cache, use_cache=True)
            cache = output.past_key_values
            token = int(output.logits[0,-1].argmax().item())
            current = torch.tensor([[token]])
        generated.append(token)
        reason = "stop" if token == tok.eos_token_id else "length" if index+1 == limit else None
        decoded = tok.decode(generated, skip_special_tokens=True, clean_up_tokenization_spaces=False)
        stable = decoded if reason else decoded.split("\ufffd", 1)[0]
        if not stable.startswith(text):
            raise RuntimeError("Nonmonotonic decoded output")
        yield token, stable[len(text):], reason
        text = stable
        if reason:
            break


def usage(prompt, count):
    return {"prompt_tokens":prompt,"completion_tokens":count,"total_tokens":prompt+count}


@app.post("/v1/chat/completions")
def chat(req: ChatRequest):
    if (req.model != MODEL or req.temperature != 0 or len(req.messages)!=1 or
            req.messages[0].role != "user" or req.max_tokens > 32):
        raise HTTPException(422, "Expect one user prompt, greedy decoding and at most 32 tokens")
    ids = tok.encode(req.messages[0].content, add_special_tokens=False)
    if not ids or len(ids)+req.max_tokens > model.config.max_position_embeddings:
        raise HTTPException(422, "Prompt outside model context")
    steps = generate(ids, req.max_tokens)
    if not req.stream:
        records = list(steps)
        return {"choices":[{"message":{"role":"assistant","content":"".join(r[1] for r in records)},
                            "finish_reason":records[-1][2]}],"usage":usage(len(ids),len(records)),
                "lab_token_ids":[r[0] for r in records]}
    def stream():
        for count, (token, delta, reason) in enumerate(steps, 1):
            event = {"choices":[{"delta":{"content":delta},"finish_reason":None}],"lab_token_id":token}
            yield "data: "+json.dumps(event)+"\n\n"
        yield "data: "+json.dumps({"choices":[{"delta":{},"finish_reason":reason}]})+"\n\n"
        if req.stream_options and req.stream_options.include_usage:
            yield "data: "+json.dumps({"choices":[],"usage":usage(len(ids), count)})+"\n\n"
        yield "data: [DONE]\n\n"
    return StreamingResponse(stream(), media_type="text/event-stream")
