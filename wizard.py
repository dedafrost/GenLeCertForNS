"""Interactive frontend for nsle. Only builds arguments."""
import re
import shlex
from pathlib import Path


def ask(label):
    while True:
        value = input(label + ' › ').strip()
        if value:
            return value


def choose(label, *options):
    print('\n' + label)
    for i, option in enumerate(options, 1):
        print(f'  {i}. {option}')
    while True:
        value = input('Choice [1] › ').strip() or '1'
        if value in map(str, range(1, len(options)+1)):
            return int(value)


def domains():
    kind = choose('Certificate type', 'Single domain', 'Multiple domains (SAN)',
                  'Wildcard (*.example.org)')
    while True:
        raw = ask({1:'Domain', 2:'Domains separated by spaces or commas (wildcards allowed)',
                   3:'Base domain, e.g. example.org'}[kind])
        names = list(dict.fromkeys(x.lower().rstrip('.') for x in re.split(r'[,\s]+', raw)))
        if kind == 3 and len(names) == 1:
            root = names[0].removeprefix('*.')
            names = ['*.' + root]
            if choose('Also include ' + root + '?', 'Yes', 'No') == 1:
                names.insert(0, root)
        elif (kind == 2 and len(names) < 2) or (kind != 2 and len(names) != 1):
            print('Check the number of unique domains.')
            continue
        if all((kind != 1 or '*' not in n) and len(n) <= 253 and '.' in n.removeprefix('*.')
               and all(re.fullmatch(r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?', label)
                       for label in n.removeprefix('*.').split('.')) for n in names):
            return names
        print('Check the DNS names. Use Punycode for internationalized domains.')


def wizard():
    print('nsle  ·  NetScaler 14.1  ·  Press Ctrl+C to exit')
    names = domains()
    args = ['--name', ask('NetScaler certKey name')]
    for name in names:
        args.extend(['-d', name])
    mode = choose('Certificate source', 'Request a Let’s Encrypt staging certificate', 'Issue or renew a production certificate',
                  'Use an existing nsle certificate', 'Use a directory containing fullchain.pem and privkey.pem')
    plugin = []
    if mode <= 2:
        args.extend(['--issue', '--email', ask('Let’s Encrypt account email')])
        if mode == 1:
            args.append('--staging')
        options = ['Manual DNS (TXT)', 'Cloudflare DNS']
        if not any(n.startswith('*.') for n in names):
            options.append('HTTP via webroot')
        auth = choose('Domain validation', *options)
        if auth == 1:
            plugin = ['--manual', '--preferred-challenges', 'dns']
        else:
            path = Path(ask('Path to cloudflare.ini' if auth == 2 else 'Webroot directory')).expanduser()
            if auth == 2:
                if not path.is_file() or path.stat().st_mode & 0o077:
                    raise ValueError('Provide a Cloudflare credentials file with permissions set to 600')
                plugin = ['--dns-cloudflare', '--dns-cloudflare-credentials', str(path.resolve()),
                          '--dns-cloudflare-propagation-seconds', '60']
            else:
                if not path.is_dir():
                    raise ValueError('Webroot directory does not exist')
                plugin = ['--webroot', '-w', str(path.resolve())]
        print('Running Certbot accepts the Let’s Encrypt terms of service on your behalf.')
    elif mode == 4:
        args.extend(['--pem', str(Path(ask('PEM directory')).expanduser())])
    if mode != 1:
        action = choose('NetScaler', 'Skip ADC connection', 'Preview changes', 'Apply changes')
        if action > 1:
            args.extend(['--adc', ask('ADC URL (e.g. https://adc.example.org)'), '--user', ask('Username')])
            ca = input('HTTPS CA file [Requests default CA bundle] › ').strip()
            if ca:
                args.extend(['--ca', str(Path(ca).expanduser())])
            if choose('If the certKey is missing', 'Stop', 'Allow creation') == 2:
                args.append('--create')
            if action == 3:
                args.append('--apply')
                if choose('Save the entire ADC configuration after applying changes?', 'No', 'Yes') == 2:
                    args.append('--save')
    if plugin:
        args += ['--'] + plugin
    print('\n' + shlex.join(['./nsle'] + args))
    if input('Run this command? [y/N] › ').strip().lower() not in ('yes', 'y'):
        raise SystemExit('Cancelled')
    return args
