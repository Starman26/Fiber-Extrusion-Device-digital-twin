"""Stands in for the FrED program in the launcher tests: `python fake_gui.py PORT [exit]`.

Serves the twin link on PORT with tests/fake_twin_server.py until it is terminated, like the
real program. With `exit` it prints a line and ends at once, like a program that cannot start.
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from fake_twin_server import FakeTwinServer  # noqa: E402

if len(sys.argv) > 2 and sys.argv[2] == "exit":
    print("qt.qpa.xcb: could not connect to display")
    sys.exit(3)

server = FakeTwinServer(port=int(sys.argv[1])).start()
print("fake FrED program listening on %d" % server.port, flush=True)
try:
    while True:
        time.sleep(0.2)
finally:
    server.stop()
