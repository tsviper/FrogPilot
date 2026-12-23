"""Shows the change log the way the update screen gets it, and checks it. Usage: python3 test_change_log.py /path/to/FrogPilot"""
import importlib.util, re, sys
from pathlib import Path
root = Path(sys.argv[1]); notes = (root / "RELEASES.md").read_bytes()
assert b"r = f.read().split(b'\\n\\n', 1)[0]" in (root / "system/updated/updated.py").read_bytes(), "the updater reads the change log differently now"
spec = importlib.util.spec_from_file_location("markdown", root / "common/markdown.py"); md = importlib.util.module_from_spec(spec); spec.loader.exec_module(md)
top = notes.split(b"\n\n", 1)[0].decode()
assert top.startswith("My FrogPilot ("), "the newest section must be the owner's own"
assert top.isascii() and all(len(line) <= 110 for line in top.split("\n")), "keep it plain and short"
assert not re.search(r"[A-HJ-NPR-Z0-9]{17}|\d+\.\d+\.\d+\.\d+|@", top), "private information"
html = md.parse_markdown(top); print(html); assert html.count("<li>") == len(re.findall(r"^ *\* ", top, re.M))
print("PASS")
