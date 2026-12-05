import argparse
import configparser
import getpass
import os
import sys

import psycopg
from flask_bcrypt import generate_password_hash

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def load_db_config(config_path):
    config = configparser.ConfigParser()
    config.read(config_path)
    return dict(config["DB_CONFIG"])


def parse_args():
    parser = argparse.ArgumentParser(description="创建 PicSearcher 登录用户")
    parser.add_argument("--username", required=True)
    parser.add_argument("--config", default=os.path.join(PROJECT_ROOT, "config.ini"))
    return parser.parse_args()


if __name__ == "__main__":
    args = parse_args()
    password = getpass.getpass("密码: ")
    if password != getpass.getpass("再次输入密码: "):
        print("两次输入的密码不一致")
        sys.exit(1)
    if not password:
        print("密码不能为空")
        sys.exit(1)
    db_config = load_db_config(args.config)
    with psycopg.connect(**db_config) as conn:
        row = conn.execute(
            "INSERT INTO users (username, password_hash) VALUES (%s, %s) "
            "ON CONFLICT (username) DO NOTHING RETURNING uid",
            (args.username, generate_password_hash(password).decode("utf-8")),
        ).fetchone()
    if row is None:
        print(f"用户 {args.username} 已存在")
        sys.exit(1)
    print(f"用户 {args.username} 创建成功，uid={row[0]}")
