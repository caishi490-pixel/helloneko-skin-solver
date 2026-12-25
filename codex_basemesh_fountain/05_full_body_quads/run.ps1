& blender -b --factory-startup --python-exit-code 1 -P body.py | Select-Object -Last 5
& blender -b Body.blend --python-exit-code 1 -P check.py | Tee-Object report.txt | Select-String 'RESULT|Error'
