import os
import subprocess,pathlib
p=pathlib.Path.cwd()
subprocess.run([os.environ.get('EDGE_EXE', 'msedge'),'--headless','--no-first-run','--disable-gpu','--disable-background-networking','--user-data-dir='+str(p/'testprofile'),'--window-size=1260,860','--virtual-time-budget=2000','--screenshot='+str(p/'check.png'),(p/'Landmarks.html').as_uri()],capture_output=True,timeout=25,creationflags=subprocess.CREATE_NO_WINDOW)

