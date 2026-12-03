"""Download the independently hosted N-CMAPSS subset with an integrity check."""
import hashlib
import os
from pathlib import Path
import urllib.request

URL = "https://huggingface.co/datasets/NovaBenya/N-CMAPSS_DS02-006.h5/resolve/6bb6434f071ccc2c7006660941b59a5d699cc634/N-CMAPSS_DS02-006.h5"
SHA256 = "47971a68b239ecb756833218a95d68ded6eb7e63ee84e86671c8b188de1ca765"
SIZE = 2450472504
DEST = Path("data/raw/N-CMAPSS_DS02-006.h5")


def digest(path):
    sha = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            sha.update(block)
    return sha.hexdigest()


def main():
    DEST.parent.mkdir(parents=True, exist_ok=True)
    if DEST.exists():
        if DEST.stat().st_size == SIZE and digest(DEST) == SHA256:
            print(f"Verified {DEST}")
            return
        raise RuntimeError(f"Existing {DEST} is incomplete or failed verification; preserve or remove it before retrying")
    part = DEST.with_suffix(DEST.suffix + ".part")
    offset = part.stat().st_size if part.exists() else 0
    if offset > SIZE:
        raise RuntimeError("Partial download exceeds expected file size")
    if offset < SIZE:
        req = urllib.request.Request(URL, headers={"Range": f"bytes={offset}-"} if offset else {})
        with urllib.request.urlopen(req, timeout=60) as response:
            if offset and (response.status != 206 or not response.headers.get("Content-Range", "").startswith(f"bytes {offset}-")):
                raise RuntimeError("Server did not honor the requested resume range")
            with part.open("ab" if offset else "wb") as output:
                while chunk := response.read(1024 * 1024):
                    output.write(chunk)
    if part.stat().st_size != SIZE or digest(part) != SHA256:
        raise RuntimeError("Download failed size or SHA-256 verification")
    os.replace(part, DEST)
    print(f"Verified {DEST}")


if __name__ == "__main__":
    main()
