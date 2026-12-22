"""Whether the AWS login still works, for failover (ADR 0023).

When Bedrock refuses a call for an access reason (expired credentials, access denied), retrying
cannot help if the login itself is broken. login_works asks AWS "who am I" (STS
GetCallerIdentity): it is free, needs no permissions, and fails only when the credentials are
missing, expired or invalid, or AWS cannot be reached.
"""

import os


def login_works() -> bool:
    import boto3
    from botocore.config import Config
    try:
        sts = boto3.client("sts", region_name=os.environ.get("AWS_REGION", "us-east-1"),
                           config=Config(connect_timeout=5, read_timeout=5, retries={"max_attempts": 1}))
        sts.get_caller_identity()
        return True
    except Exception:  # noqa: BLE001 (any failure means the login cannot be used now)
        return False
