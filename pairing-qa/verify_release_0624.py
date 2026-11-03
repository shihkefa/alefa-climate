"""Validate the release against build provenance, binary structure and archive contents."""
from pathlib import Path
import argparse
import hashlib
import json
import subprocess
import sys
import zipfile

parser = argparse.ArgumentParser()
parser.add_argument('release', type=Path)
args = parser.parse_args()
release = args.release.resolve()
sha = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()
meta = json.loads((release / 'build-info.json').read_text(encoding='utf-8'))
provenance = json.loads((release / 'validation/build-0624-provenance.json').read_text())
assert meta['version'] == '0.6.24' and provenance['exit_code'] == 0
assert meta['uart']['tx_gpio'] == 20 and meta['uart']['rx_gpio'] == 19
pins = json.loads((release / 'validation/uart-pins-0624.json').read_text())
assert pins['tx']['gpio'] == 20 and pins['rx']['gpio'] == 19
assert provenance['source_after_compile_matches'] and provenance['target'] == 'esp32c6'
assert meta['compile']['esp_idf'] == 'v5.5.6', meta['compile']
assert meta['compile']['esphome'] == '2026.10.1'
source = release / 'source'
assert meta['compile']['config_sha256'] == sha(source / 'Universal-C6-Pairing.yaml')
for n, h in provenance['source_sha256'].items():
    assert sha(source / n) == h, n
for n, h in provenance['generated_source_sha256'].items():
    assert h == provenance['source_sha256'][n], n
for n, h in meta['source_sha256'].items():
    assert sha(source / n) == h, n
print('PASS: version 0.6.24; all delivered source equals the compiled source, including generated C++')

sdk = (release / 'validation/build-0624-sdkconfig.txt').read_text()
for setting in ('CONFIG_OPENTHREAD_FTD=y', 'CONFIG_ENABLE_MATTER_OVER_THREAD=y',
                'CONFIG_THREAD_NETWORK_COMMISSIONING_DRIVER=y', 'CONFIG_ENABLE_CHIPOBLE=y',
                'CONFIG_ESPTOOLPY_FLASHSIZE_4MB=y', '# CONFIG_ENABLE_WIFI_STATION is not set'):
    assert setting in sdk, setting
print('PASS: actual SDK configuration uses Thread FTD + BLE commissioning, 4MB; no Matter-over-Wi-Fi station')

app = (release / 'alefa-universal.app.bin').read_bytes()
factory = (release / 'alefa-universal.factory.bin').read_bytes()
boot = (release / 'bootloader.bin').read_bytes()
table = (release / 'partition-table.bin').read_bytes()
assert app == (release / 'alefa-universal.ota.bin').read_bytes()
assert factory[:len(boot)] == boot
assert factory[0x8000:0x8000+len(table)] == table
assert factory[0x10000:] == app
assert b'0.6.24' in app
assert 'version: "0.6.24"' in (source / 'Universal-C6-Pairing.yaml').read_text(encoding='utf-8')
print('PASS: factory contains the exact bootloader, partition table and versioned application at correct offsets')

archive = release / 'Alpha-Universal-C6-v0.6.24-Matter.zip'
manifest = {}
for line in (release / 'SHA256SUMS.txt').read_text().splitlines():
    h, n = line.split('  ', 1)
    assert n not in manifest
    manifest[n] = h
with zipfile.ZipFile(archive) as z:
    names = z.namelist()
    assert len(names) == len(set(names))
    assert set(names) == set(manifest) | {'SHA256SUMS.txt'}
    assert not any(n.endswith(('.zip', '.pyc')) or '__pycache__' in n or 'credentials' in n.lower() for n in names)
    assert z.testzip() is None
    for n, h in manifest.items():
        assert hashlib.sha256(z.read(n)).hexdigest() == h == sha(release / n), n
print(f'PASS: ZIP CRC, complete SHA256 manifest and {len(names)} unique entries; no nested old ZIP or private credentials')
subprocess.run([sys.executable, str(Path(__file__).with_name('preflash_images_0624.py')), str(release)], check=True)
