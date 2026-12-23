"""Minimal OpenAI-compatible server on plain transformers, for small models and smoke tests (one request at
a time, slow). Use scripts/serve_vllm.sh for real work.

  python scripts/serve_hf.py --model Qwen/Qwen3.5-0.8B --port 8001
"""
import argparse
import base64
import io
import json
import re
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import torch
from PIL import Image


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--model", default="Qwen/Qwen3.5-0.8B")
    ap.add_argument("--adapter", help="LoRA folder from train/sft_vlm.py")
    ap.add_argument("--port", type=int, default=8001)
    ap.add_argument("--max-side", type=int, default=768)
    a = ap.parse_args()
    from transformers import AutoModelForImageTextToText, AutoProcessor
    proc = AutoProcessor.from_pretrained(a.model)
    dev = "cuda" if torch.cuda.is_available() else "cpu"
    model = AutoModelForImageTextToText.from_pretrained(a.model, dtype=torch.bfloat16).to(dev).eval()
    if a.adapter:
        from peft import PeftModel
        model = PeftModel.from_pretrained(model, a.adapter).merge_and_unload()
    lock = threading.Lock()

    def answer(body):
        images, msgs = [], []
        for m in body["messages"]:
            parts = m["content"] if isinstance(m["content"], list) else [{"type": "text", "text": m["content"]}]
            out = []
            for p in parts:
                if p["type"] == "image_url":
                    im = Image.open(io.BytesIO(base64.b64decode(p["image_url"]["url"].split(",", 1)[1]))).convert("RGB")
                    im.thumbnail((a.max_side, a.max_side))
                    images.append(im)
                    out.append({"type": "image"})
                else:
                    out.append({"type": "text", "text": p["text"]})
            msgs.append({"role": m["role"], "content": out})
        kw = body.get("chat_template_kwargs") or {}
        text = proc.apply_chat_template(msgs, tokenize=False, add_generation_prompt=True, **kw)
        inp = proc(text=[text], images=images or None, return_tensors="pt").to(dev)
        temp = float(body.get("temperature") or 0)
        extra = {"do_sample": True, "temperature": temp, "top_p": body.get("top_p", 1.0)} if temp > 0 else {"do_sample": False}
        stop = body.get("stop")
        if stop:
            extra.update(stop_strings=stop, tokenizer=proc.tokenizer)
        with lock, torch.inference_mode():
            out = model.generate(**inp, max_new_tokens=int(body.get("max_tokens", 256)), **extra)
        new = out[0, inp["input_ids"].shape[1]:]
        s = proc.tokenizer.decode(new, skip_special_tokens=True)
        if kw.get("enable_thinking") and "</think>" in s:
            s = "<think>" + s.replace("<think>", "", 1)
        for x in ([stop] if isinstance(stop, str) else stop or []):
            s = s.split(x)[0] if s.split(x)[0].strip() else s.strip().split(x)[0]
        return re.sub(r"^<think>\s*</think>\s*", "", s), len(new)

    class H(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *x):
            pass

        def send(self, code, obj):
            b = json.dumps(obj).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)

        def do_GET(self):
            self.send(200, {"status": "ok"})

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            t0 = time.time()
            try:
                s, n = answer(body)
            except Exception as e:
                self.send(500, {"error": repr(e)[:300]})
                return
            print(f"{time.time() - t0:.2f}s {n} tokens: {s[:90]!r}", flush=True)
            self.send(200, {"choices": [{"message": {"role": "assistant", "content": s}, "finish_reason": "stop"}],
                            "usage": {"completion_tokens": n}})

    print(f"serving {a.model} on 127.0.0.1:{a.port}", flush=True)
    srv = ThreadingHTTPServer(("127.0.0.1", a.port), H)
    srv.handle_error = lambda *x: None                    # a client that hung up is not worth a stack trace
    srv.serve_forever()


if __name__ == "__main__":
    main()
