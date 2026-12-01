import sys

# O Python do QGIS tem o GDAL; o pytest vem do .venv do projeto.
sys.path.insert(0, ".venv/Lib/site-packages")

import pytest  # noqa: E402

sys.exit(pytest.main(sys.argv[1:]))
