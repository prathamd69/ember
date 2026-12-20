"""Run the real API on an in-memory fake DynamoDB (moto) for Swagger testing.

From backend/:   ..\\.venv\\Scripts\\python.exe -m devtools.local_demo

- Never touches AWS: fake credentials are forced and moto intercepts every call.
- Data lives in memory and resets every time you restart.
"""

import os

FAKE_ENV = {
    "AWS_ACCESS_KEY_ID": "local",
    "AWS_SECRET_ACCESS_KEY": "local",
    "AWS_SESSION_TOKEN": "local",
    "AWS_REGION": "ap-south-1",
    "AWS_DEFAULT_REGION": "ap-south-1",
    "EMBER_ENV": "local",
}


def main() -> None:
    os.environ.update(FAKE_ENV)
    os.environ.pop("DYNAMODB_ENDPOINT_URL", None)

    import uvicorn
    from moto import mock_aws

    from core import db
    from core.config import get_settings, reset_settings
    from devtools import seed
    from devtools.tables import create_all

    os.environ["DEMO_COORDINATOR_ID"] = seed.COORDINATOR_ID
    reset_settings()
    db.reset_client()

    with mock_aws():
        settings = get_settings()
        client = db.get_client(settings)
        create_all(client, settings.table)
        seed.seed_demo(client, settings.table)

        print("\nEmber local demo (fake DynamoDB, data resets on restart)")
        print("Swagger:     http://127.0.0.1:8000/docs")
        print(f"Region:      {seed.REGION_ID}")
        print(f"Point:       X-Role=point        X-User-Id={seed.POINT_ID}")
        print(f"Shelter:     X-Role=shelter      X-User-Id={seed.SHELTER_ID}")
        print(f"Volunteer:   X-Role=volunteer    X-User-Id={seed.VOLUNTEER_ID}")
        print(f"Volunteer 2: X-Role=volunteer    X-User-Id={seed.VOLUNTEER_2_ID}")
        print(f"Coordinator: X-Role=coordinator  X-User-Id={seed.COORDINATOR_ID}\n")

        from app.main import app

        uvicorn.run(app, host="127.0.0.1", port=8000)


if __name__ == "__main__":
    main()
