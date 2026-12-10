from __future__ import annotations

import argparse
from pathlib import Path


def update_env(path: Path, updates: dict[str, str]) -> None:
    lines = path.read_text(encoding="utf-8").splitlines()
    seen: set[str] = set()
    output: list[str] = []
    for line in lines:
        key = (
            line.split("=", 1)[0]
            if "=" in line and not line.lstrip().startswith("#")
            else ""
        )
        if key in updates:
            output.append(f"{key}={updates[key]}")
            seen.add(key)
        else:
            output.append(line)
    for key, value in updates.items():
        if key not in seen:
            output.append(f"{key}={value}")
    path.write_text("\n".join(output).rstrip() + "\n", encoding="utf-8")
    path.chmod(0o600)


def main() -> int:
    parser = argparse.ArgumentParser(description="配置 ReproDuty 飞书验收文档归档")
    parser.add_argument("--env-file", default="/opt/reproduty/.env.production")
    parser.add_argument("--folder-token", required=True)
    parser.add_argument("--folder-url", required=True)
    parser.add_argument("--timeout-seconds", type=int, default=120)
    parser.add_argument("--disable", action="store_true")
    args = parser.parse_args()
    path = Path(args.env_file)
    update_env(
        path,
        {
            "REPRODUTY_ACCEPTANCE_DOC_ENABLED": "false" if args.disable else "true",
            "REPRODUTY_ACCEPTANCE_DOC_FOLDER_TOKEN": args.folder_token,
            "REPRODUTY_ACCEPTANCE_DOC_FOLDER_URL": args.folder_url,
            "REPRODUTY_ACCEPTANCE_DOC_TIMEOUT_SECONDS": str(args.timeout_seconds),
        },
    )
    print(f"updated {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
