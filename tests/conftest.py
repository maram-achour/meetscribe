import os
import tempfile

# données de test isolées (avant tout import de meetscribe.config)
os.environ["MEETSCRIBE_DATA"] = tempfile.mkdtemp(prefix="meetscribe_test_")
