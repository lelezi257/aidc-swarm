"""Build the bundled Web entry when installing from a fresh source checkout."""
from pathlib import Path
import subprocess

from setuptools import setup
from setuptools.command.build_py import build_py


class BuildConsole(build_py):
    def run(self):
        root = Path(__file__).resolve().parent
        assets = root / "aidc_swarm" / "api" / "assets"
        if any(not (assets / name).is_file() for name in ("console.js", "console.css")):
            source = root / "web"
            subprocess.run(["npm", "ci"], cwd=source, check=True)
            subprocess.run(["npm", "run", "build"], cwd=source, check=True)
        super().run()


setup(cmdclass={"build_py": BuildConsole})
