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


# =========================================================================
#  Experiment 4: Index Building Performance (Table 6.6)
# =========================================================================

def exp_index_building():
    print("\n" + "=" * 60)
    print("实验 4: 索引构建性能 (表 6.6)")
    print("=" * 60)

    conn = mysql.connector.connect(**DB_CONFIG)
    cur = conn.cursor()
    cur.execute("SELECT filepath FROM image ORDER BY id")
    paths = [r[0] for r in cur.fetchall()]
    cur.close(); conn.close()
    total = len(paths)
    print(f"  {total} images in DB")

    device = "cuda" if torch.cuda.is_available() else "cpu"
    import open_clip
    tmp_model, _, tmp_preproc = open_clip.create_model_and_transforms(
        "ViT-B-16-plus-240", pretrained="laion400m_e32")
    tmp_model.to(device); tmp_model.eval()

    total_ms = 0.0; count = 0
    print(f"  Encoding on {device} ...")
    for i, fp in enumerate(paths):
        if not os.path.exists(fp):
            continue
        try:
            img = Image.open(fp).convert("RGB")
            inp = tmp_preproc(img).unsqueeze(0).to(device)
            cuda_sync()
            t0 = time.perf_counter()
            with torch.no_grad():
                tmp_model.encode_image(inp)
            cuda_sync()
            total_ms += (time.perf_counter() - t0) * 1000
            count += 1
        except Exception:
            pass
        if (i + 1) % 500 == 0:
            print(f"    {i+1}/{total} ({count} ok)")

    avg_ms = total_ms / count if count else 0
    print(f"  Done: {count} images in {total_ms/1000:.1f}s  "
          f"avg {avg_ms:.1f}ms/img")
    RESULTS["table_6_6"] = {
        "total_in_db": total, "encoded": count, "device": device,
        "total_time_sec": round(total_ms / 1000, 1),
        "avg_per_image_ms": round(avg_ms, 1),
    }


# =========================================================================
#  Experiment 5: Parameter Impact (Section 6.3.3)
# =========================================================================

def exp_parameter_impact():
    print("\n" + "=" * 60)
    print("实验 5: 参数影响分析 (6.3.3)")
    print("=" * 60)

    queries = [q[0] for q in QUERIES_8]
    # pre-encode all queries (CPU)
    vecs = []
    for q in queries:
        with torch.no_grad():
            res = text_model.forward(q, tokenizer)
        v = res.cpu().numpy()[0]
        faiss.normalize_L2(v.reshape(1, -1))
        vecs.append(v)

    # -- top_k sweep --
    print("  [5a] top_k sweep ...")
    k_vals = [10, 20, 50, 100, 200, 500]
    k_sweep = []
    for k in k_vals:
        times = []
        total_after = 0
        for v in vecs:
            t0 = time.perf_counter()
            D, I = vector_index.search(v.reshape(1, -1), k)
            times.append((time.perf_counter() - t0) * 1000)
            total_after += (D[0] >= 0.10).sum()
        k_sweep.append({"top_k": k,
                        "search_time_ms": round(statistics.mean(times), 2),
                        "avg_results_p10": round(total_after / len(vecs), 1)})
        print(f"    k={k:3d}  search={k_sweep[-1]['search_time_ms']:.2f}ms  "
              f"avg_results={k_sweep[-1]['avg_results_p10']:.0f}")
    RESULTS["fig_6_4_data"] = k_sweep

    # -- top_p sweep --
    print("  [5b] top_p sweep ...")
    p_vals = [0.05, 0.10, 0.15, 0.20, 0.30, 0.40]
    p_sweep = []
    for p in p_vals:
        counts = []
        for v in vecs:
            D, I = vector_index.search(v.reshape(1, -1), 100)
            counts.append((D[0] >= p).sum())
        p_sweep.append({"top_p": p,
                        "avg_result_count": round(statistics.mean(counts), 1)})
        print(f"    p={p:.2f}  avg_results={p_sweep[-1]['avg_result_count']:.0f}")
    RESULTS["fig_6_5_data"] = p_sweep


# =========================================================================
#  Experiment 6: Semantic vs Tag Retrieval (Table 6.7)
# =========================================================================

def exp_semantic_vs_tag():
    print("\n" + "=" * 60)
    print("实验 6: 语义检索 vs 标签检索 (表 6.7)")
    print("=" * 60)

    rows = []
    for qid, query, lang, qtype in QUERIES_20:
        # Semantic search
        ids, scores = search_by_text(query, vector_index,
                                     top_k=100, top_p=TOP_P)
        sem_top20 = ids[:20]
        sem_meta = get_meta(sem_top20)

        # Tag fuzzy search
        is_cn = any('一' <= c <= '鿿' for c in query)
        if is_cn:
            keywords = [query]
        else:
            stop = {'the', 'and', 'for', 'with', 'from', 'that', 'this', 'of', 'on', 'in', 'at'}
            keywords = [w.lower() for w in query.split()
                        if len(w) > 2 and w.lower() not in stop]
            if not keywords:
                keywords = [query]
        tag_hashes = search_images_by_tags(keywords, exact_match=False)[:20]
        tag_meta = []
        for h in tag_hashes:
            iid = get_image_id_by_hash(h)
            tag_meta.append({"id": iid, "hash": h,
                             "tags": get_image_tags(h),
                             "path": get_image_path_by_hash(h)})

        rows.append({
            "id": qid, "query": query, "language": lang, "type": qtype,
            "semantic_top20_ids": [int(x) for x in sem_top20],
            "semantic_top20_scores": [float(x) for x in scores[:20]],
            "semantic_top20_meta": sem_meta,
            "tag_top20_count": len(tag_hashes),
            "tag_top20_meta": tag_meta,
        })
        print(f"  #{qid:2d} [{lang}/{qtype}] \"{query}\"  "
              f"sem={len(sem_top20)}  tag={len(tag_hashes)}")
    RESULTS["table_6_7"] = rows


# =========================================================================
#  Plotting
# =========================================================================

def setup_matplotlib():
    import glob as _glob
    import matplotlib
    matplotlib.use("Agg")
    # Clear stale font cache
    for fc in _glob.glob(os.path.join(matplotlib.get_cachedir(), "fontlist*")):
        try:
            os.remove(fc)
        except Exception:
            pass
    import matplotlib.pyplot as plt
    import matplotlib.font_manager as fm

    # Register ALL system font files individually
    for base in ["/usr/share/fonts", os.path.expanduser("~/.local/share/fonts")]:
        if not os.path.exists(base):
            continue
        for ext in ["*.ttf", "*.otf", "*.ttc"]:
            for fp in _glob.glob(os.path.join(base, "**", ext), recursive=True):
                try:
                    fm.fontManager.addfont(fp)
                except Exception:
                    pass

    # font.sans-serif stack: Times New Roman for English,
    # WenQuanYi Zen Hei for Chinese (both verified to render correctly)
    plt.rcParams["font.family"] = "sans-serif"
    plt.rcParams["font.sans-serif"] = [
        "WenQuanYi Zen Hei",
        "Times New Roman",
        "DejaVu Sans",
    ]
    plt.rcParams["axes.unicode_minus"] = False
    print("  Matplotlib fonts: Times New Roman + WenQuanYi Zen Hei")
    return plt


def plot_fig_6_3(plt, results, out_dir):
    """Latency decomposition stacked bar chart."""
    data = results["table_6_5_summary"]
    labels = [d["mode"] for d in data]
    def v(d, k):
        x = d[k]; return x if isinstance(x, (int, float)) else 0

    encode = [v(d, "编码耗时_ms") for d in data]
    search = [v(d, "搜索耗时_ms") for d in data]
    mysql  = [v(d, "MySQL查询耗时_ms") for d in data]
    totals = [v(d, "总延迟_ms") for d in data]

    fig, ax = plt.subplots(figsize=(10, 5))
    x = range(len(labels))
    w = 0.55
    ax.bar(x, encode, w, label="编码耗时", color="#4A90D9")
    ax.bar(x, search, w, bottom=encode, label="FAISS搜索耗时", color="#F5A623")
    ax.bar(x, mysql, w, bottom=[e+s for e, s in zip(encode, search)],
           label="MySQL查询耗时", color="#7ED321")
    for i, t in enumerate(totals):
        if t > 0:
            ax.text(i, t + 2, f"{t:.0f}", ha="center", fontsize=8)
    ax.set_xticks(list(x))
    ax.set_xticklabels(labels, fontsize=8, rotation=15, ha="right")
    ax.set_ylabel("Delay (ms)", fontsize=10)
    ax.legend(fontsize=8, loc="upper right")
    ax.set_ylim(0, max(totals) * 1.2 + 5)
    fig.tight_layout()
    fig.savefig(os.path.join(out_dir, "fig_6-3_latency.png"), dpi=200)
    print("  Fig 6.3 saved")


def plot_fig_6_4(plt, results, out_dir):
    """top_k impact on search time."""
    data = results["fig_6_4_data"]
    k_vals = [d["top_k"] for d in data]
    times = [d["search_time_ms"] for d in data]

    fig, ax = plt.subplots(figsize=(7, 4))
    ax.plot(k_vals, times, "o-", color="#4A90D9", lw=1.8, markersize=6)
    ax.set_xscale("log")
    ax.set_xticks(k_vals)
    ax.set_xticklabels([str(k) for k in k_vals])
    ax.set_xlabel("top_k", fontsize=10)
    ax.set_ylabel("FAISS Search Time (ms)", fontsize=10)
    ax.grid(True, alpha=0.3)
    fig.tight_layout()
    fig.savefig(os.path.join(out_dir, "fig_6-4_topk.png"), dpi=200)
    print("  Fig 6.4 saved")


def plot_fig_6_5(plt, results, out_dir):
    """top_p impact on result count."""
    data = results["fig_6_5_data"]
    p_vals = [d["top_p"] for d in data]
    counts = [d["avg_result_count"] for d in data]

    fig, ax = plt.subplots(figsize=(7, 4))
    ax.plot(p_vals, counts, "s-", color="#F5A623", lw=1.8, markersize=6)
    ax.axvline(x=TOP_P, color="gray", ls="--", alpha=0.5)
    y_max = max(float(c) for c in counts)
    ax.annotate(f"top_p={TOP_P}", xy=(TOP_P, y_max * 0.92),
                fontsize=9, ha="center",
                bbox=dict(boxstyle="round,pad=0.3", fc="lightyellow", alpha=0.8))
    ax.set_xlabel("top_p", fontsize=10)
    ax.set_ylabel("Avg Result Count", fontsize=10)
    ax.grid(True, alpha=0.3)
    fig.tight_layout()
    fig.savefig(os.path.join(out_dir, "fig_6-5_topp.png"), dpi=200)
    print("  Fig 6.5 saved")


def plot_fig_6_6(plt, results, out_dir):
    """Semantic vs Tag comparison (grouped bar)."""
    data = results["table_6_7"]
    cats = {"中文具体": [], "英文具体": [], "中文抽象": [], "英文抽象": []}
    for row in data:
        key = f"{row['language']}{row['type']}"
        if key in cats:
            cats[key].append(row)
    cat_names = list(cats.keys())
    sem_avg = [statistics.mean([len(r["semantic_top20_ids"]) for r in cats[c]])
               if cats[c] else 0 for c in cat_names]
    tag_avg = [statistics.mean([r["tag_top20_count"] for r in cats[c]])
               if cats[c] else 0 for c in cat_names]

    fig, ax = plt.subplots(figsize=(7, 4.5))
    x = np.arange(len(cat_names))
    w = 0.32
    ax.bar(x - w/2, sem_avg, w, label="Semantic", color="#4A90D9")
    ax.bar(x + w/2, tag_avg, w, label="Tag (fuzzy)", color="#D0021B")
    ax.set_xticks(x)
    ax.set_xticklabels(cat_names, fontsize=9)
    ax.set_ylabel("Avg Top-20 Results", fontsize=10)
    ax.legend(fontsize=9)
    ax.grid(axis="y", alpha=0.3)
    fig.tight_layout()
    fig.savefig(os.path.join(out_dir, "fig_6-6_sem_vs_tag.png"), dpi=200)
    print("  Fig 6.6 saved")


# =========================================================================
#  Experiment 8: Single-tag "flower" count (Section 6.2.3)
# =========================================================================

def exp_single_tag_flower():
    print("\n" + "=" * 60)
    print("实验 8: 单标签 flower 检索 (6.2.3 节)")
    print("=" * 60)
    exact = search_images_by_tags(["flower"], exact_match=True)
    fuzzy = search_images_by_tags(["flower"], exact_match=False)
    print(f"  flower 精确匹配: {len(exact)}  模糊匹配: {len(fuzzy)}")
    RESULTS["single_tag_flower"] = {"exact_count": len(exact),
                                     "fuzzy_count": len(fuzzy)}


# =========================================================================
#  Experiment 4b: CPU Index Building (Table 6.6 CPU row)
# =========================================================================

def exp_index_building_cpu():
    print("\n" + "=" * 60)
    print("实验 4b: 索引构建性能 CPU (表 6.6)")
    print("=" * 60)
    conn = mysql.connector.connect(**DB_CONFIG)
    cur = conn.cursor()
    cur.execute("SELECT filepath FROM image ORDER BY id")
    paths = [r[0] for r in cur.fetchall()]
    cur.close(); conn.close()
    total = len(paths)
    print(f"  {total} images, encoding on CPU ...")
    import open_clip
    tmp_model, _, tmp_preproc = open_clip.create_model_and_transforms(
        "ViT-B-16-plus-240", pretrained="laion400m_e32")
    tmp_model.to("cpu"); tmp_model.eval()
    total_ms = 0.0; count = 0
    for i, fp in enumerate(paths):
        if not os.path.exists(fp):
            continue
        try:
            img = Image.open(fp).convert("RGB")
            inp = tmp_preproc(img).unsqueeze(0)
            t0 = time.perf_counter()
            with torch.no_grad():
                tmp_model.encode_image(inp)
            total_ms += (time.perf_counter() - t0) * 1000
            count += 1
        except Exception:
            pass
        if (i + 1) % 500 == 0:
            print(f"    {i+1}/{total} ({count} ok)")
    avg_ms = total_ms / count if count else 0
    print(f"  Done: {count} images in {total_ms/1000:.1f}s  avg {avg_ms:.1f}ms/img")
    RESULTS["table_6_6_cpu"] = {"total_in_db": total, "encoded": count,
                                 "device": "cpu",
                                 "total_time_sec": round(total_ms/1000, 1),
                                 "avg_per_image_ms": round(avg_ms, 1)}


# =========================================================================
#  Experiment 7: Image Search Qualitative (Section 6.2.2)
# =========================================================================

def exp_image_search():
    print("\n" + "=" * 60)
    print("实验 7: 以图搜图定性测试 (6.2.2 节)")
    print("=" * 60)

    conn = mysql.connector.connect(**DB_CONFIG)
    cur = conn.cursor()
    cur.execute("SELECT id, filepath FROM image ORDER BY RAND() LIMIT 5")
    samples = cur.fetchall()
    cur.close(); conn.close()

    device = "cuda" if torch.cuda.is_available() else "cpu"
    image_model.to(device)
    image_model.eval()

    rows = []
    for query_id, fp in samples:
        if not os.path.exists(fp):
            continue
        img = Image.open(fp).convert("RGB")
        inp = preprocess(img).unsqueeze(0).to(device)
        with torch.no_grad():
            feats = image_model.encode_image(inp)
        vec = feats.cpu().detach().numpy()[0]
        faiss.normalize_L2(vec.reshape(1, -1))

        # Search top-21 (index 0 is often self if in DB)
        D, I = vector_index.search(vec.reshape(1, -1), 21)
        # Exclude the query image itself
        mask = I[0] != query_id
        top_ids = I[0][mask][:5]
        top_scores = D[0][mask][:5]
        top_meta = get_meta([int(x) for x in top_ids])

        rows.append({
            "query_id": int(query_id),
            "query_path": fp,
            "query_fname": os.path.basename(fp),
            "top5_ids": [int(x) for x in top_ids],
            "top5_scores": [float(x) for x in top_scores],
            "top5_meta": top_meta,
        })

        fname = os.path.basename(fp)
        print(f"\n  Query: ID={query_id} [{fname}]")
        for j, (iid, score, m) in enumerate(zip(top_ids, top_scores, top_meta)):
            tags_str = ", ".join(m["tags"][:5])
            rfname = os.path.basename(m["path"])
            print(f"    Top-{j+1}: ID={int(iid)} score={score:.4f} "
                  f"[{rfname}] tags={tags_str}")

    image_model.to("cpu")
    RESULTS["image_search"] = rows


# =========================================================================
#  Main
# =========================================================================

if __name__ == "__main__":
    # Load existing results (if any) to avoid overwriting
    json_path = os.path.join(SCRIPT_DIR, "benchmark_results.json")
    if os.path.exists(json_path):
        with open(json_path, "r", encoding="utf-8") as f:
            RESULTS.update(json.load(f))
        print(f"Loaded existing results ({len(RESULTS)} keys)")

    RESULTS["meta"] = {
        "n_vectors": vector_index.ntotal,
        "top_k": TOP_K, "top_p": TOP_P,
        "cuda": torch.cuda.is_available(),
    }

    # --- Already run (stable results) — skip to save time ---
    # exp_text_retrieval()
    # exp_tag_retrieval()
    # exp_latency()
    # exp_parameter_impact()
    # exp_semantic_vs_tag()
    # exp_image_search()
    # exp_index_building()   # GPU — already measured

    # --- New experiments ---
    exp_single_tag_flower()           # Table 6.4 supplement: "flower" exact+fuzzy
    exp_index_building_cpu()          # Table 6.6 CPU row

    # Save JSON (merge new into existing)
    os.makedirs(os.path.dirname(json_path), exist_ok=True)
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(RESULTS, f, indent=2, ensure_ascii=False, default=str)
    print(f"\nResults → {json_path}")

    # Generate plots (uses merged data)
    print("\nGenerating figures ...")
    out_dir = os.path.join(SCRIPT_DIR, "figures")
    os.makedirs(out_dir, exist_ok=True)
    mpl = setup_matplotlib()
    plot_fig_6_3(mpl, RESULTS, out_dir)
    plot_fig_6_4(mpl, RESULTS, out_dir)
    plot_fig_6_5(mpl, RESULTS, out_dir)
    plot_fig_6_6(mpl, RESULTS, out_dir)
    print(f"Figures → {out_dir}")
    print("\nDone.")
