# nsle для macOS и Linux

Утилита для выпуска и продления сертификатов Let’s Encrypt и их установки на NetScaler 14.1. Версия PowerShell для Windows доступна в [ветке windows](https://github.com/dedafrost/GenLeCertForNS/tree/windows).

## Быстрый старт

```sh
git clone https://github.com/dedafrost/GenLeCertForNS.git
cd GenLeCertForNS
./nsle
```

Запустите `./nsle` в терминале или `./nsle --menu`. Мастер предлагает один домен, SAN или wildcard. Для wildcard можно добавить сам базовый домен. Например, *.example.org покрывает www.example.org, но не example.org. Для смеси обычных имён и wildcard выберите SAN. При наличии wildcard доступна только проверка DNS.

Мастер показывает готовую команду до запуска. Enter в конце отменяет выполнение. Для NetScaler 14.1 используются объекты sslcertkey. Чтобы сначала увидеть план, выберите «Показать план» с уже выпущенным сертификатом. При выборе рабочего выпуска запрос в Let’s Encrypt выполняется даже в режиме просмотра плана ADC.

Нужны Python 3.11+ с venv и OpenSSL 3+ в PATH. Запускайте от обычного пользователя. В распакованной копии первый запуск ./nsle --help установит зависимости в .venv. Проверка — .venv/bin/python -m unittest -v.

## Выпуск

Для проверки DNS вручную добавьте TXT по подсказкам Certbot. Флаг --issue вызывает Certbot и принимает условия Let's Encrypt от вашего имени. Сначала используйте тестовый сервер.

```sh
./nsle --issue --staging --email admin@example.org --name site \
  -d example.org -d '*.example.org' -- --manual --preferred-challenges dns
```

Для рабочего сертификата уберите --staging. Тестовые и рабочие данные раздельно хранятся в ~/.local/share/nsle. Для автоматизации можно заменить всё после разделителя -- одним из вариантов ниже.

* Cloudflare — `--non-interactive --dns-cloudflare --dns-cloudflare-credentials "$HOME/.config/nsle/cloudflare.ini" --dns-cloudflare-propagation-seconds 60`. В файле с правами 600 нужна строка `dns_cloudflare_api_token = ВАШ_ТОКЕН` с правами DNS Edit только для нужной зоны.
* HTTP — `--non-interactive --webroot -w /path/to/webroot`. Для этого уберите wildcard. Все домены должны отдавать файлы из .well-known/acme-challenge по HTTP на порту 80 из указанной папки. Правила на ADC утилита не создаёт.
* Другие плагины устанавливаются через .venv/bin/python -m pip install ИМЯ_ПАКЕТА.

## Проверка и установка

```sh
./nsle --name site -d example.org -d '*.example.org' \
  --adc https://adc.example.org --user certbot --ca /path/to/adc-ca.pem
```

Укажите точное имя существующего certKey и полный набор SAN. Для нового объекта добавьте --create. Для уже готовой пары добавьте --pem /папка/с/файлами (fullchain.pem и незашифрованный privkey.pem). Без --adc и --user выполняется только локальная проверка. Для публично доверенного HTTPS на ADC опустите --ca.

Без --apply выполняется только чтение ADC. Пароль запрашивается в терминале. Для фонового запуска можно передать NSLE_PASSWORD из менеджера секретов. При --apply утилита загружает файлы, создаёт недостающие промежуточные CA и обновляет certKey на месте. Новый объект привяжите к VIP самостоятельно. --save сохраняет всю конфигурацию ADC при изменениях, включая чужие несохранённые правки.

Для продления повторяйте рабочую команду --issue с автоматическим плагином ежедневно через launchd или cron. Добавьте параметры ADC и --apply перед разделителем -- для установки. Без --issue обращения к ACME нет. Планировщик автоматически не устанавливается.

Сначала проверьте на тестовом ADC. Используется обычный sslcertkey, не sslcertkeybundle. Требуются права NITRO на чтение и изменение sslcertkey, загрузку systemfile и при необходимости сохранение nsconfig. Обновление цепочки не атомарно. При ошибке проверьте link, файлы и состояние конфигурации перед повтором. Старые файлы не удаляются. После установки проверьте выдаваемую цепочку на VIP. HA, разделы и откат всей конфигурации не автоматизированы.
