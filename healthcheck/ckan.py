"""A small CKAN client using only the standard library."""
from __future__ import annotations

import json
import os
import time
import urllib.parse
import urllib.request

from . import __version__

USER_AGENT = f"open-data-health-check/{__version__}"


class CkanError(RuntimeError):
    pass


def _get(url: str, retries: int = 3, timeout: int = 90) -> bytes:
    last_error = None
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.read()
        except Exception as exc:  # network errors, 5xx
            last_error = exc
            time.sleep(2 ** attempt)
    raise CkanError(f"Could not fetch {url}: {last_error}")


class Ckan:
    def __init__(self, api_root: str, cache_dir: str | None = None):
        self.api_root = api_root if api_root.endswith("/") else api_root + "/"
        self.site_root = self.api_root.split("/api/")[0]
        self.cache_dir = cache_dir
        if cache_dir:
            os.makedirs(cache_dir, exist_ok=True)

    def _cached(self, key: str, fetch):
        if not self.cache_dir:
            return fetch()
        path = os.path.join(self.cache_dir, key)
        if os.path.exists(path):
            with open(path, "rb") as fh:
                return fh.read()
        data = fetch()
        with open(path, "wb") as fh:
            fh.write(data)
        return data

    def action(self, name: str, **params):
        query = urllib.parse.urlencode(params)
        url = f"{self.api_root}{name}?{query}"
        key = f"{name}_{urllib.parse.quote(query, safe='')[:150]}.json"
        body = json.loads(self._cached(key, lambda: _get(url)))
        if not body.get("success"):
            raise CkanError(f"{name} failed: {body.get('error')}")
        return body["result"]

    def all_packages(self, page_size: int = 200) -> list[dict]:
        """Every public dataset, paged through package_search."""
        packages: list[dict] = []
        start = 0
        while True:
            result = self.action("package_search", rows=page_size, start=start, sort="name asc")
            batch = result.get("results", [])
            packages.extend(batch)
            start += len(batch)
            if not batch or start >= result.get("count", 0):
                break
        seen, unique = set(), []
        for pkg in packages:
            if pkg["id"] not in seen:
                seen.add(pkg["id"])
                unique.append(pkg)
        return unique

    def datastore_dump(self, resource_id: str) -> str:
        url = f"{self.site_root}/datastore/dump/{resource_id}"
        return self._cached(f"dump_{resource_id}.csv", lambda: _get(url, timeout=300)).decode("utf-8-sig")
