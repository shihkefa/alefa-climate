"""Read-only verification of v0.7.13 ESP32-C6 images, partitions, release and source hashes.
Format reference: Espressif esptool firmware-image-format documentation.
Never opens a serial port or flashes hardware.
"""
from pathlib import Path
import argparse, gzip, hashlib, json, re, struct, zipfile
if not __debug__:
    raise RuntimeError("Verification requires assertions. Run without -O.")
p=argparse.ArgumentParser();p.add_argument('release',type=Path)
scope=p.add_mutually_exclusive_group()
scope.add_argument('--images-only',action='store_true',help='Verify images before the archive is created')
scope.add_argument('--extracted',action='store_true',help='Check an unpacked bundle without the outer archive or its digest')
a=p.parse_args()
release=a.release.resolve()
sha=lambda data:hashlib.sha256(data).hexdigest()
meta=json.loads((release/'build-info.json').read_text(encoding='utf8'))
assert meta['version']=='0.7.13' and meta['transport']=='Matter over Wi-Fi'
assert set(meta['files']) == {f'firmware/{name}.bin' for name in
    ('alefa-universal.factory', 'alefa-universal.app', 'bootloader', 'partition-table')}
assert all(meta['sdk'][k] is True for k in ('CONFIG_ESP_WIFI_ENABLED', 'CONFIG_ENABLE_WIFI_STATION',
     'CONFIG_MQTT_PROTOCOL_311','CONFIG_MQTT_TRANSPORT_SSL','CONFIG_MBEDTLS_CERTIFICATE_BUNDLE',
     'CONFIG_MBEDTLS_HAVE_TIME_DATE','CONFIG_LWIP_IPV6','CONFIG_IDF_TARGET_ESP32C6','CONFIG_ESPTOOLPY_FLASHSIZE_4MB','CONFIG_CUSTOM_COMMISSIONABLE_DATA_PROVIDER'))
assert all(meta['sdk'][k] is False for k in ('CONFIG_OPENTHREAD_ENABLED',
     'CONFIG_BT_ENABLED','CONFIG_ENABLE_CHIPOBLE','CONFIG_CHIP_ENABLE_PAIRING_AUTOSTART',
     'CONFIG_ESP_MATTER_ENABLE_OPENTHREAD','CONFIG_ENABLE_MATTER_OVER_THREAD'))
def manifest(path):
    records={}
    for line in path.read_text(encoding='utf8').splitlines():
        expected,name=line.split('  ',1)
        assert name not in records and (release/name).resolve().is_relative_to(release),name
        assert sha((release/name).read_bytes())==expected,name
        records[name]=expected
    assert records
    return records
if not a.images_only:
    records=manifest(release/'SHA256SUMS.txt')
    assert set(meta['files'])|{'README.md','build-info.json','source/Universal-C6-Pairing.yaml',
          'source/pairing-qa/legacy_identification.py','source/pairing-qa/export_handshake.mjs',
          'source/pairing-qa/handshake_samples.json','source/pairing-qa/cross_protocol.py',
          'source/pairing-qa/gree_check.cpp','source/pairing-qa/midea_check.cpp',
          'source/pairing-qa/gree_midea_integration.py','TESTS.md','MQTT.md','source/pairing-qa/test_boot74.py',
          'source/universal_c6_components/pairing_portal/mqtt_bridge.cpp',
          'source/pairing-qa/fujitsu_check.cpp','source/pairing-qa/fujitsu_integration.py'} <= set(records)
for name,info in meta['files'].items():
    data=(release/name).read_bytes();assert len(data)==info['bytes'] and sha(data)==info['sha256']
def image(data,label):
    magic,count,mode,size_freq,entry=struct.unpack_from('<BBBBI',data)
    chip=struct.unpack_from('<H',data,12)[0]
    assert magic==0xe9 and 0<count<=16 and chip==13,(label,magic,count,chip)
    assert mode==2 and size_freq>>4==2,(label,mode,size_freq)
    offset=24;check=0xef;segments=[]
    for _ in range(count):
        address,length=struct.unpack_from('<II',data,offset);offset+=8
        assert offset+length<=len(data)
        payload=data[offset:offset+length]
        for byte in payload:check^=byte
        segments.append((address,payload));offset+=length
    checksum_offset=(offset//16+1)*16-1
    assert data[checksum_offset]==check,(label,'segment XOR checksum')
    image_end=checksum_offset+1
    assert data[23]==1,(label,'missing image digest')
    assert hashlib.sha256(data[:image_end]).digest()==data[image_end:image_end+32],(label,'image digest')
    print('PASS:',label,'ESP32-C6, DIO, 4 MB;',count,'segments; XOR and appended SHA256 valid')
    return image_end+32,segments
factory=(release/'firmware/alefa-universal.factory.bin').read_bytes()
app=(release/'firmware/alefa-universal.app.bin').read_bytes()
boot=(release/'firmware/bootloader.bin').read_bytes()
partitions=(release/'firmware/partition-table.bin').read_bytes()
# Canonical bytes for the AFW01 partition layout, also checkable after extraction.
assert sha(partitions)=='a96a0a585f41819bd7f06b76e8fdb40b77235c68fb8fb4434ef7909750fbeac3'
assert factory[:len(boot)]==boot, 'Standalone bootloader differs from factory image'
assert factory[0x8000:0x8000+len(partitions)]==partitions, 'Standalone partition table differs from factory image'
assert b'alefa-mqtt' in app and b'/set/#' in app and b'/matter/reset' in app
assert b'Fujitsu TFSXW1' in app, 'Missing Fujitsu TFSXW1 in the application'
assert b"Gree UART" in app and b"Midea AC UART" in app
assert b"fujitsu_init" in app and b"0.7.13" in app and b"MHI CNS SPI" in app and b"mhi_spi" in app
assert b'Starting Matter over Wi-Fi using the ESPHome station' in app
assert b'Wi-Fi disabled for Matter Thread commissioning/operation' not in app
yaml=(release/'source/Universal-C6-Pairing.yaml').read_text(encoding='utf8')
assert 'setup_password: "12345678"' in yaml and 'version: "0.7.13"' in yaml
assert not re.search(r'^\s*ble_thread:\s*true',yaml,re.M|re.I)
cpp=(release/'source/universal_c6_components/matter/matter_component.cpp').read_text(encoding='utf8')
assert 'RendezvousInformationFlag::kOnNetwork' in cpp and 'CommissioningWindowAdvertisement::kDnssdOnly' in cpp
print("PASS: verified AFW01 partition table, STA enabled, Thread disabled, on-network Matter pairing")
ui=release/"source/universal_c6_components/pairing_portal"
packed=bytes.fromhex("".join(re.findall(r"0x([a-f0-9]{2})",(ui/"portal_ui.h").read_text())))
assert packed in app and gzip.decompress(packed)==(ui/"portal.html").read_bytes()
assert all(label in gzip.decompress(packed) for label in (b"MHI CNS SPI",b"Gree",b"Midea",b"fixed_fan",b"fujitsu_init","設定熱點開啟時也會亮綠燈".encode("utf-8")))
assert b"apple_fan_compat" in app and b"ac_slider" in app
assert "Apple 家庭風速相容".encode('utf8') in gzip.decompress(packed)
print("PASS: Matter AC slider preference, storage key and web switch in application")
print("PASS: v0.7.13 Gree, Midea, Fujitsu TFSXW1 and MHI firmware with exact compressed portal in BIN")
boot_end,_=image(factory,'bootloader @0x0');assert boot_end<=0x8000
app_end,segments=image(app,'application @0x10000');assert app_end==len(app)
assert factory[0x10000:0x10000+len(app)]==app
table=factory[0x8000:0x9000];entries=[]
for pos in range(0,len(table),32):
    magic=struct.unpack_from('<H',table,pos)[0]
    if magic==0xebeb:
        assert table[pos+16:pos+32]==hashlib.md5(table[:pos]).digest()
        break
    assert magic==0x50aa
    _,kind,sub,offset,size,label,flags=struct.unpack_from('<HBBII16sI',table,pos)
    entries.append(dict(name=label.split(b'\0')[0].decode(),type=kind,subtype=sub,offset=offset,size=size,flags=flags))
else:raise AssertionError('Partition table missing MD5')
assert [(x['name'],x['offset'],x['size']) for x in entries]==[
    ('phy_init',0x9000,0x1000),('factory',0x10000,0x370000),('alefa_factory',0x380000,0x10000),('nvs',0x390000,0x70000)]
assert all(x['flags']==0 for x in entries)
assert len(app)<=0x370000 and len(factory)<=0x380000
# esptool erases only touched ranges. Use conservative 64KiB rounding and
# model the existing per-board data to catch accidental Factory BIN padding.
erase_end=(len(factory)+0xffff)&~0xffff
assert erase_end<=0x380000
flash=bytearray(b'\xff'*(4*1024*1024))
flash[0x380000:0x390000]=bytes((i*17+3)&255 for i in range(0x10000))
flash[0x390000:]=bytes((i*23+5)&255 for i in range(0x70000))
identity_before=bytes(flash[0x380000:0x390000])
legacy_before=bytes(flash[0x390000:])
flash[:erase_end]=b'\xff'*erase_end
flash[:len(factory)]=factory
assert flash[0x380000:0x390000]==identity_before and flash[0x390000:]==legacy_before
print('PASS: Factory BIN update and conservative 64KiB erase rounding preserve identity + legacy NVS bytes')
desc=segments[0][1];assert struct.unpack_from('<I',desc)[0]==0xabcd5432
text=lambda off,n:desc[off:off+n].split(b'\0')[0].decode()
print('APP descriptor:',json.dumps(dict(version=text(16,32),project=text(48,32),time=text(80,16),date=text(96,16),idf=text(112,32))))
print('PASS: partition MD5, no OTA partition, app placement and 4 MB bounds; identity and legacy NVS excluded from factory image')
if not a.images_only and not a.extracted:
    path=release/'AFW01-v0.7.13.zip'
    assert set(manifest(release/'RELEASE-SHA256.txt'))=={path.name,'SHA256SUMS.txt'}
    with zipfile.ZipFile(path) as z:
        assert z.testzip() is None
        assert len(z.namelist())==len(records)+1
        assert set(z.namelist())==set(records)|{'SHA256SUMS.txt'}
        assert z.read('SHA256SUMS.txt')==(release/'SHA256SUMS.txt').read_bytes()
        for name,expected in records.items():
            assert sha(z.read(name))==expected,(path.name,name)
    print('PASS: archive CRC and SHA256 manifest:',path.name)
print('PASS: image and supplied manifest hashes match; no serial hardware accessed')
