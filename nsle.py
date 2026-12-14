"""Issue with Certbot and deploy a PEM lineage to NetScaler."""
import argparse
import base64
import fcntl
import getpass
import os
from pathlib import Path
import re
import secrets
import subprocess
import sys
from urllib.parse import urlsplit

import certifi
import requests
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization as ser


def validate(folder, domains):
    path = folder / 'fullchain.pem'
    chain = x509.load_pem_x509_certificates(path.read_bytes())
    if len(chain) < 2:
        raise ValueError('Missing intermediate certificate')
    key = ser.load_pem_private_key((folder / 'privkey.pem').read_bytes(), None)
    if key.public_key() != chain[0].public_key():
        raise ValueError('Key mismatch')
    names = chain[0].extensions.get_extension_for_class(
        x509.SubjectAlternativeName).value.get_values_for_type(x509.DNSName)
    if set(map(str.lower, names)) != set(map(str.lower, domains)):
        raise ValueError(f'Unexpected SANs: {names}')
    for child, parent in zip(chain, chain[1:]):
        child.verify_directly_issued_by(parent)
    subprocess.run(['openssl', 'verify', '-purpose', 'sslserver', '-CAfile',
                    certifi.where(), '-untrusted', str(path)],
                   input=chain[0].public_bytes(ser.Encoding.PEM), check=True)
    print('SAN:', ', '.join(names), 'Expires:', chain[0].not_valid_after_utc)
    return chain, key


class ADC:
    def __init__(self, url, user, ca):
        parsed = urlsplit(url)
        if (parsed.scheme != 'https' or not parsed.hostname or parsed.username
                or parsed.path.strip('/') or parsed.query or parsed.fragment):
            raise ValueError('Expected https://adc.example.org')
        self.url = url.rstrip('/') + '/nitro/v1/config/'
        self.session = requests.Session()
        self.session.trust_env = False
        self.session.verify = ca or True
        password = os.environ.get('NSLE_PASSWORD') or getpass.getpass('ADC password: ')
        self.session.headers.update({'X-NITRO-USER': user, 'X-NITRO-PASS': password})

    def call(self, resource, data=None, action=None):
        response = self.session.request('GET' if data is None else 'POST',
            self.url + resource, params={'action': action} if action else {},
            json=None if data is None else {resource: data},
            timeout=(8, 45), allow_redirects=False)
        if not 200 <= response.status_code < 300:
            raise RuntimeError(f'{resource} {action or ""}: HTTP {response.status_code}')
        result = response.json() if response.content.strip() else {}
        if int(result.get('errorcode', 0)):
            raise RuntimeError(f"{resource}: NITRO {result['errorcode']}")
        return result

    def inventory(self):
        rows = self.call('sslcertkey')['sslcertkey']
        return {row['certkey']: row for row in rows}

    def upload(self, content, suffix):
        filename = 'le-' + secrets.token_hex(10) + suffix
        self.call('systemfile', dict(filename=filename, filelocation='/nsconfig/ssl/',
            fileencoding='BASE64', filecontent=base64.b64encode(content).decode()))
        return '/nsconfig/ssl/' + filename


def matches(row, cert):
    serial = str(row.get('serial', '')).replace(':', '').strip()
    return bool(serial) and int(serial, 16) == cert.serial_number


def deploy(adc, name, chain, key, apply=False, create=False, save=False):
    inventory = adc.inventory()
    if name not in inventory and not create:
        raise ValueError('Unknown certKey. Use --create for a new object.')
    if name in inventory and not inventory[name].get('key'):
        raise ValueError('Refusing to replace a CA or keyless object')
    parent = None
    changed = False
    for i in reversed(range(len(chain))):
        cert = chain[i]
        obj = name if i == 0 else 'le-ca-' + cert.fingerprint(hashes.SHA256()).hex()[:24]
        row = inventory.get(obj, {})
        replace = not matches(row, cert)
        if i and row and replace:
            raise ValueError('CA name collision')
        old = row.get('linkcertkeyname')
        relink = bool(parent and old != parent)
        print(obj, ('update' if row else 'create') if replace else 'unchanged',
              'link -> ' + parent if relink else '')
        if apply and (replace or relink):
            changed = True
            payload = dict(certkey=obj)
            if replace:
                payload['cert'] = adc.upload(cert.public_bytes(ser.Encoding.PEM), '.crt')
                if not i:
                    password = secrets.token_hex(15)
                    pem = key.private_bytes(ser.Encoding.PEM, ser.PrivateFormat.TraditionalOpenSSL,
                                            ser.BestAvailableEncryption(password.encode()))
                    payload.update(key=adc.upload(pem, '.key'), inform='PEM',
                                   password=True, passplain=password)
            if relink and old:
                adc.call('sslcertkey', dict(certkey=obj), 'unlink')
            try:
                if replace:
                    adc.call('sslcertkey', payload, 'update' if row else None)
            except Exception:
                if relink and old and matches(adc.inventory()[obj], chain[i]) is False:
                    adc.call('sslcertkey', dict(certkey=obj, linkcertkeyname=old), 'link')
                raise
            if parent and adc.inventory()[obj].get('linkcertkeyname') != parent:
                adc.call('sslcertkey', dict(certkey=obj, linkcertkeyname=parent), 'link')
            actual = adc.inventory()[obj]
            if not matches(actual, cert) or (parent and actual.get('linkcertkeyname') != parent):
                raise RuntimeError('Check ADC state for ' + obj)
        parent = obj
    if apply and save and changed:
        adc.call('nsconfig', {}, 'save')


def main():
    p = argparse.ArgumentParser(description=__doc__, epilog="Run --menu for interactive mode.")
    p.add_argument('-d', '--domain', action='append', required=True)
    p.add_argument('--name', required=True, help='NetScaler certKey and Certbot lineage name')
    p.add_argument('--state', type=Path, default=Path.home()/'.local/share/nsle')
    source = p.add_mutually_exclusive_group()
    source.add_argument('--pem', type=Path, help='Directory with fullchain.pem and privkey.pem')
    source.add_argument('--issue', action='store_true', help='Request or renew via Certbot')
    p.add_argument('--email')
    p.add_argument('--staging', action='store_true')
    p.add_argument('--adc')
    p.add_argument('--user')
    p.add_argument('--ca', help='PEM trust file for ADC management HTTPS')
    p.add_argument('--apply', action='store_true')
    p.add_argument('--create', action='store_true')
    p.add_argument('--save', action='store_true', help='Save entire ADC configuration after changes')
    p.add_argument('plugin', nargs=argparse.REMAINDER, help='After -- supply Certbot plugin options')
    argv = sys.argv[1:]
    if argv == ['--menu'] or (not argv and sys.stdin.isatty()):
        from wizard import wizard
        argv = wizard()
    a = p.parse_args(argv)
    if not re.fullmatch('[A-Za-z0-9][A-Za-z0-9_.-]{0,30}', a.name) or a.name.startswith('le-ca-'):
        p.error('Invalid certKey name')
    if a.staging and (not a.issue or a.adc or a.apply):
        p.error('Staging requires --issue without ADC')
    if bool(a.adc) != bool(a.user) or (a.apply and not a.adc) or (a.save and not a.apply):
        p.error('Use --adc with --user, --apply for deployment and optionally --save')
    if a.plugin and (not a.issue or a.plugin[0] != '--'):
        p.error('Use --issue and put plugin options after --')
    state = a.state.expanduser().resolve()
    state.mkdir(parents=True, exist_ok=True, mode=0o700)
    lock = (state/'run.lock').open('a')
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    root = state / ('staging' if a.staging else 'production')
    if a.issue:
        if not a.email or not a.plugin[1:]:
            p.error('Supply --email and Certbot authentication options after --')
        cmd = [str(Path(sys.executable).with_name('certbot')), 'certonly',
               '--config-dir', str(root/'config'), '--work-dir', str(root/'work'),
               '--logs-dir', str(root/'logs'), '--cert-name', a.name, '--email', a.email,
               '--agree-tos', '--keep-until-expiring', '--key-type', 'rsa', '--rsa-key-size', '2048']
        if a.staging:
            cmd.append('--staging')
        for domain in a.domain:
            cmd.extend(['-d', domain])
        subprocess.run(cmd + a.plugin[1:], check=True,
                       env={k:v for k,v in os.environ.items() if k != 'NSLE_PASSWORD'})
        if a.staging:
            print('Staging complete. ADC untouched.')
            return
    chain, key = validate(a.pem or root/'config/live'/a.name, a.domain)
    if a.adc:
        deploy(ADC(a.adc, a.user, a.ca), a.name, chain, key, a.apply, a.create, a.save)


if __name__ == '__main__':
    os.umask(0o077)
    try:
        main()
    except (KeyboardInterrupt, EOFError):
        sys.exit("Cancelled")
    except (OSError, ValueError, RuntimeError, KeyError, subprocess.CalledProcessError,
            x509.ExtensionNotFound, requests.RequestException) as exc:
        sys.exit(f'nsle: {exc}')
