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
    for path in paths:
        for root, _, files in os.walk(path):
            for filename in files:
                if os.path.splitext(filename)[1].lower() not in IMAGE_EXTENSIONS:
                    continue
                image_path = os.path.abspath(os.path.join(root, filename))
                tag_file = find_tag_file(image_path)
                if not os.path.exists(tag_file):
                    continue
                records.append(
                    {
                        "path": image_path,
                        "gallery": os.path.basename(root),
                        "tags": read_tags(tag_file),
                    }
                )
    records.sort(key=lambda record: record["path"])
    return records


