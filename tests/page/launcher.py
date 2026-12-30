"""Starts Python as a child, as python.exe in a Windows .venv does. Stopping this one leaves it."""
import subprocess
import sys

sys.exit(subprocess.call([sys.executable, *sys.argv[1:]]))
