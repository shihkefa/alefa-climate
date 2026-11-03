"""Emit the current actual-method test fixtures for the Linux build host."""
from pathlib import Path
import hashlib
import json
import shutil
import subprocess
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]
QA = ROOT / 'pairing-qa'
def run(script, *args):
    subprocess.run([sys.executable, str(QA / script), *map(str, args)], check=True)
run('identity_0624_check.py', '--emit-cpp', QA / 'identity-0624.cpp')
run('fan_portal_regression_0623_check.py', '--emit-cpp', QA / 'fan-portal-0624.cpp')
run('uart_workflow_0623_check.py')
shutil.copy2(QA / 'uart-workflow-0623.cpp', QA / 'uart-workflow-0624.cpp')
run('protocol_0618_check.py', '--emit-cpp', QA / 'protocol-0624.cpp')
run('service_semantics_0618_check.py', '--emit-cpp', QA / 'services-0624.cpp')
run('wifi_policy_check.py', '--emit', QA / 'wifi-policy-0624.cpp')
run('led_policy_0623_check.py')
shutil.copy2(QA / 'led-policy-0623.cpp', QA / 'led-policy-0624.cpp')
files = [QA / (name + '-0624.cpp') for name in
         ('identity', 'uart-workflow', 'fan-portal', 'protocol', 'services', 'wifi-policy', 'led-policy')]
files += [QA / name for name in ('matter_startup_check.py', 'setup_flow_0623_check.py', 'qr_render_check.py')]
manifest = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in files}
with zipfile.ZipFile(QA / 'audit-0624-source.zip', 'w', zipfile.ZIP_DEFLATED) as z:
    for p in files:
        z.write(p, p.name)
    z.writestr('manifest.json', json.dumps(manifest))
print('Audit fixtures:', len(files))
