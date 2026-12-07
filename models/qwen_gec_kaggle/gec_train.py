"""Huấn luyện LoRA / QLoRA sửa câu. Chạy: torchrun --standalone --nproc_per_node=N gec_train.py config.json"""
import json, math, os, random, sys, time
import torch
from transformers import AutoTokenizer, Trainer, TrainingArguments, set_seed
from peft import LoraConfig, get_peft_model, prepare_model_for_kbit_training
from gec_lib import load_cfg, read_jsonl, rank_info, compute_dtype, prompt_text, load_base, peak_memory

cfg = load_cfg(sys.argv[1])
rank, world, local_rank = rank_info()
set_seed(cfg["SEED"])
tok = AutoTokenizer.from_pretrained(cfg["MODEL_NAME"])
tok.padding_side = "right"

# Mọi tiến trình dựng cùng một tập (cùng seed); Trainer chia dữ liệu giữa các GPU bằng DistributedSampler.
# Tập kiểm định (VAL_SIZE cặp) tách từ train.jsonl, KHÔNG dùng W&I dev (dev để báo cáo kết quả cuối).
train_all = read_jsonl(os.path.join(cfg["INPUT_DIR"], "train.jsonl"))
random.Random(cfg["SEED"]).shuffle(train_all)
val_raw = train_all[:cfg["VAL_SIZE"]]
train = train_all[cfg["VAL_SIZE"]:][:cfg["MAX_TRAIN"]]

def encode(ex):
    p = tok(prompt_text(tok, cfg["INSTRUCTION"], ex["src"]), add_special_tokens=False)["input_ids"]
    a = tok(ex["tgt"] + tok.eos_token, add_special_tokens=False)["input_ids"]
    return None if len(p) + len(a) > cfg["MAX_LEN"] else {"input_ids": p + a, "labels": [-100] * len(p) + a}

enc = [e for e in map(encode, train) if e is not None]
val = [e for e in map(encode, val_raw) if e is not None]
if rank == 0:
    print(f"{world} tiến trình | train giữ {len(enc)}/{len(train)} mẫu, kiểm định {len(val)}/{len(val_raw)} "
          f"(bỏ mẫu dài hơn MAX_LEN = {cfg['MAX_LEN']} token) | 4-bit: {cfg['USE_4BIT']} | dtype {compute_dtype()}")

def collate(batch):
    n = max(len(b["input_ids"]) for b in batch)
    pad = tok.pad_token_id
    return {"input_ids": torch.tensor([b["input_ids"] + [pad] * (n - len(b["input_ids"])) for b in batch]),
            "labels": torch.tensor([b["labels"] + [-100] * (n - len(b["labels"])) for b in batch]),
            "attention_mask": torch.tensor([[1] * len(b["input_ids"]) + [0] * (n - len(b["input_ids"]))
                                            for b in batch])}

model = load_base(cfg, local_rank)
gc_kw = {"use_reentrant": False}                  # cần cho DDP + gradient checkpointing
if cfg["USE_4BIT"]:
    model = prepare_model_for_kbit_training(model, use_gradient_checkpointing=True,
                                            gradient_checkpointing_kwargs=gc_kw)
else:
    model.gradient_checkpointing_enable(gradient_checkpointing_kwargs=gc_kw)
    model.enable_input_require_grads()
model = get_peft_model(model, LoraConfig(
    r=cfg["LORA_R"], lora_alpha=cfg["LORA_ALPHA"], lora_dropout=cfg["LORA_DROPOUT"], task_type="CAUSAL_LM",
    target_modules=["q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj"]))
for p in model.parameters():                      # tham số LoRA ở fp32: AMP fp16 không unscale được gradient fp16
    if p.requires_grad:
        p.data = p.data.float()
n_trainable = sum(p.numel() for p in model.parameters() if p.requires_grad)
n_total = sum(p.numel() for p in model.parameters())
if rank == 0:
    model.print_trainable_parameters()

on_gpu = torch.cuda.is_available()
bf16 = on_gpu and torch.cuda.is_bf16_supported()
# Tự tính số bước warmup (3 %): transformers 5 đã bỏ warmup_ratio, số nguyên chạy được ở cả 4.x và 5.x.
steps_per_epoch = math.ceil(math.ceil(len(enc) / (cfg["PER_DEVICE_BATCH"] * world)) / cfg["GRAD_ACCUM"])
total_steps = cfg.get("MAX_STEPS", -1) if cfg.get("MAX_STEPS", -1) > 0 else steps_per_epoch * cfg["EPOCHS"]
args = TrainingArguments(
    output_dir=cfg["CKPT_DIR"], num_train_epochs=cfg["EPOCHS"], learning_rate=cfg["LR"],
    per_device_train_batch_size=cfg["PER_DEVICE_BATCH"], gradient_accumulation_steps=cfg["GRAD_ACCUM"],
    max_steps=cfg.get("MAX_STEPS", -1), lr_scheduler_type="cosine", warmup_steps=max(1, round(0.03 * total_steps)),
    logging_steps=cfg["LOGGING_STEPS"], save_strategy="steps", save_steps=500, save_total_limit=2,
    fp16=on_gpu and not bf16, bf16=bf16, optim="paged_adamw_8bit" if cfg["USE_4BIT"] else "adamw_torch",
    seed=cfg["SEED"], report_to="none", remove_unused_columns=False, ddp_find_unused_parameters=False,
    ddp_backend="nccl" if on_gpu else "gloo", use_cpu=not on_gpu,
    # loss kiểm định trước khi học (eval_on_start) và mỗi EVAL_STEPS bước; chỉ tính loss, không giữ logits (tránh tràn bộ nhớ)
    eval_strategy="steps" if val else "no", eval_steps=cfg["EVAL_STEPS"], eval_on_start=bool(val),
    per_device_eval_batch_size=cfg["PER_DEVICE_BATCH"], prediction_loss_only=True)
trainer = Trainer(model=model, args=args, train_dataset=enc, eval_dataset=val or None, data_collator=collate)
t0 = time.time()
trainer.train()
minutes = round((time.time() - t0) / 60, 1)
final_eval = None                                 # loss kiểm định sau bước cuối (chỉ tính thêm nếu lịch chưa tính)
if val:
    last = [e for e in trainer.state.log_history if "eval_loss" in e]
    if last and last[-1].get("step") == trainer.state.global_step:
        final_eval = last[-1]["eval_loss"]
    else:
        final_eval = trainer.evaluate()["eval_loss"]
mem = peak_memory(world)


def save_curves(log, d):
    """loss.csv (step, train_loss, eval_loss) và loss.png cho báo cáo."""
    rows = {}
    for e in log:
        for k_in, k_out in (("loss", "train_loss"), ("eval_loss", "eval_loss")):
            if k_in in e and "step" in e:
                rows.setdefault(int(e["step"]), {})[k_out] = float(e[k_in])
    with open(os.path.join(d, "loss.csv"), "w", encoding="utf-8") as f:
        f.write("step,train_loss,eval_loss\n")
        for st in sorted(rows):
            f.write(f"{st},{rows[st].get('train_loss', '')},{rows[st].get('eval_loss', '')}\n")
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        print("Không có matplotlib: chỉ ghi loss.csv")
        return
    fig, ax = plt.subplots(figsize=(7, 4))
    for key, label, style in (("train_loss", "train", "-"), ("eval_loss", "kiểm định", "o-")):
        pts = [(st, r[key]) for st, r in sorted(rows.items()) if key in r]
        if pts:
            ax.plot(*zip(*pts), style, label=label, markersize=4)
    ax.set_xlabel("bước (optimizer step)")
    ax.set_ylabel("cross-entropy loss (token câu trả lời)")
    ax.set_title(f"{cfg['MODEL_NAME'].split('/')[-1]} · {'QLoRA 4-bit' if cfg['USE_4BIT'] else 'LoRA 16-bit'}")
    ax.grid(alpha=0.3)
    ax.legend()
    fig.tight_layout()
    fig.savefig(os.path.join(d, "loss.png"), dpi=150)
    plt.close(fig)


if trainer.is_world_process_zero():
    trainer.save_model(cfg["SAVE_DIR"])
    tok.save_pretrained(cfg["SAVE_DIR"])
    with open(os.path.join(cfg["SAVE_DIR"], "run_info.json"), "w") as f:
        json.dump({"model": cfg["MODEL_NAME"], "use_4bit": cfg["USE_4BIT"], "n_train": len(enc),
                   "lora": [cfg["LORA_R"], cfg["LORA_ALPHA"], cfg["LORA_DROPOUT"]], "lr": cfg["LR"],
                   "epochs": cfg["EPOCHS"], "num_gpus": world, "effective_batch":
                   cfg["PER_DEVICE_BATCH"] * cfg["GRAD_ACCUM"] * world, "seed": cfg["SEED"],
                   "instruction": cfg["INSTRUCTION"], "minutes": minutes, "max_len": cfg["MAX_LEN"],
                   "n_train_sampled": len(train), "dropped_train": len(train) - len(enc),
                   "n_val": len(val), "dropped_val": len(val_raw) - len(val), "eval_steps": cfg["EVAL_STEPS"],
                   "final_eval_loss": final_eval, "optimizer_steps": trainer.state.global_step,
                   "trainable_params": n_trainable, "total_params": n_total,
                   "trainable_pct": round(100 * n_trainable / n_total, 3), "peak_memory": mem,
                   "log": trainer.state.log_history}, f, indent=1)
    save_curves(trainer.state.log_history, cfg["SAVE_DIR"])
    print(f"Huấn luyện xong sau {minutes} phút, loss kiểm định cuối {final_eval}; đã lưu adapter vào {cfg['SAVE_DIR']}")
    for i, m in enumerate(mem):
        print(f"  GPU {i}: {m}")
