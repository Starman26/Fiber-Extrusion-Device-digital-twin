# -*- mode: python ; coding: utf-8 -*-


a = Analysis(
    ['main.py'],
    pathex=[],
    binaries=[],
    # --- twin --- default calibration files read by python/twin (camera width model, IG-028)
    datas=[
        ('images', 'images'),
        ('python/twin/calibration.yaml', 'python/twin'),
        ('python/twin/ig_calibration.json', 'python/twin'),
    ],
    # --- twin --- modules imported inside functions (listed so the build never misses them)
    hiddenimports=[
        'yaml',
        'serial.tools.list_ports',
        'python.twin.fake_hw',
        'python.twin.ig_sensor',
        'python.twin.frame_logger',
        'python.twin.camera_measure',
        'python.twin.fiber_width',
        'python.twin.control',
        'python.twin.faults',
        'python.twin.link',
        'python.twin.recorder',
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='FrED_3.0',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='FrED_3.0',
)
