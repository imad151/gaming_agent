"""LoRA / QLoRA fine-tuning of a vision-language model on samples.jsonl (from make_vlm_data.py or
collect_traces.py). Plain PyTorch loop; one process per GPU with torchrun.

  torchrun --nproc_per_node 2 train/sft_vlm.py --model Qwen/Qwen3.8-27B --qlora --data data/vlm/train data/traces --out models/coach_lora
  python train/sft_vlm.py --model Qwen/Qwen3.5-0.8B --data data/vlm/smoke --steps 6 --batch 1 --accum 2 --out models/sft_smoke
  python train/sft_vlm.py --merge models/coach_lora --model Qwen/Qwen3.8-27B --out models/coach_merged
Resolution: --side is the long side of the picture. Only the reply is trained on.
"""
import argparse
import json
import math
import os
import random
import time
from pathlib import Path

import torch
from PIL import Image


def load_samples(dirs, kinds):
    rows = []
    for d in dirs:
        p = Path(d)
        for line in (p / "samples.jsonl").read_text(encoding="utf-8").splitlines():
            r = json.loads(line)
            if kinds and r["kind"] not in kinds:
                continue
            r["images"] = [str(p / i) for i in (r.get("images") or ([r["image"]] if r.get("image") else []))]
            rows.append(r)
    if not rows:
        raise SystemExit("no samples")
    return rows


class Collate:
    def __init__(self, proc, side):
        self.proc, self.side = proc, side

    def __call__(self, rows):
        texts, prompts, images = [], [], []
        for r in rows:
            user = [{"type": "image"} for _ in r["images"]] + [{"type": "text", "text": r["user"]}]
            msgs = [{"role": "system", "content": [{"type": "text", "text": r["system"]}]}, {"role": "user", "content": user}]
            head = self.proc.apply_chat_template(msgs, tokenize=False, add_generation_prompt=True, enable_thinking=False)
            prompts.append(head)
            texts.append(head + r["assistant"] + self.proc.tokenizer.eos_token)
            for p in r["images"]:
                im = Image.open(p).convert("RGB")
                s = self.side / max(im.size)
                images.append(im.resize((max(32, round(im.width * s)), max(32, round(im.height * s)))))
        self.proc.tokenizer.padding_side = "right"
        enc = self.proc(text=texts, images=images or None, return_tensors="pt", padding=True)
        labels = enc["input_ids"].clone()
        tail = [len(self.proc.tokenizer(r["assistant"] + self.proc.tokenizer.eos_token, add_special_tokens=False)["input_ids"]) for r in rows]
        for i, n in enumerate(tail):
            end = int(enc["attention_mask"][i].sum())
            labels[i, :max(0, end - n)] = -100
            labels[i, end:] = -100
        enc["labels"] = labels
        return enc


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--model", default="Qwen/Qwen3.8-27B")
    ap.add_argument("--data", nargs="+", default=["data/vlm/train"])
    ap.add_argument("--val")
    ap.add_argument("--kinds", nargs="*", help="coach actor (default: all)")
    ap.add_argument("--out", default="models/coach_lora")
    ap.add_argument("--qlora", action="store_true", help="4-bit base weights (needed for 27B on 32 GB cards)")
    ap.add_argument("--rank", type=int, default=32)
    ap.add_argument("--lr", type=float, default=1e-4)
    ap.add_argument("--steps", type=int, default=2000, help="optimizer steps")
    ap.add_argument("--batch", type=int, default=1)
    ap.add_argument("--accum", type=int, default=8)
    ap.add_argument("--side", type=int, default=768)
    ap.add_argument("--save-every", type=int, default=200)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--merge", help="merge this adapter into --model, write to --out, and stop")
    a = ap.parse_args()
    from peft import LoraConfig, PeftModel, get_peft_model, prepare_model_for_kbit_training
    from transformers import AutoModelForImageTextToText, AutoProcessor, BitsAndBytesConfig
    if a.merge:
        m = AutoModelForImageTextToText.from_pretrained(a.model, dtype=torch.bfloat16, device_map="cpu")
        PeftModel.from_pretrained(m, a.merge).merge_and_unload().save_pretrained(a.out)
        AutoProcessor.from_pretrained(a.model).save_pretrained(a.out)
        print("merged ->", a.out)
        return
    rank, world = int(os.environ.get("LOCAL_RANK", 0)), int(os.environ.get("WORLD_SIZE", 1))
    if world > 1:
        torch.distributed.init_process_group("nccl")
        torch.cuda.set_device(rank)
    dev = f"cuda:{rank}" if torch.cuda.is_available() else "cpu"
    say = print if rank == 0 else (lambda *x, **k: None)
    if torch.cuda.is_available():
        torch.cuda.set_per_process_memory_fraction(0.92, rank)      # fail cleanly instead of spilling into system memory (WSL)
    random.seed(a.seed + rank)
    torch.manual_seed(a.seed)
    proc = AutoProcessor.from_pretrained(a.model)
    q = BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_quant_type="nf4", bnb_4bit_use_double_quant=True,
                           bnb_4bit_compute_dtype=torch.bfloat16) if a.qlora else None
    model = AutoModelForImageTextToText.from_pretrained(a.model, dtype=torch.bfloat16, quantization_config=q, device_map={"": dev})
    model.config.use_cache = False
    if a.qlora:
        model = prepare_model_for_kbit_training(model, gradient_checkpointing_kwargs={"use_reentrant": False})
    else:
        model.gradient_checkpointing_enable(gradient_checkpointing_kwargs={"use_reentrant": False})
        model.enable_input_require_grads()
    # every linear layer of the language model; the vision tower stays frozen
    names = {n.split(".")[-1] for n, m in model.named_modules() if isinstance(m, torch.nn.Linear) and "visual" not in n and "vision" not in n and "lm_head" not in n}
    pattern = r"^(?!.*(visual|vision|lm_head|mtp)).*\.(" + "|".join(sorted(names)) + ")$"
    model = get_peft_model(model, LoraConfig(r=a.rank, lora_alpha=2 * a.rank, lora_dropout=0.0, target_modules=pattern, task_type="CAUSAL_LM"))
    params = [p for p in model.parameters() if p.requires_grad]
    say(f"trainable {sum(p.numel() for p in params) / 1e6:.1f}M on {sorted(names)}")
    rows = load_samples(a.data, a.kinds)
    val = load_samples([a.val], a.kinds) if a.val else []
    say(f"{len(rows)} training samples, {len(val)} validation samples")
    col = Collate(proc, a.side)
    opt = torch.optim.AdamW(params, a.lr, weight_decay=0.0)
    lr = lambda s: min(1.0, (s + 1) / max(1, a.steps // 20)) * (0.1 + 0.9 * 0.5 * (1 + math.cos(math.pi * s / a.steps)))
    out = Path(a.out)
    order, t0 = [], time.time()

    def batches():
        nonlocal order
        while True:
            if len(order) < a.batch:
                order = list(range(rank, len(rows), world))
                random.shuffle(order)
            yield [rows[order.pop()] for _ in range(min(a.batch, len(order)))]

    @torch.no_grad()
    def evaluate():
        model.eval()
        ls = [model(**col([r]).to(dev)).loss.item() for r in val[rank:48 * world:world]]
        model.train()
        return sum(ls) / max(1, len(ls))
    it = batches()
    model.train()
    for step in range(a.steps):
        for g in opt.param_groups:
            g["lr"] = a.lr * lr(step)
        tot = 0.0
        for _ in range(a.accum):
            loss = model(**col(next(it)).to(dev)).loss / a.accum
            loss.backward()
            tot += loss.item()
        if world > 1:                                              # adapters are small: average their gradients by hand
            for p in params:
                if p.grad is not None:
                    torch.distributed.all_reduce(p.grad)
                    p.grad /= world
        torch.nn.utils.clip_grad_norm_(params, 1.0)
        opt.step()
        opt.zero_grad(set_to_none=True)
        if step < 5 or (step + 1) % 10 == 0:
            say(f"step {step + 1}/{a.steps} loss {tot:.4f} {(time.time() - t0) / (step + 1):.1f}s/step "
                f"mem {torch.cuda.max_memory_allocated() / 1e9:.1f} GB", flush=True)
        if (step + 1) % a.save_every == 0 or step + 1 == a.steps:
            v = evaluate() if val else float("nan")
            if rank == 0:
                model.save_pretrained(out)
                proc.save_pretrained(out)
                say(f"saved {out} (validation loss {v:.4f})", flush=True)
    if world > 1:
        torch.distributed.destroy_process_group()


if __name__ == "__main__":
    main()
