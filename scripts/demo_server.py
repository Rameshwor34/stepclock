"""Container entry point. Only the generated demo is available inside the container."""
from pathlib import Path
from tempfile import TemporaryDirectory

import uvicorn

from stepclock.app.api import make_app
from stepclock.app.work import Work
from stepclock.demo import demo


def prepare(root):
    study = root / "example"
    if not study.exists():
        with TemporaryDirectory(dir=root) as folder:
            staging = Path(folder) / "example"
            demo(staging, "configs/jobs/made_up_box.yaml")
            staging.rename(study)
    return Work(study, encoder="tiny")


if __name__ == "__main__":
    # Only the container listens on all interfaces. Compose publishes on loopback.
    uvicorn.run(make_app(prepare(Path("/study"))), host="0.0.0.0", port=8321)
