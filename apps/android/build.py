#!/usr/bin/env python3
"""Dependency-free SDK build. Builds shared React source, never a remote-page placeholder.

ANDROID_HOME/JAVA_HOME override defaults; keys and passwords NEVER enter the repository.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import zipfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
TOOLS = Path('/opt/data/profiles/ada/tools/android')
def discover_jdk() -> Path:
    if os.environ.get('JAVA_HOME'):
        return Path(os.environ['JAVA_HOME'])
    candidate = next((TOOLS/'jdk').glob('jdk-*'), None)
    if candidate is None:
        raise RuntimeError('Set JAVA_HOME to an installed JDK before building the Android app.')
    return candidate


JDK = discover_jdk()
SDK = Path(os.environ.get('ANDROID_HOME', str(TOOLS/'sdk')))
BUILD = HERE/'build'
PRIVATE = Path(os.environ.get('AD5X_ANDROID_SIGNING_DIR', '/opt/data/profiles/ada/runtime/private/ad5x-android'))
ENV = dict(os.environ, JAVA_HOME=str(JDK), ANDROID_USER_HOME=str(TOOLS/'cache'),
           TMPDIR=str(TOOLS/'cache'), PATH=str(JDK/'bin')+os.pathsep+os.environ['PATH'])
BT = SDK/'build-tools/35.0.0'
ANDROID = SDK/'platforms/android-35/android.jar'

def run(args, **kwargs):
    subprocess.run([str(a) for a in args], env=ENV, check=True, **kwargs)

def signing():
    PRIVATE.mkdir(parents=True, exist_ok=True, mode=0o700)
    PRIVATE.chmod(0o700)
    password = PRIVATE/'development-password'
    key = PRIVATE/'development.p12'
    if not password.exists():
        if key.exists():
            raise RuntimeError('Existing key has no password file. Restore it; never replace an upgrade key.')
        fd = os.open(password, os.O_WRONLY|os.O_CREAT|os.O_EXCL, 0o600)
        with os.fdopen(fd,'w') as stream:
            stream.write(secrets.token_urlsafe(48))
    ENV['AD5X_ANDROID_KEY_PASSWORD'] = password.read_text().strip()
    if not key.exists():
        run([JDK/'bin/keytool','-genkeypair','-keystore',key,'-storetype','PKCS12',
             '-storepass:env','AD5X_ANDROID_KEY_PASSWORD','-keypass:env','AD5X_ANDROID_KEY_PASSWORD',
             '-alias','ad5x-development','-keyalg','RSA','-keysize','3072','-validity','3650',
             '-dname','CN=AD5X Link Development, O=AD5X Link'])
        key.chmod(0o600)
    return key

def apk(name, manifest, sources, extra_classpath=None, assets=None):
    folder=BUILD/name
    if folder.exists():
        shutil.rmtree(folder)
    classes=folder/'classes'; classes.mkdir(parents=True)
    classpath=str(ANDROID)+(os.pathsep+str(extra_classpath) if extra_classpath else '')
    run([JDK/'bin/javac','--release','8','-classpath',classpath,'-d',classes,*sources])
    jar=folder/'classes.jar'
    with zipfile.ZipFile(jar,'w') as archive:
        for path in sorted(classes.rglob('*.class')):
            archive.write(path,path.relative_to(classes).as_posix())
    run([BT/'d8','--min-api','26','--lib',ANDROID,'--output',folder,jar])
    base=folder/'base.apk'
    command=[BT/'aapt2','link','-I',ANDROID,'--manifest',manifest,'-o',base]
    if assets:
        command.extend(['-A',assets])
    run(command)
    with zipfile.ZipFile(base,'a',compression=zipfile.ZIP_DEFLATED) as archive:
        archive.write(folder/'classes.dex','classes.dex')
    aligned=folder/'aligned.apk'
    run([BT/'zipalign','-f','-p','4',base,aligned])
    output=HERE/'artifacts'/f'{name}.apk'; output.parent.mkdir(exist_ok=True)
    key=signing()
    run([BT/'apksigner','sign','--ks',key,'--ks-key-alias','ad5x-development',
         '--ks-pass','env:AD5X_ANDROID_KEY_PASSWORD','--key-pass','env:AD5X_ANDROID_KEY_PASSWORD',
         '--out',output,aligned])
    run([BT/'apksigner','verify','--verbose','--print-certs',output])
    run([BT/'aapt2','dump','badging',output])
    return output,jar

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--with-tests',action='store_true')
    args=parser.parse_args()
    BUILD.mkdir(parents=True,exist_ok=True)
    assets=BUILD/'assets'; assets.mkdir(exist_ok=True)
    run(['npm','exec','vite','--','build','--outDir',assets/'web','--emptyOutDir'],cwd=ROOT/'apps/web')
    shutil.copy2(HERE/'bridge.js',assets/'bridge.js')
    output,jar=apk('ad5x-link-0.1.0-dev.1',HERE/'AndroidManifest.xml',sorted((HERE/'src').rglob('*.java')),assets=assets)
    with zipfile.ZipFile(output) as archive:
        names=archive.namelist()
        assert 'classes.dex' in names and 'assets/web/index.html' in names and 'assets/bridge.js' in names
        assert any(name.startswith('assets/web/assets/') and name.endswith('.js') for name in names)
    metadata={'apk':output.name,'sha256':hashlib.sha256(output.read_bytes()).hexdigest(),
              'signing':'development; non-debuggable; not a user production/release key',
              'package':'link.ad5x.android','version':'0.1.0-dev.1','versionCode':1,
              'minimumAndroidApi':26,'targetAndroidApi':35,
              'sharedUiSourceSha256':hashlib.sha256((ROOT/'apps/web/src/App.tsx').read_bytes()).hexdigest(),
              'notifications':False}
    (output.parent/'build-info.json').write_text(json.dumps(metadata,indent=2)+'\n')
    (output.parent/'SHA256SUMS').write_text(f'{metadata["sha256"]}  {output.name}\n')
    if args.with_tests:
        apk('ad5x-link-instrumentation',ROOT/'tests/android/AndroidManifest.xml',sorted((ROOT/'tests/android/src').rglob('*.java')),extra_classpath=jar)
    print('APK:',output)
    print('SHA256:',metadata['sha256'])

if __name__=='__main__':
    main()
