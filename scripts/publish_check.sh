#!/usr/bin/env bash
# 发布前敏感项自检（主实现见同目录 publish_check.py）
exec python3 "$(dirname "$0")/publish_check.py" "$@"
