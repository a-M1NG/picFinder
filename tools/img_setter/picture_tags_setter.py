import argparse
import configparser
import hashlib
import os
import sys

import numpy as np
import open_clip
import psycopg
import torch
from pgvector.psycopg import register_vector
from PIL import Image
from tqdm import tqdm

PROJECT_ROOT = os.path.dirname(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
)
IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}
DEFAULT_PATHS = os.environ.get(
    "DB_IMPORT_PATHS", os.path.join(PROJECT_ROOT, "datas", "pixabay_images")
).split(":")
OPENCLIP_WEIGHTS = os.path.join(
    os.path.expanduser("~/.cache/huggingface/hub"),
    "vit_b_16_plus_240-laion400m_e32-699c4b84.pt",
)


def load_db_config(config_path):
    config = configparser.ConfigParser()
    config.read(config_path)
    return dict(config["DB_CONFIG"])


def calculate_image_hash(image_path):
    return hashlib.md5(str(image_path).encode()).hexdigest()


def find_tag_file(image_path):
    tag_name = f"{os.path.splitext(os.path.basename(image_path))[0]}.txt"
    return os.path.join(os.path.dirname(image_path), "tags", tag_name)


def read_tags(tag_file):
    with open(tag_file, "r") as handle:
        return [tag.strip() for tag in handle.read().strip().split(", ") if tag.strip()]


def collect_records(paths):
    records = []
    seen_paths = set()
    for path in paths:
        for root, _, files in os.walk(path):
            for filename in files:
                if os.path.splitext(filename)[1].lower() not in IMAGE_EXTENSIONS:
                    continue
                image_path = os.path.abspath(os.path.join(root, filename))
                if image_path in seen_paths:
                    continue
                tag_file = find_tag_file(image_path)
                if not os.path.exists(tag_file):
                    continue
                seen_paths.add(image_path)
                records.append(
                    {
                        "path": image_path,
                        "gallery": os.path.basename(root),
                        "tags": read_tags(tag_file),
                    }
                )
    records.sort(key=lambda record: record["path"])
    return records


def ensure_tags(conn, records):
    tag_names = sorted({tag for record in records for tag in record["tags"]})
    try:
        for tag in tag_names:
            conn.execute(
                "INSERT INTO tag (name) VALUES (%s) ON CONFLICT (name) DO NOTHING",
                (tag,),
            )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    rows = conn.execute("SELECT id, name FROM tag").fetchall()
    conn.commit()
    return {name: tag_id for tag_id, name in rows}


def ensure_galleries(conn, records):
    gallery_names = sorted({record["gallery"] for record in records})
    try:
        for name in gallery_names:
            conn.execute(
                "INSERT INTO gallery (name) VALUES (%s) ON CONFLICT (name) DO NOTHING",
                (name,),
            )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    rows = conn.execute("SELECT id, name FROM gallery").fetchall()
    conn.commit()
    return {name: gallery_id for gallery_id, name in rows}


def get_existing_images(conn):
    rows = conn.execute(
        "SELECT id, filepath, embedding IS NOT NULL FROM image"
    ).fetchall()
    conn.commit()
    return {
        filepath: (image_id, has_embedding)
        for image_id, filepath, has_embedding in rows
    }


def save_metadata(conn, records, tag_map, gallery_map, existing, batch_size=500):
    inserted = 0
    try:
        for start in range(0, len(records), batch_size):
            for record in records[start : start + batch_size]:
                filepath = record["path"]
                if filepath in existing:
                    image_id = existing[filepath][0]
                else:
                    row = conn.execute(
                        "INSERT INTO image (filepath, hash) VALUES (%s, %s) "
                        "RETURNING id",
                        (filepath, calculate_image_hash(filepath)),
                    ).fetchone()
                    image_id = row[0]
                    existing[filepath] = (image_id, False)
                    inserted += 1
                conn.execute(
                    "INSERT INTO gallery_image (image_id, gallery_id) VALUES (%s, %s) "
                    "ON CONFLICT DO NOTHING",
                    (image_id, gallery_map[record["gallery"]]),
                )
                for tag in record["tags"]:
                    conn.execute(
                        "INSERT INTO image_tag (tag_id, image_id) VALUES (%s, %s) "
                        "ON CONFLICT DO NOTHING",
                        (tag_map[tag], image_id),
                    )
            conn.commit()
    except Exception:
        conn.rollback()
        raise
    return inserted


def deal_transparent(image):
    if image.mode == "P" and "transparency" in image.info:
        image = image.convert("RGBA")
        background = Image.new("RGBA", image.size, (255, 255, 255))
        image = Image.alpha_composite(background, image).convert("RGB")
    else:
        image = image.convert("RGB")
    return image


def load_image_model(device):
    if not os.path.exists(OPENCLIP_WEIGHTS):
        raise FileNotFoundError(f"缺少 OpenCLIP 权重文件: {OPENCLIP_WEIGHTS}")
    model, _, preprocess = open_clip.create_model_and_transforms(
        "ViT-B-16-plus-240", pretrained=OPENCLIP_WEIGHTS
    )
    model.to(device)
    model.eval()
    return model, preprocess


def encode_batch(paths, model, preprocess, device, batch_size):
    for start in range(0, len(paths), batch_size):
        batch_paths = paths[start : start + batch_size]
        tensors = []
        for image_path in batch_paths:
            with Image.open(image_path) as image:
                tensors.append(preprocess(deal_transparent(image)))
        inputs = torch.stack(tensors).to(device)
        with torch.inference_mode():
            features = model.encode_image(inputs)
        embeddings = features.cpu().numpy().astype(np.float32)
        norms = np.linalg.norm(embeddings, axis=1, keepdims=True)
        if np.any(norms == 0):
            raise ValueError("嵌入向量不能为零向量")
        yield batch_paths, embeddings / norms


def save_embedding_batch(conn, batch_records, embeddings, existing):
    try:
        for record, embedding in zip(batch_records, embeddings):
            image_id = existing[record["path"]][0]
            conn.execute(
                "UPDATE image SET embedding = %s WHERE id = %s",
                (embedding, image_id),
            )
            existing[record["path"]] = (image_id, True)
        conn.commit()
    except Exception:
        conn.rollback()
        raise


def generate_embeddings(conn, records, existing, device, batch_size):
    pending = [
        record
        for record in records
        if not existing.get(record["path"], (None, False))[1]
    ]
    print(f"待生成向量 {len(pending)} 张")
    if not pending:
        return
    model, preprocess = load_image_model(device)
    pending_by_path = {record["path"]: record for record in pending}
    progress = tqdm(total=len(pending), desc="生成并写入向量", unit="张")
    for batch_paths, embeddings in encode_batch(
        [record["path"] for record in pending],
        model,
        preprocess,
        device,
        batch_size,
    ):
        save_embedding_batch(
            conn,
            [pending_by_path[path] for path in batch_paths],
            embeddings,
            existing,
        )
        progress.update(len(batch_paths))
    progress.close()


def import_images_with_tags(
    records, db_config, with_embeddings=False, device="cpu", batch_size=32
):
    conn = psycopg.connect(**db_config)
    register_vector(conn)
    try:
        tag_map = ensure_tags(conn, records)
        gallery_map = ensure_galleries(conn, records)
        existing = get_existing_images(conn)
        inserted = save_metadata(conn, records, tag_map, gallery_map, existing)
        print(
            f"图片总数 {len(records)}，新增 {inserted}，已存在 {len(records) - inserted}"
        )
        if with_embeddings:
            existing = get_existing_images(conn)
            generate_embeddings(conn, records, existing, device, batch_size)
    finally:
        conn.close()


def parse_args():
    parser = argparse.ArgumentParser(description="导入图片、标签与相册元数据")
    parser.add_argument(
        "paths",
        nargs="*",
        default=DEFAULT_PATHS,
        help="图片根目录，可传多个；默认读取 DB_IMPORT_PATHS",
    )
    parser.add_argument(
        "--config",
        default=os.path.join(PROJECT_ROOT, "config.ini"),
        help="config.ini 路径",
    )
    parser.add_argument(
        "--with-embeddings",
        action="store_true",
        help="同时生成 CLIP 向量并写入 image.embedding",
    )
    parser.add_argument("--batch-size", type=int, default=32)
    parser.add_argument(
        "--device",
        default="cuda" if torch.cuda.is_available() else "cpu",
    )
    return parser.parse_args()


if __name__ == "__main__":
    args = parse_args()
    records = collect_records(args.paths)
    if not records:
        print("没有找到带标签文件的图片")
        sys.exit(1)
    import_images_with_tags(
        records,
        load_db_config(args.config),
        with_embeddings=args.with_embeddings,
        device=args.device,
        batch_size=args.batch_size,
    )
