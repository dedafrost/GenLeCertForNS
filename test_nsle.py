import datetime as dt
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path
from cryptography import x509
from cryptography.hazmat.primitives import serialization as ser, hashes
from cryptography.hazmat.primitives.asymmetric import rsa
import nsle


def issue(name, issuer=None):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    dn = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, name)])
    now = dt.datetime.now(dt.timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(dn)
            .issuer_name(issuer[0].subject if issuer else dn)
            .public_key(key.public_key()).serial_number(x509.random_serial_number())
            .not_valid_before(now-dt.timedelta(minutes=1))
            .not_valid_after(now+dt.timedelta(days=2))
            .add_extension(x509.BasicConstraints(ca=name!='example.org', path_length=None), True)
            .add_extension(x509.SubjectAlternativeName([x509.DNSName(name)]), False)
            .sign(issuer[1] if issuer else key, hashes.SHA256()))
    return cert, key


class FakeADC:
    def __init__(self):
        self.rows, self.files, self.calls = {}, {}, []

    def inventory(self):
        return self.rows

    def upload(self, content, suffix):
        name = str(len(self.files)) + suffix
        self.files[name] = content
        return name

    def call(self, resource, data, action=None):
        self.calls.append(action)
        if resource == 'nsconfig':
            return
        row = self.rows.setdefault(data['certkey'], {})
        if action == 'unlink':
            del row['linkcertkeyname']
        elif action == 'link':
            row.update(data)
        else:
            cert = x509.load_pem_x509_certificate(self.files[data['cert']])
            if 'key' in data:
                key = ser.load_pem_private_key(self.files[data['key']], data['passplain'].encode())
                assert key.public_key() == cert.public_key()
            row.update(serial=format(cert.serial_number, 'X'), key=data.get('key'))


class Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = issue('Root')
        cls.ca = issue('CA', cls.root)
        cls.leaf, cls.key = issue('example.org', cls.ca)
        cls.chain = [cls.leaf, cls.ca[0]]

    def test_validate(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            (d/'root').write_bytes(self.root[0].public_bytes(ser.Encoding.PEM))
            (d/'fullchain.pem').write_bytes(b''.join(c.public_bytes(ser.Encoding.PEM) for c in self.chain))
            with patch('nsle.certifi.where', return_value=str(d/'root')):
                for key in [self.key, self.ca[1]]:
                    (d/'privkey.pem').write_bytes(key.private_bytes(ser.Encoding.PEM,
                        ser.PrivateFormat.PKCS8, ser.NoEncryption()))
                    if key is self.key:
                        nsle.validate(d, ['example.org'])
                        with self.assertRaisesRegex(ValueError, 'SAN'):
                            nsle.validate(d, ['other.org'])
                    else:
                        with self.assertRaisesRegex(ValueError, 'mismatch'):
                            nsle.validate(d, ['example.org'])

    def test_deploy(self):
        adc = FakeADC()
        args = adc, 'site', self.chain, self.key
        nsle.deploy(*args, create=True)
        self.assertFalse(adc.files)
        nsle.deploy(*args, apply=True, create=True, save=True)
        self.assertEqual(adc.calls, [None, None, 'link', 'save'])
        adc.calls.clear()
        nsle.deploy(*args, apply=True, save=True)
        self.assertFalse(adc.calls)
        ca = issue('New CA', self.root)
        leaf, key = issue('example.org', ca)
        nsle.deploy(adc, 'site', [leaf, ca[0]], key, apply=True)
        self.assertEqual(adc.calls, [None, 'unlink', 'update', 'link'])

    def test_unknown(self):
        with self.assertRaises(ValueError):
            nsle.deploy(FakeADC(), 'typo', self.chain, self.key, apply=True)


if __name__ == '__main__':
    unittest.main()
