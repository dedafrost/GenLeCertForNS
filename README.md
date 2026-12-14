# nsle for macOS and Linux

Issue and renew Let’s Encrypt certificates with Certbot and deploy them to NetScaler 14.1 through the NITRO API. The [Windows branch](https://github.com/dedafrost/GenLeCertForNS/tree/windows) contains the original PowerShell version.

## Quick start

Install Python 3.11 or later with `venv` and make sure OpenSSL 3 or later is on your PATH. Run the following commands as a regular user.

```sh
git clone https://github.com/dedafrost/GenLeCertForNS.git
cd GenLeCertForNS
./nsle
```

The first run installs dependencies in `.venv`. Run `./nsle --menu` to open the wizard explicitly or `./nsle --help` to see the command-line options.

Choose a single domain, multiple domains (SAN), or a wildcard. A wildcard such as `*.example.org` covers `www.example.org` but excludes `example.org`. The wizard offers to include the base domain separately. Choose SAN to mix wildcard and ordinary names. If any name contains a wildcard, the wizard offers only DNS validation.

The wizard prints the command before running it. Press Enter at the final prompt to cancel. **Preview changes** leaves the ADC untouched. If you also select production issuance, Certbot will still contact Let’s Encrypt. Use an existing certificate to preview deployment alone.

## Issue a certificate

Start with the staging server. The `--issue` flag runs Certbot and accepts the Let’s Encrypt terms of service on your behalf. Follow the prompts to add DNS TXT records.

```sh
./nsle --issue --staging --email admin@example.org --name site \
  -d example.org -d '*.example.org' -- --manual --preferred-challenges dns
```

Remove `--staging` for production. The two environments have separate directories under `~/.local/share/nsle`.

For unattended renewal, replace the arguments after `--` with one of these options.

- **Cloudflare DNS** — `--non-interactive --dns-cloudflare --dns-cloudflare-credentials "$HOME/.config/nsle/cloudflare.ini" --dns-cloudflare-propagation-seconds 60`. Set the file permissions to `600` and add `dns_cloudflare_api_token = YOUR_TOKEN`. Grant DNS Edit access only to the relevant zone.
- **HTTP webroot** — `--non-interactive --webroot -w /path/to/webroot`. Remove wildcard names from the request. Each domain must serve files from the webroot’s `.well-known/acme-challenge/` directory over HTTP on port 80. Configure any required ADC routing rules yourself.

Install other Certbot plugins with `.venv/bin/python -m pip install PACKAGE_NAME`.

## Preview and deploy

```sh
./nsle --name site -d example.org -d '*.example.org' \
  --adc https://adc.example.org --user certbot --ca /path/to/adc-ca.pem
```

Specify the exact certKey name and all DNS names on the certificate. Add `--create` to allow a new certKey. To use an external certificate, pass `--pem /path/to/directory` with `fullchain.pem` and an unencrypted `privkey.pem` in that directory. Omit `--adc` and `--user` for local validation only. Omit `--ca` if Requests already trusts the ADC management certificate.

By default, nsle reads the ADC configuration and displays a plan. Enter the password at the prompt or supply `NSLE_PASSWORD` through a secret manager for unattended runs.

- `--apply` uploads files, creates missing intermediate CA objects and updates the certKey in place. Bind any new certKey to the VIP manually.
- `--save` saves the entire ADC configuration after changes, including any pending changes from other administrators.

## Schedule renewals

Use launchd or cron to run the production `--issue` command daily with an automated validation plugin. Include the ADC options and `--apply` before the `--` separator to deploy renewed certificates. Without `--issue`, nsle skips ACME requests. Set up the schedule separately.

## Testing and limitations

Run `.venv/bin/python -m unittest -v` after the first launch. The tests use a simulated ADC. Verify deployment on a test appliance before using it in production.

nsle uses `sslcertkey` objects. It does not manage `sslcertkeybundle`. The NITRO account needs permission to read and modify `sslcertkey`, upload files through `systemfile` and optionally save `nsconfig`.

Chain updates are not atomic. If an operation fails, inspect the links, files and running configuration before retrying. Old files remain on the ADC. Verify the certificate chain served by the VIP after deployment. HA coordination, partitions and full configuration rollback require manual handling.
