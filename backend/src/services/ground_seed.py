"""Idempotent seeding of the verified pilot ground registry into DynamoDB.

Deployment procedure
--------------------
1. Deploy the SAM stack (creates GroundsTable and supporting resources):
       sam build && sam deploy --guided
2. Seed the verified grounds (safe to re-run — existing records are never
   overwritten):
       GROUNDS_TABLE=<stack>-grounds python -m src.services.ground_seed
   or from the repo root:
       python backend/src/services/ground_seed.py
   The table name defaults to the GROUNDS_TABLE env var; AWS credentials
   must already be configured (aws configure / SSO).
3. Verify: scan the table or call the API once the scheduled ingest has run.

Only PILOT_GROUNDS entries with verified coordinates and a
verification_source are seeded. Inactive or unverified records are never
written by this script.
"""

import os
import sys
from typing import Any, Optional, Sequence

from src.models.scoring import Ground
from src.services.dynamodb_repository import to_dynamodb_value
from src.services.registry import PILOT_GROUNDS


def ground_item(ground: Ground) -> dict[str, Any]:
    """Serialize a Ground registry entry for DynamoDB storage."""
    return to_dynamodb_value(
        {
            "ground_id": ground.ground_id,
            "name": ground.name,
            "city": ground.city,
            "latitude": ground.latitude,
            "longitude": ground.longitude,
            "timezone": ground.timezone,
            "ground_type": ground.ground_type,
            "verification_source": ground.verification_source,
            "is_active": ground.is_active,
        }
    )


def seed_pilot_grounds(
    grounds_table: Any,
    grounds: Sequence[Ground] = PILOT_GROUNDS,
) -> dict[str, int]:
    """Insert missing pilot grounds; skip records that already exist.

    Existing items are left untouched so operator edits (e.g. corrected
    coordinates or deactivation) are never clobbered by re-seeding.
    """
    inserted = 0
    skipped = 0
    for ground in grounds:
        if not ground.is_active or not ground.verification_source:
            skipped += 1
            continue
        existing = grounds_table.get_item(Key={"ground_id": ground.ground_id})
        if existing.get("Item"):
            skipped += 1
            continue
        grounds_table.put_item(Item=ground_item(ground))
        inserted += 1
    return {"inserted": inserted, "skipped": skipped}


def main() -> int:
    table_name = os.environ.get("GROUNDS_TABLE", "").strip()
    if not table_name:
        print("GROUNDS_TABLE env var is required.", file=sys.stderr)
        return 2
    import boto3

    dynamodb = boto3.resource("dynamodb")
    table = dynamodb.Table(table_name)
    result = seed_pilot_grounds(table)
    print(
        f"Seeded {result['inserted']} ground(s); "
        f"skipped {result['skipped']} existing/ineligible record(s)."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
