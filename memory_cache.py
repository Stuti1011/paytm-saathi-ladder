"""Small in-memory caches with expiry. Deliberately NOT written to disk: they hold transaction text, which is
personal financial data (DPDP: keep only what is needed, for as short a time as needed). A restart clears them."""
import hashlib
import json
import threading
import time


def key_of(*parts):
    return hashlib.sha256(json.dumps(parts, ensure_ascii=False, sort_keys=True, default=str).encode()).hexdigest()


class TTLCache:
    def __init__(self, ttl_seconds=1800, max_items=16):
        self.ttl, self.max, self.data, self.lock = ttl_seconds, max_items, {}, threading.Lock()

    def get(self, key):
        with self.lock:
            hit = self.data.get(key)
            if not hit:
                return None
            if time.monotonic() - hit[0] > self.ttl:
                del self.data[key]
                return None
            return hit[1]

    def set(self, key, value):
        with self.lock:
            if len(self.data) >= self.max and key not in self.data:
                del self.data[min(self.data, key=lambda k: self.data[k][0])]   # drop the oldest
            self.data[key] = (time.monotonic(), value)

    def clear(self):
        with self.lock:
            self.data.clear()
