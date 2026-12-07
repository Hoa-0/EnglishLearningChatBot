"""Hàm dùng chung cho gec_train.py và gec_predict.py (MR1, notebook mr1_qwen_gec_lora)."""
import json, os
import torch


def load_cfg(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def read_jsonl(p):
    with open(p, encoding="utf-8") as f:
        return [json.loads(l) for l in f if l.strip()]


def rank_info():
    """(rank, world_size, local_rank) — torchrun đặt các biến môi trường này. Gắn tiến trình với GPU local_rank."""
    rank, world, local = (int(os.environ.get("RANK", 0)), int(os.environ.get("WORLD_SIZE", 1)),
                          int(os.environ.get("LOCAL_RANK", 0)))
    if torch.cuda.is_available():
        torch.cuda.set_device(local)
    return rank, world, local


def compute_dtype():
    if not torch.cuda.is_available():
        return torch.float32                       # chỉ để chạy thử trên CPU
    return torch.bfloat16 if torch.cuda.is_bf16_supported() else torch.float16   # T4, P100: fp16


def peak_memory(world):
    """Bộ nhớ GPU cao nhất (GB) của từng tiến trình, gom về mọi tiến trình; None khi chạy CPU."""
    import torch.distributed as dist
    mine = None
    if torch.cuda.is_available():
        i = torch.cuda.current_device()
        mine = {"gpu": torch.cuda.get_device_name(i),
                "allocated_gb": round(torch.cuda.max_memory_allocated(i) / 2**30, 2),
                "reserved_gb": round(torch.cuda.max_memory_reserved(i) / 2**30, 2)}
    if world > 1 and dist.is_initialized():
        out = [None] * world
        dist.all_gather_object(out, mine)
        return out
    return [mine]


def prompt_text(tok, instruction, src):
    msgs = [{"role": "system", "content": "You are a careful English grammar corrector."},
            {"role": "user", "content": f"{instruction}\n\nSentence: {src}"}]
    return tok.apply_chat_template(msgs, tokenize=False, add_generation_prompt=True)


def load_base(cfg, local_rank, model_name=None):
    """Mô hình gốc trên GPU local_rank: QLoRA 4-bit (USE_4BIT) hoặc 16-bit."""
    from transformers import AutoModelForCausalLM, BitsAndBytesConfig
    name = model_name or cfg["MODEL_NAME"]
    dtype = compute_dtype()
    kw = {}
    if torch.cuda.is_available():
        # chuỗi "cuda:N", không dùng số N: transformers 5 (kernelize) lỗi với số nguyên khác 0
        kw["device_map"] = {"": f"cuda:{local_rank}"}
    if cfg["USE_4BIT"]:
        if not torch.cuda.is_available():
            raise RuntimeError("USE_4BIT cần GPU (bitsandbytes); trên CPU đặt USE_4BIT = False")
        kw["quantization_config"] = BitsAndBytesConfig(
            load_in_4bit=True, bnb_4bit_quant_type="nf4", bnb_4bit_use_double_quant=True,
            bnb_4bit_compute_dtype=dtype)
    else:
        kw["dtype"] = dtype
    return AutoModelForCausalLM.from_pretrained(name, **kw)
