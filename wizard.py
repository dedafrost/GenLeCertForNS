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
        value = input('Выбор [1] › ').strip() or '1'
        if value in map(str, range(1, len(options)+1)):
            return int(value)


def domains():
    kind = choose('Тип сертификата', 'Один домен', 'Несколько имён (SAN)',
                  'Wildcard (*.example.org)')
    while True:
        raw = ask({1:'Домен', 2:'Домены через пробел или запятую, можно с *.',
                   3:'Базовый домен, например example.org'}[kind])
        names = list(dict.fromkeys(x.lower().rstrip('.') for x in re.split(r'[,\s]+', raw)))
        if kind == 3 and len(names) == 1:
            root = names[0].removeprefix('*.')
            names = ['*.' + root]
            if choose('Добавить сам ' + root + '?', 'Да', 'Нет') == 1:
                names.insert(0, root)
        elif (kind == 2 and len(names) < 2) or (kind != 2 and len(names) != 1):
            print('Проверьте количество уникальных имён.')
            continue
        if all((kind != 1 or '*' not in n) and len(n) <= 253 and '.' in n.removeprefix('*.')
               and all(re.fullmatch(r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?', label)
                       for label in n.removeprefix('*.').split('.')) for n in names):
            return names
        print('Проверьте DNS-имена. Для международных доменов используйте Punycode.')


def wizard():
    print('nsle  ·  NetScaler 14.1  ·  Ctrl+C для выхода')
    names = domains()
    args = ['--name', ask('Имя certKey на ADC')]
    for name in names:
        args.extend(['-d', name])
    mode = choose('Источник', 'Тестовый выпуск Let’s Encrypt', 'Рабочий выпуск или продление',
                  'Уже выпущенный в nsle', 'Папка с fullchain.pem и privkey.pem')
    plugin = []
    if mode <= 2:
        args.extend(['--issue', '--email', ask('Email для Let’s Encrypt')])
        if mode == 1:
            args.append('--staging')
        options = ['DNS вручную (TXT)', 'DNS через Cloudflare']
        if not any(n.startswith('*.') for n in names):
            options.append('HTTP через webroot')
        auth = choose('Подтверждение домена', *options)
        if auth == 1:
            plugin = ['--manual', '--preferred-challenges', 'dns']
        else:
            path = Path(ask('Путь к cloudflare.ini' if auth == 2 else 'Папка webroot')).expanduser()
            if auth == 2:
                if not path.is_file() or path.stat().st_mode & 0o077:
                    raise ValueError('Нужен файл Cloudflare с правами 600')
                plugin = ['--dns-cloudflare', '--dns-cloudflare-credentials', str(path.resolve()),
                          '--dns-cloudflare-propagation-seconds', '60']
            else:
                if not path.is_dir():
                    raise ValueError('Нет папки webroot')
                plugin = ['--webroot', '-w', str(path.resolve())]
        print('При запуске Certbot вы принимаете условия Let’s Encrypt.')
    elif mode == 4:
        args.extend(['--pem', str(Path(ask('Папка PEM')).expanduser())])
    if mode != 1:
        action = choose('NetScaler', 'Без подключения', 'Показать план', 'Применить изменения')
        if action > 1:
            args.extend(['--adc', ask('Адрес https://adc.example.org'), '--user', ask('Логин')])
            ca = input('Файл CA для HTTPS [системное доверие Requests] › ').strip()
            if ca:
                args.extend(['--ca', str(Path(ca).expanduser())])
            if choose('Если certKey отсутствует', 'Остановиться', 'Разрешить создание') == 2:
                args.append('--create')
            if action == 3:
                args.append('--apply')
                if choose('Сохранить всю конфигурацию ADC после изменений?', 'Нет', 'Да') == 2:
                    args.append('--save')
    if plugin:
        args += ['--'] + plugin
    print('\n' + shlex.join(['./nsle'] + args))
    if input('Выполнить? [да/Нет] › ').strip().lower() not in ('да', 'yes', 'y'):
        raise SystemExit('Отменено')
    return args
