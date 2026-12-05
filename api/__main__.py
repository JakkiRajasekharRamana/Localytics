"""Local run: python -m api [--host 127.0.0.1] [--port 8766] [--static DIR ...]."""

import argparse
import os

import uvicorn


def main():
    parser = argparse.ArgumentParser(description="Run the Localytics API.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8766)
    parser.add_argument(
        "--static",
        action="append",
        default=None,
        help="folder of the built web site to serve at / (repeatable; default: web/dist if built)",
    )
    parser.add_argument("--reload", action="store_true", help="restart when Python files change")
    args = parser.parse_args()
    if args.static:
        os.environ["LOCALYTICS_STATIC"] = os.pathsep.join(args.static)
    if args.host not in ("127.0.0.1", "localhost", "::1") and not os.environ.get(
        "LOCALYTICS_ALLOWED_HOSTS"
    ):
        print(
            "Only requests addressed to 127.0.0.1 or localhost are answered. To open the map from "
            "another device, set LOCALYTICS_ALLOWED_HOSTS to this computer's address, e.g. "
            "LOCALYTICS_ALLOWED_HOSTS=192.168.1.20"
        )
    uvicorn.run("api.main:app", host=args.host, port=args.port, reload=args.reload)


if __name__ == "__main__":
    main()
