import argparse
import os
import sys

import open_clip
import torch
import transformers
from multilingual_clip import pt_multilingual_clip
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from modules import OPENCLIP_WEIGHTS, get_image_path_by_id, search_similar_images

os.environ["HF_ENDPOINT"] = "https://hf-mirror.com"
TEXT_MODEL_NAME = "M-CLIP/XLM-Roberta-Large-Vit-B-16Plus"


def get_device():
    return "cuda" if torch.cuda.is_available() else "cpu"


def load_text_model():
    model = pt_multilingual_clip.MultilingualCLIP.from_pretrained(
        TEXT_MODEL_NAME, local_files_only=True
    )
    tokenizer = transformers.AutoTokenizer.from_pretrained(
        TEXT_MODEL_NAME, local_files_only=True
    )
    return model, tokenizer


def load_image_model(device):
    if not os.path.exists(OPENCLIP_WEIGHTS):
        raise FileNotFoundError(f"缺少 OpenCLIP 权重文件: {OPENCLIP_WEIGHTS}")
    model, _, preprocess = open_clip.create_model_and_transforms(
        "ViT-B-16-plus-240", pretrained=OPENCLIP_WEIGHTS
    )
    model.to(device)
    model.eval()
    return model, preprocess


def search_by_text(text, top_k=20, top_p=0.0):
    model, tokenizer = load_text_model()
    with torch.no_grad():
        result = model.forward(text, tokenizer)
    vector = result.cpu().numpy()[0]
    ids, scores = search_similar_images(vector, top_k)
    return [
        (image_id, score)
        for image_id, score in zip(ids, scores)
        if score >= top_p
    ]


def search_by_image(image_path, top_k=20, top_p=0.0):
    device = get_device()
    model, preprocess = load_image_model(device)
    with Image.open(image_path) as image:
        if image.mode == "P" and "transparency" in image.info:
            image = image.convert("RGBA")
            background = Image.new("RGBA", image.size, (255, 255, 255))
            image = Image.alpha_composite(background, image).convert("RGB")
        else:
            image = image.convert("RGB")
        inputs = preprocess(image).unsqueeze(0).to(device)
    with torch.inference_mode():
        features = model.encode_image(inputs)
    vector = features.cpu().numpy()[0]
    ids, scores = search_similar_images(vector, top_k)
    return [
        (image_id, score)
        for image_id, score in zip(ids, scores)
        if score >= top_p
    ]


def print_results(results):
    for image_id, score in results:
        print(f"{image_id}\t{score:.6f}\t{get_image_path_by_id(image_id)}")


def parse_args():
    parser = argparse.ArgumentParser(description="使用 pgvector 做文本或图片检索")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--text", help="自然语言查询")
    group.add_argument("--image", help="用于相似图片检索的图片路径")
    parser.add_argument("--top-k", type=int, default=20)
    parser.add_argument("--top-p", type=float, default=0.0)
    return parser.parse_args()


if __name__ == "__main__":
    args = parse_args()
    if args.text:
        results = search_by_text(args.text, args.top_k, args.top_p)
    else:
        results = search_by_image(args.image, args.top_k, args.top_p)
    print_results(results)
