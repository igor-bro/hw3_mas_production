"""CLI онбордингу tenant: validate, list, show.

    python onboard_tenant.py list
    python onboard_tenant.py show demo_home
    python onboard_tenant.py validate renter_limited
"""
from __future__ import annotations

import argparse
import sys

from tenant_onboarding import (
    list_tenants,
    load_tenant,
    onboarding_summary,
    tenant_config_path,
)


def main() -> None:
    p = argparse.ArgumentParser(description="Smart Home OS tenant onboarding")
    p.add_argument("cmd", choices=["list", "show", "validate"])
    p.add_argument("tenant_id", nargs="?", default="demo_home")
    args = p.parse_args()

    if args.cmd == "list":
        ids = list_tenants()
        print("Tenants:", ", ".join(ids) if ids else "(none)")
        return

    try:
        profile = load_tenant(args.tenant_id)
    except FileNotFoundError as exc:
        print("ERROR:", exc)
        raise SystemExit(1) from exc
    except Exception as exc:  # noqa: BLE001
        print(f"INVALID {args.tenant_id}: {exc}")
        raise SystemExit(1) from exc

    if args.cmd == "validate":
        print(f"OK {tenant_config_path(args.tenant_id)}")
        print(onboarding_summary(profile))
        return

    print(onboarding_summary(profile))


if __name__ == "__main__":
    main()
