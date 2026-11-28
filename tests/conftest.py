import os
import sys
import tempfile
from pathlib import Path

# Importing the bot package creates empty config.json, servers.json, etc. in the
# current directory. Run the tests from a throwaway directory so the repo stays clean.
REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))
os.chdir(tempfile.mkdtemp(prefix="pavlov-bot-tests-"))
