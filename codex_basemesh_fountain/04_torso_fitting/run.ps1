& blender -b --factory-startup --python-exit-code 1 -P model.py | Select-Object -Last 5
& blender -b Torso.blend --python-exit-code 1 -P verify.py | Select-Object -Last 9
