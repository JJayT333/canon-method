"""Rebuild the ids, the chunks and the journal pages for one words folder, in one command. No model is called.

Runs words_chunks.py then words_journal.py on the same folder. The label files a model wrote must already be there.
Usage: python tools/rebuild_journal.py --root <folder>     (try: --root example/words)
"""
import os
import subprocess
import sys

here = os.path.dirname(os.path.abspath(__file__))
for script in ("words_chunks.py", "words_journal.py"):
    done = subprocess.run([sys.executable, "-I", os.path.join(here, script), *sys.argv[1:]], stdin=subprocess.DEVNULL)
    if done.returncode:
        sys.exit(done.returncode)
