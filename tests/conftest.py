"""Point every test at a throwaway Ascend home before any ascend module is imported.

Without this, tests read the user's real .env/tokens and write fixtures into the real
database and vault.
"""

import os
import tempfile

_root = tempfile.mkdtemp(prefix="ascend-test-")
os.environ["ASCEND_HOME"] = os.path.join(_root, "data")
os.environ["ASCEND_CONFIG_HOME"] = os.path.join(_root, "config")
os.environ["ASCEND_VAULT_PATH"] = os.path.join(_root, "vault")
os.environ["ASCEND_GOOGLE_CLIENT_ID"] = ""
os.environ["ASCEND_GOOGLE_CLIENT_SECRET"] = ""
