"""Sample the configured verifier and admission limits using synthetic values."""

import json
import math
import resource
import statistics
import time
from concurrent.futures import ThreadPoolExecutor

from app.auth.security import HASH, Busy, HashSlots


def main():
    password = "synthetic benchmark passphrase"
    encoded = HASH.hash(password)
    for _ in range(10):
        HASH.verify(password, encoded)
    for concurrency in (1, 2, 4, 8, 20):
        slots = HashSlots()

        def verify(index):
            start = time.monotonic()
            try:
                slots.run(HASH.verify, password if index % 2 else "incorrect fixture", encoded)
            except Busy:
                return None
            return (time.monotonic() - start) * 1000

        with ThreadPoolExecutor(concurrency) as pool:
            results = list(pool.map(verify, range(30)))
        times = sorted(value for value in results if value is not None)
        print(
            json.dumps(
                {
                    "concurrency": concurrency,
                    "samples": len(results),
                    "busy": results.count(None),
                    "p50_ms": round(statistics.median(times), 1),
                    "p95_ms": round(times[math.ceil(len(times) * 0.95) - 1], 1),
                    "peak_rss_kib": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
                }
            )
        )


if __name__ == "__main__":
    main()
