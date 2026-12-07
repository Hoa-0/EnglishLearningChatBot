"""Sinh dự đoán cho dev, chia đều cho các GPU. Chạy: torchrun --standalone --nproc_per_node=N gec_predict.py config.json"""
import json, os, sys, time
import torch
import torch.distributed as dist
from transformers import AutoTokenizer
from peft import PeftModel
from gec_lib import load_cfg, read_jsonl, rank_info, prompt_text, load_base, peak_memory

cfg = load_cfg(sys.argv[1])
rank, world, local_rank = rank_info()
if world > 1:
    dist.init_process_group("nccl" if torch.cuda.is_available() else "gloo")
info = load_cfg(os.path.join(cfg["SAVE_DIR"], "run_info.json"))       # đúng mô hình, 4-bit và đề lúc huấn luyện
cfg = dict(cfg, USE_4BIT=info["use_4bit"])
tok = AutoTokenizer.from_pretrained(cfg["SAVE_DIR"])
tok.padding_side = "left"
model = PeftModel.from_pretrained(load_base(cfg, local_rank, info["model"]), cfg["SAVE_DIR"]).eval()

@torch.no_grad()
def correct(sents, batch):
    out = []
    for i in range(0, len(sents), batch):
        chunk = sents[i:i + batch]
        x = tok([prompt_text(tok, info["instruction"], s) for s in chunk], return_tensors="pt", padding=True,
                add_special_tokens=False).to(model.device)
        max_new = int(max(len(tok(s)["input_ids"]) for s in chunk) * 1.5) + 16
        y = model.generate(**x, max_new_tokens=max_new, do_sample=False, pad_token_id=tok.pad_token_id)
        for row in y[:, x["input_ids"].shape[1]:]:
            out.append(tok.decode(row, skip_special_tokens=True).strip().split("\n")[0])
    return out

dev = read_jsonl(os.path.join(cfg["INPUT_DIR"], "dev.jsonl"))[:cfg.get("MAX_DEV") or None]
if rank == 0:                                     # thời gian một bài ~12 câu (~250 từ) trên một GPU
    t0 = time.time()
    correct([d["src"] for d in dev[:12]], 12)
    essay_sec = round(time.time() - t0, 2)
    print(f"Một bài ~12 câu: {essay_sec} giây trên một thiết bị")
mine = dev[rank::world]
if world > 1:
    dist.barrier()                                # mọi tiến trình bắt đầu cùng lúc để đo tốc độ chung
t_all = t0 = time.time()
preds = correct([d["src"] for d in mine], cfg["GEN_BATCH"])
shard = os.path.join(cfg["SAVE_DIR"], f"dev_pred.rank{rank}.jsonl")
with open(shard, "w", encoding="utf-8") as f:
    for d, p in zip(mine, preds):
        f.write(json.dumps({"id": d["id"], "pred": p}, ensure_ascii=False) + "\n")
print(f"[rank {rank}] {len(mine)} câu trong {(time.time() - t0) / 60:.1f} phút")
if world > 1:
    dist.barrier()
wall = time.time() - t_all
mem = peak_memory(world)
if rank == 0:                                     # ghép các phần theo đúng thứ tự dev
    got = {}
    for r in range(world):
        p = os.path.join(cfg["SAVE_DIR"], f"dev_pred.rank{r}.jsonl")
        got.update({d["id"]: d["pred"] for d in read_jsonl(p)})
        os.remove(p)
    with open(os.path.join(cfg["SAVE_DIR"], "dev_pred.jsonl"), "w", encoding="utf-8") as f:
        for d in dev:
            f.write(json.dumps({"id": d["id"], "pred": got[d["id"]]}, ensure_ascii=False) + "\n")
    print("Đã ghi", os.path.join(cfg["SAVE_DIR"], "dev_pred.jsonl"), f"({len(got)} câu)")
    pinfo = {"n_dev": len(dev), "num_gpus": world, "gen_batch": cfg["GEN_BATCH"], "use_4bit": cfg["USE_4BIT"],
             "minutes": round(wall / 60, 2), "sentences_per_sec": round(len(dev) / wall, 2),
             "essay_12_sentences_sec": essay_sec, "peak_memory": mem}
    with open(os.path.join(cfg["SAVE_DIR"], "predict_info.json"), "w") as f:
        json.dump(pinfo, f, indent=1)
    print(f"Toàn bộ dev: {pinfo['minutes']} phút, {pinfo['sentences_per_sec']} câu/giây trên {world} thiết bị")
if world > 1:
    dist.destroy_process_group()
