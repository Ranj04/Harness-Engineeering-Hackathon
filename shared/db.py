"""ClickHouse client factory — the one connection pattern, used everywhere."""

import os

import clickhouse_connect
from dotenv import load_dotenv

load_dotenv()

DB = os.getenv("CH_DATABASE", "parts_oracle")


def get_client():
    return clickhouse_connect.get_client(
        host=os.getenv("CH_HOST"),
        port=int(os.getenv("CH_PORT", "8443")),
        username=os.getenv("CH_USER", "default"),
        password=os.getenv("CH_PASSWORD", ""),
        secure=True,
    )
