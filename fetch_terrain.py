"""Run once before starting the API. No user coordinates are sent."""
import gzip
from collections import Counter
from urllib.request import urlopen

from catalog import TILE, WIDTH, build_catalog, read_rows

URL = "https://s3.amazonaws.com/elevation-tiles-prod/skadi/N47/N47W122.hgt.gz"


def main():
    size = 2 * WIDTH**2
    with urlopen(URL, timeout=45) as response, gzip.GzipFile(fileobj=response) as stream:
        data = stream.read(size + 1)
    if len(data) != size:
        raise ValueError("Unexpected terrain tile size")
    trails = build_catalog(read_rows(), data)
    counts = Counter(t.direction_source for t in trails.values())
    if not counts["terrain_estimate"]:
        raise ValueError("No usable Snoqualmie terrain samples")
    temp = TILE.with_suffix(".tmp")
    temp.write_bytes(data)
    temp.replace(TILE)
    print(dict(counts))


if __name__ == "__main__":
    main()
