#!/usr/bin/env python3
"""Create the default administrator user.

Docker usage:
    docker compose exec backend python scripts/create_default_admin.py

The script intentionally reads MongoDB connection settings from environment
variables first, because Docker Compose injects the correct service names at
runtime.
"""

from __future__ import annotations

import argparse
import os
import sys
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.parse import quote_plus, urlparse

from pymongo import MongoClient


project_root = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(project_root))

from app.core.config import settings  # noqa: E402
from app.services.user_service import UserService  # noqa: E402


DEFAULT_USERNAME = "admin"
DEFAULT_PASSWORD = "admin123"
DEFAULT_EMAIL = "admin@tradingagents.cn"
DEFAULT_DB_NAME = "tradingagentscn"
DOCKER_MONGO_URI = (
    "mongodb://admin:tradingagents123@mongodb:27017/"
    "tradingagentscn?authSource=admin"
)


def env(name: str, default: str = "") -> str:
    return os.getenv(name, default).strip()


def setting(name: str, default: str = "") -> str:
    value = getattr(settings, name, default)
    return str(value).strip() if value is not None else default


def env_is_true(name: str) -> bool:
    return env(name).lower() in {"1", "true", "yes", "on"}


def is_docker() -> bool:
    return env_is_true("DOCKER_CONTAINER") or Path("/.dockerenv").exists()


def database_from_uri(uri: str) -> str:
    try:
        parsed = urlparse(uri)
    except ValueError:
        return ""

    path = parsed.path.lstrip("/")
    if not path:
        return ""
    return path.split("/", 1)[0]


def get_database_name(uri: str = "") -> str:
    return (
        env("MONGODB_DATABASE")
        or env("MONGODB_DATABASE_NAME")
        or env("MONGO_DB")
        or database_from_uri(uri)
        or setting("MONGODB_DATABASE")
        or setting("MONGODB_DATABASE_NAME")
        or setting("MONGO_DB")
        or DEFAULT_DB_NAME
    )


def build_mongo_uri() -> str:
    explicit_uri = (
        env("MONGODB_CONNECTION_STRING")
        or env("MONGODB_URL")
        or env("MONGO_URI")
        or setting("MONGODB_CONNECTION_STRING")
        or setting("MONGODB_URL")
    )
    if explicit_uri:
        return explicit_uri

    if is_docker():
        return DOCKER_MONGO_URI

    host = env("MONGODB_HOST") or setting("MONGODB_HOST", "localhost")
    port = env("MONGODB_PORT") or setting("MONGODB_PORT", "27017")
    username = env("MONGODB_USERNAME") or setting("MONGODB_USERNAME")
    password = env("MONGODB_PASSWORD") or setting("MONGODB_PASSWORD")
    database = get_database_name()
    auth_source = env("MONGODB_AUTH_SOURCE") or setting("MONGODB_AUTH_SOURCE", "admin")

    if username and password:
        user = quote_plus(username)
        pwd = quote_plus(password)
        return f"mongodb://{user}:{pwd}@{host}:{port}/{database}?authSource={auth_source}"

    return f"mongodb://{host}:{port}/{database}"


def mask_uri(uri: str) -> str:
    try:
        parsed = urlparse(uri)
    except ValueError:
        return uri

    if "@" not in parsed.netloc:
        return uri

    credentials, host = parsed.netloc.rsplit("@", 1)
    username = credentials.split(":", 1)[0]
    return uri.replace(f"{credentials}@{host}", f"{username}:***@{host}", 1)


def connect_mongodb() -> tuple[MongoClient, Any, str, str]:
    mongo_uri = build_mongo_uri()
    db_name = get_database_name(mongo_uri)

    print(f"Connecting to MongoDB: {mask_uri(mongo_uri)}")
    print(f"Using database: {db_name}")

    try:
        client = MongoClient(mongo_uri, serverSelectionTimeoutMS=5000)
        client.admin.command("ping")
        print("MongoDB connection successful")
        return client, client[db_name], mongo_uri, db_name
    except Exception as exc:
        print(f"ERROR: MongoDB connection failed: {exc}")
        print("Check the Docker backend environment variables and MongoDB service health.")
        sys.exit(1)


def admin_document(username: str, password: str, email: str) -> dict[str, Any]:
    now = datetime.utcnow()
    return {
        "username": username,
        "email": email,
        "hashed_password": UserService.hash_password(password),
        "is_active": True,
        "is_verified": True,
        "is_admin": True,
        "created_at": now,
        "updated_at": now,
        "last_login": None,
        "preferences": {
            "default_market": "A-share",
            "default_depth": "3",
            "default_analysts": ["market", "fundamentals"],
            "auto_refresh": True,
            "refresh_interval": 30,
            "ui_theme": "light",
            "sidebar_width": 240,
            "language": "zh-CN",
            "notifications_enabled": True,
            "email_notifications": False,
            "desktop_notifications": True,
            "analysis_complete_notification": True,
            "system_maintenance_notification": True,
        },
        "daily_quota": 10000,
        "concurrent_limit": 10,
        "total_analyses": 0,
        "successful_analyses": 0,
        "failed_analyses": 0,
        "favorite_stocks": [],
    }


def create_or_report_admin(db: Any, username: str, password: str, email: str) -> bool:
    users = db.users
    existing_user = users.find_one({"username": username})
    expected_hash = UserService.hash_password(password)

    if not existing_user:
        users.insert_one(admin_document(username, password, email))
        print(f"Created admin user: {username}")
        print(f"Email: {email}")
        print(f"Password: {password}")
        return True

    print(f"Admin user already exists: {username}")

    stored_hash = existing_user.get("hashed_password", "")
    if stored_hash == expected_hash:
        users.update_one(
            {"_id": existing_user["_id"]},
            {
                "$set": {
                    "email": existing_user.get("email") or email,
                    "is_active": True,
                    "is_verified": True,
                    "is_admin": True,
                    "updated_at": datetime.utcnow(),
                }
            },
        )
        print("Existing admin password already matches the requested password.")
        return True

    if env_is_true("RESET_ADMIN_PASSWORD"):
        users.update_one(
            {"_id": existing_user["_id"]},
            {
                "$set": {
                    "hashed_password": expected_hash,
                    "email": existing_user.get("email") or email,
                    "is_active": True,
                    "is_verified": True,
                    "is_admin": True,
                    "updated_at": datetime.utcnow(),
                }
            },
        )
        print("RESET_ADMIN_PASSWORD=true; admin password has been reset.")
        print(f"Password: {password}")
        return True

    print(
        "Existing admin password does not match admin123. "
        "Not resetting it automatically."
    )
    print(
        "Run with RESET_ADMIN_PASSWORD=true if you explicitly want to reset "
        "the admin password."
    )
    return False


def list_users(db: Any) -> None:
    users = list(
        db.users.find(
            {},
            {
                "username": 1,
                "email": 1,
                "is_admin": 1,
                "is_active": 1,
                "created_at": 1,
            },
        ).sort("username", 1)
    )

    if not users:
        print("No users found.")
        return

    print(f"Users ({len(users)}):")
    for user in users:
        role = "admin" if user.get("is_admin") else "user"
        status = "active" if user.get("is_active", True) else "inactive"
        print(f"- {user.get('username')} <{user.get('email')}> {role} {status}")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Create the default admin user.")
    parser.add_argument("--username", default=DEFAULT_USERNAME)
    parser.add_argument("--password", default=DEFAULT_PASSWORD)
    parser.add_argument("--email", default=DEFAULT_EMAIL)
    parser.add_argument("--list", action="store_true", help="List users and exit")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    client, db, _, _ = connect_mongodb()

    try:
        if args.list:
            list_users(db)
            return 0

        success = create_or_report_admin(db, args.username, args.password, args.email)
        print()
        list_users(db)
        return 0 if success else 2
    finally:
        client.close()


if __name__ == "__main__":
    raise SystemExit(main())
