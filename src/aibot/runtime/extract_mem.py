import re
import sys

pid = sys.argv[1]
maps_file = f"/proc/{pid}/maps"
mem_file = f"/proc/{pid}/mem"

sessions = set()
with open(maps_file) as map_f, open(mem_file, "rb", 0) as mem_f:
    for line in map_f:
        if "rw" not in line:
            continue
        m = re.match(r"([0-9A-Fa-f]+)-([0-9A-Fa-f]+)", line)
        if m:
            start = int(m.group(1), 16)
            end = int(m.group(2), 16)
            try:
                mem_f.seek(start)
                chunk = mem_f.read(end - start)
                matches = re.finditer(
                    rb"(?<![A-Za-z0-9_-])[A-Za-z0-9_-]{352,365}(?![A-Za-z0-9_-])", chunk
                )
                for match in matches:
                    s = match.group(0).decode("ascii")
                    if s.startswith("A") or s.startswith("B"):
                        sessions.add(s)
            except Exception:  # noqa: S110 - best-effort; the caller handles a missing value
                pass

for s in sessions:
    print(s)
