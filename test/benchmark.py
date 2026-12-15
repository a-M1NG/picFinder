#!/usr/bin/env python3
"""
benchmark.py — Chapter 6 benchmark experiments for the thesis.
Uses existing functions from app.py and modules.py directly.

Usage:
    cd /home/ming/Programming/webdev/PicSearcher
    conda run -n webdev python test/benchmark.py

Output:
    - test/benchmark_results.json      Structured experiment data
    - test/figures/                     Plots (Figures 6.3–6.6)
"""

import os, sys, time, json, statistics, warnings
import numpy as np
from PIL import Image
import torch
import faiss
import mysql.connector

warnings.filterwarnings("ignore")

# =========================================================================
# 0. Setup
# =========================================================================
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.abspath(os.path.join(SCRIPT_DIR, ".."))
os.chdir(PROJECT_ROOT)
sys.path.insert(0, PROJECT_ROOT)

print("=" * 60)
print("  第六章 基准实验")
print("=" * 60)
device_label = "cuda" if torch.cuda.is_available() else "cpu"
print(f"PyTorch {torch.__version__}  FAISS {faiss.__version__}  Device: {device_label}")
if torch.cuda.is_available():
    print(f"GPU: {torch.cuda.get_device_name(0)}  "
          f"VRAM: {torch.cuda.get_device_properties(0).total_memory/1024**3:.1f} GB")

# Import app (loads models + FAISS index + all modules functions)
os.environ.setdefault("HF_ENDPOINT", "https://hf-mirror.com")
print("Loading models & FAISS index ...")
from app import (search_by_text, vector_index, text_model, tokenizer,
                 image_model, preprocess)
from modules import (DB_CONFIG, TOP_K, TOP_P, get_image_hash_by_id, get_image_tags,
                     get_image_path_by_hash, get_image_id_by_hash,
                     search_images_by_tags)

print(f"FAISS vectors: {vector_index.ntotal}  top_k={TOP_K}  top_p={TOP_P}")
RESULTS = {}

# =========================================================================
#  Query constants
# =========================================================================

QUERIES_8 = [
    ("海滩上的日落", "中文", "场景描述"),
    ("close-up shots of pink flowers", "英文", "物体描述"),
    ("繁忙的城市街道夜景", "中文", "场景描述"),
    ("mountain landscape with snow", "英文", "场景描述"),
    ("可爱的小猫", "中文", "物体描述"),
    ("abstract geometric patterns", "英文", "抽象概念"),
    ("蓝天白云下的草原", "中文", "场景描述"),
    ("delicious food on a table", "英文", "场景描述"),
]

TAG_COMBOS = [
    ["flower", "tree"], ["outdoor", "water"], ["building", "sky"],
    ["animal", "grass"], ["sunset", "ocean"],
]

QUERIES_20 = [
    (1, "海滩上的日落", "中文", "具体"),
    (2, "城市夜景中的霓虹灯", "中文", "具体"),
    (3, "盛开的花朵特写", "中文", "具体"),
    (4, "山间湖泊的倒影", "中文", "具体"),
    (5, "可爱的小狗在草地上", "中文", "具体"),
    (6, "sunset on the beach", "英文", "具体"),
    (7, "city skyline at night", "英文", "具体"),
    (8, "close-up of colorful flowers", "英文", "具体"),
    (9, "mountain lake reflection", "英文", "具体"),
    (10, "cute cat sleeping on sofa", "英文", "具体"),
    (11, "宁静的自然风光", "中文", "抽象"),
    (12, "温暖的室内氛围", "中文", "抽象"),
    (13, "充满活力的城市生活", "中文", "抽象"),
    (14, "孤独的行者", "中文", "抽象"),
    (15, "壮丽的自然奇观", "中文", "抽象"),
    (16, "peaceful morning atmosphere", "英文", "抽象"),
    (17, "vibrant street life", "英文", "抽象"),
    (18, "loneliness and solitude", "英文", "抽象"),
    (19, "warmth and comfort", "英文", "抽象"),
    (20, "majestic natural wonder", "英文", "抽象"),
]


# =========================================================================
#  Helpers
# =========================================================================

def mean_std(vals):
    m = statistics.mean(vals)
    return m, statistics.stdev(vals) if len(vals) > 1 else 0.0


def warmup_then_time(func, args_iter, warmup=5, trials=20):
    """Cycle over args_iter: warmup iterations (discarded) then timed."""
    args_list = list(args_iter)
    n = len(args_list)
    for i in range(warmup):
        func(*args_list[i % n])
    times = []
    for i in range(trials):
        t0 = time.perf_counter()
        func(*args_list[i % n])
        times.append((time.perf_counter() - t0) * 1000)
    return times


def cuda_sync():
    if torch.cuda.is_available():
        torch.cuda.synchronize()


def get_meta(ids):
    """Fetch metadata for a list of image IDs."""
    out = []
    for iid in ids:
        h = get_image_hash_by_id(int(iid))
        if h is None:
            continue
        out.append({"id": int(iid), "hash": h,
                     "tags": get_image_tags(h),
                     "path": get_image_path_by_hash(h)})
    return out


# =========================================================================
#  Experiment 1: Text Semantic Retrieval (Table 6.3)
# =========================================================================

def exp_text_retrieval():
    print("\n" + "=" * 60)
    print("实验 1: 文本语义检索 (表 6.3)")
    print("=" * 60)
    rows = []
    for query, lang, qtype in QUERIES_8:
        ids, scores = search_by_text(query, vector_index,
                                     top_k=100, top_p=TOP_P)
        top5 = ids[:5]
        rows.append({
            "query": query, "language": lang, "type": qtype,
            "after_filter": len(ids),
            "top5_ids": [int(x) for x in top5],
            "top5_scores": [float(x) for x in scores[:5]],
            "top5_meta": get_meta(top5),
        })
        print(f"  [{lang}/{qtype}] \"{query}\" → {len(ids)} results "
              f"Top-5: {[int(x) for x in top5]}")
    RESULTS["table_6_3"] = rows


# =========================================================================
#  Experiment 2: Tag Retrieval (Table 6.4)
# =========================================================================

def exp_tag_retrieval():
    print("\n" + "=" * 60)
    print("实验 2: 标签检索 (表 6.4)")
    print("=" * 60)
    rows = []
    for tags in TAG_COMBOS:
        exact = search_images_by_tags(tags, exact_match=True)
        fuzzy = search_images_by_tags(tags, exact_match=False)
        rows.append({"tags": tags,
                     "exact_count": len(exact), "fuzzy_count": len(fuzzy)})
        print(f"  {tags}: exact={len(exact)}  fuzzy={len(fuzzy)}")
    RESULTS["table_6_4"] = rows


# =========================================================================
#  Experiment 3: Retrieval Latency (Table 6.5)
# =========================================================================

def exp_latency():
    print("\n" + "=" * 60)
    print("实验 3: 检索延迟 (表 6.5)")
    print("=" * 60)

    text_queries = [q[0] for q in QUERIES_8]

    # -- 3a. Text encoding: CPU (the only mode supported by M-CLIP) --
    print("  [3a] M-CLIP 文本编码 (CPU)...")

    def text_enc_one(q):
        with torch.no_grad():
            res = text_model.forward(q, tokenizer)
        v = res.cpu().numpy()[0]
        faiss.normalize_L2(v.reshape(1, -1))

    t_enc = warmup_then_time(text_enc_one, ((q,) for q in text_queries))
    enc_ms, enc_std = mean_std(t_enc)
    print(f"       CPU: {enc_ms:.1f} ± {enc_std:.1f} ms")

    # GPU text encoding — manual tokenization + device placement
    # (M-CLIP.forward() doesn't move tokenizer outputs to GPU; we bypass it.)
    gpu_enc_ms, gpu_enc_std = 0.0, 0.0
    if torch.cuda.is_available():
        print("  [3b] M-CLIP 文本编码 (GPU)...")
        text_model.to("cuda")
        cuda_sync()

        def gpu_text_enc(q):
            cuda_sync()
            t0 = time.perf_counter()
            device = next(text_model.parameters()).device
            tokens = tokenizer(q, return_tensors="pt", padding=True)
            tokens = {k: v.to(device) for k, v in tokens.items()}
            with torch.no_grad():
                outs = text_model.transformer(**tokens)
                emb = text_model.LinearTransformation(outs.pooler_output)
            v = emb.cpu().detach().numpy()[0]
            faiss.normalize_L2(v.reshape(1, -1))
            cuda_sync()
            return (time.perf_counter() - t0) * 1000

        for _ in range(5):
            gpu_text_enc(text_queries[0])  # warmup
        gpu_times = [gpu_text_enc(q) for q in text_queries * 3]
        gpu_enc_ms = statistics.mean(gpu_times)
        gpu_enc_std = statistics.stdev(gpu_times) if len(gpu_times) > 1 else 0.0
        print(f"       GPU: {gpu_enc_ms:.1f} ± {gpu_enc_std:.1f} ms")
        text_model.to("cpu"); cuda_sync()
    else:
        gpu_enc_ms = None

    # -- 3c. FAISS search --
    print("  [3c] FAISS 搜索...")
    # Pre-compute a sample vector
    with torch.no_grad():
        res = text_model.forward(text_queries[0], tokenizer)
    sample_v = res.cpu().numpy()[0]
    faiss.normalize_L2(sample_v.reshape(1, -1))

    def search_one(v):
        vector_index.search(v.reshape(1, -1), TOP_K)

    t_srch = warmup_then_time(search_one, ((sample_v,),), warmup=10, trials=50)
    srch_ms, srch_std = mean_std(t_srch)
    print(f"       search: {srch_ms:.2f} ± {srch_std:.2f} ms")

    # -- 3d/e. Image encoding: CPU + GPU --
    print("  [3d/e] OpenCLIP 图像编码 (CPU/GPU)...")
    conn = mysql.connector.connect(**DB_CONFIG)
    cur = conn.cursor()
    cur.execute("SELECT filepath FROM image LIMIT 10")
    img_paths = [r[0] for r in cur.fetchall()]
    cur.close(); conn.close()

    # CPU
    image_model.to("cpu"); cuda_sync()

    def img_enc_one(fp):
        img = Image.open(fp).convert("RGB")
        inp = preprocess(img).unsqueeze(0)  # stays on CPU
        with torch.no_grad():
            feats = image_model.encode_image(inp)
        v = feats.cpu().numpy()[0]
        faiss.normalize_L2(v.reshape(1, -1))

    t_icpu = warmup_then_time(img_enc_one, ((p,) for p in img_paths))
    icpu_ms, icpu_std = mean_std(t_icpu)
    print(f"       CPU: {icpu_ms:.1f} ± {icpu_std:.1f} ms")

    # GPU
    igpu_ms, igpu_std = 0.0, 0.0
    if torch.cuda.is_available():
        image_model.to("cuda"); cuda_sync()

        def img_enc_gpu(fp):
            cuda_sync()
            t0 = time.perf_counter()
            img = Image.open(fp).convert("RGB")
            inp = preprocess(img).unsqueeze(0).to("cuda")
            with torch.no_grad():
                image_model.encode_image(inp)
            cuda_sync()
            return (time.perf_counter() - t0) * 1000

        for _ in range(3):
            img_enc_gpu(img_paths[0])  # warmup
        gpu_times = [img_enc_gpu(p) for p in img_paths * 3]
        igpu_ms = statistics.mean(gpu_times)
        igpu_std = statistics.stdev(gpu_times)
        print(f"       GPU: {igpu_ms:.1f} ± {igpu_std:.1f} ms")
        image_model.to("cpu"); cuda_sync()
    else:
        igpu_ms = None

    # -- 3f. MySQL tag search latency --
    print("  [3f] 标签检索 MySQL 延迟...")

    def tag_exact(c):
        search_images_by_tags(c, exact_match=True)

    def tag_fuzzy(c):
        search_images_by_tags(c, exact_match=False)

    t_ex = warmup_then_time(tag_exact, ((c,) for c in TAG_COMBOS), warmup=3, trials=12)
    t_fz = warmup_then_time(tag_fuzzy, ((c,) for c in TAG_COMBOS), warmup=3, trials=12)
    tex_ms, tex_std = mean_std(t_ex)
    tfz_ms, tfz_std = mean_std(t_fz)
    print(f"       exact: {tex_ms:.1f} ms   fuzzy: {tfz_ms:.1f} ms")

    # -- 3g. MySQL metadata lookup after semantic search --
    print("  [3g] 语义检索后元数据查询...")
    sample_ids = list(range(1, 21))

    def mysql_lkup(ids):
        c2 = mysql.connector.connect(**DB_CONFIG)
        cur2 = c2.cursor()
        ph = ", ".join(["%s"] * len(ids))
        cur2.execute(f"SELECT id,hash FROM image WHERE id IN ({ph})", ids)
        rows_ = cur2.fetchall()
        # Simulate what results page does: get tags for a few images
        for row_ in rows_[:5]:
            cur2.execute("""SELECT tag.name FROM tag
                JOIN image_tag ON tag.id=image_tag.tag_id
                JOIN image ON image_tag.image_id=image.id
                WHERE image.hash=%s""", (row_[1],))
            cur2.fetchall()
        cur2.close(); c2.close()

    t_mq = warmup_then_time(mysql_lkup, ((sample_ids,),), warmup=5, trials=20)
    mq_ms, mq_std = mean_std(t_mq)
    print(f"       metadata query: {mq_ms:.1f} ± {mq_std:.1f} ms")

    # Compose summary
    def r(v):
        return round(v, 1) if isinstance(v, (int, float)) else "-"

    use_enc = enc_ms
    if gpu_enc_ms is not None and not isinstance(gpu_enc_ms, type(None)):
        use_gpu = gpu_enc_ms
    else:
        use_gpu = None

    summary = [
        {"mode": "文本语义检索 (CPU)",  "编码耗时_ms": r(use_enc),
         "搜索耗时_ms": r(srch_ms),    "MySQL查询耗时_ms": r(mq_ms),
         "总延迟_ms": r(use_enc + srch_ms + mq_ms)},
        {"mode": "文本语义检索 (GPU)",  "编码耗时_ms": r(use_gpu) if use_gpu else "N/A",
         "搜索耗时_ms": r(srch_ms),    "MySQL查询耗时_ms": r(mq_ms),
         "总延迟_ms": r(use_gpu + srch_ms + mq_ms) if use_gpu else "N/A"},
        {"mode": "以图搜图 (CPU)",       "编码耗时_ms": r(icpu_ms),
         "搜索耗时_ms": r(srch_ms),    "MySQL查询耗时_ms": r(mq_ms),
         "总延迟_ms": r(icpu_ms + srch_ms + mq_ms)},
        {"mode": "以图搜图 (GPU)",       "编码耗时_ms": r(igpu_ms) if igpu_ms else "N/A",
         "搜索耗时_ms": r(srch_ms),    "MySQL查询耗时_ms": r(mq_ms),
         "总延迟_ms": r(igpu_ms + srch_ms + mq_ms) if igpu_ms else "N/A"},
        {"mode": "标签精确匹配",         "编码耗时_ms": "-",
         "搜索耗时_ms": "-",           "MySQL查询耗时_ms": r(tex_ms),
         "总延迟_ms": r(tex_ms)},
        {"mode": "标签模糊匹配",         "编码耗时_ms": "-",
         "搜索耗时_ms": "-",           "MySQL查询耗时_ms": r(tfz_ms),
         "总延迟_ms": r(tfz_ms)},
    ]
    for s in summary:
        print(f"  {s['mode']:20s}  enc={str(s['编码耗时_ms']):>6s}  "
              f"search={str(s['搜索耗时_ms']):>6s}  mysql={str(s['MySQL查询耗时_ms']):>6s}  "
              f"total={str(s['总延迟_ms']):>6s}")

    RESULTS["table_6_5"] = {
        "text_cpu_enc_ms": round(enc_ms, 1), "text_cpu_enc_std": round(enc_std, 1),
        "text_gpu_enc_ms": round(gpu_enc_ms, 1) if gpu_enc_ms and not isinstance(gpu_enc_ms, type(None)) else None,
        "img_cpu_enc_ms": round(icpu_ms, 1), "img_cpu_enc_std": round(icpu_std, 1),
        "img_gpu_enc_ms": round(igpu_ms, 1) if igpu_ms else None,
        "faiss_search_ms": round(srch_ms, 1), "faiss_search_std": round(srch_std, 1),
        "mysql_metadata_ms": round(mq_ms, 1), "mysql_metadata_std": round(mq_std, 1),
        "tag_exact_ms": round(tex_ms, 1), "tag_fuzzy_ms": round(tfz_ms, 1),
    }
    RESULTS["table_6_5_summary"] = summary


