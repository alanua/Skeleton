# Mail Operations

Mail Operations runs as a provider-neutral worker behind Skeleton Scheduler. The
Scheduler database is the only authority for due work. Mail provider cursors and
message processing state are idempotency records only; they do not decide when
work is due.

## Runtime

The scheduler route is `workflow:mail.poll_provider`. A schedule payload carries
a typed `skeleton.mail_poll_packet.v1` account reference and policy envelope.
`MailRuntime` dispatches that packet, asks the configured provider adapter for
normalized `MailEnvelope` objects, processes each envelope through
`core.mail_operations`, and writes a public-safe receipt.

Gmail is the first active adapter, implemented at `adapters/gmail_mail_provider.py`.
The adapter normalizes Gmail message metadata and snippets; it does not send,
delete, label, archive, or schedule mail.

Gmail OAuth material is resolved only through the provider-neutral
`CredentialBroker` with the Bitwarden backend. For `acct:gmail-primary`, runtime
must first provide exactly one opaque Bitwarden reference in the encrypted
systemd credential `skeleton-secret-reference-index` using schema
`skeleton.secret_reference_index.v1`. If that registration is absent or
ambiguous, credential resolution fails closed with `REFERENCE_BOOTSTRAP_REQUIRED`
or `REFERENCE_REGISTRATION_AMBIGUOUS`; the worker must not query vault projects,
list secrets, export vault data, or read unrelated values. The actual OAuth
bundle remains in Bitwarden and is delivered only ephemerally to the Gmail
provider.

Installing the worker copies code and units but leaves
`skeleton-mail-operations.timer` disabled. Activation is a separate registered
maintenance operation, `mail_gmail_primary_registered_activation_v1`, after
operator-reviewed exact-main runtime sync. It performs exact-main preflight,
binds the registered opaque reference, runs exactly one read-only Gmail canary,
and only on canary pass enables/starts the canonical worker timer and verifies
bounded systemd health.

## Operator Handoff

Important mail produces a Ukrainian operator packet. Telegram handoff is kept
behind `integrations/mail_telegram.py`, which builds typed callback packets and
stable idempotency keys. Code generation must not perform live Telegram sends.

## Policy

Invoice mail and technical mail are explicit policy categories:

- `mail.invoice.v1` routes invoice/rechnung/payment mail to operator review.
- `mail.technical.v1` routes incident/outage/error mail to operator review.
- general important/deadline mail routes through `mail.important.v1`.

All receipts are public-safe and assert that no live external side effects were
executed.


## UA.FM POP3 onboarding (PRIVATE / NEEDS_OPERATOR)

The UA.FM adapter is account-locked to `acct:pop3-iua-primary`, TLS
`pop.ua.fm:995`, and the read-only `mail.pop3.readonly` action. It uses
the existing `CredentialBroker` and `MailRuntime`. It reads UIDL and TOP 0
**headers only**; full message bodies and attachments are not supported.

The existing encrypted Bitwarden Machine Account access token is reused by
the mail systemd service. This does **not** copy or mutate the token or give
the service the Runner's reference index. The mail service requires its
own encrypted `mail-secret-reference-index.cred`, granting exactly:
`mail-pop3-iua / login` and `mail-pop3-iua / password`. The mail action
approval and namespace key are separate encrypted credentials.

On an operator-controlled, trusted Hetzner session, the root-owned
`/opt/skeleton-mail-operations/mail_reference_index_bootstrap.py` accepts
**only** a private JSON object from standard input with `login_ref` and
`password_ref`. The two references are obtained directly from the
private Home Secrets registration `i.ua / alvian-ua-fm`, not copied into
GitHub, chat, shell argv, command history, plaintext files, or logs. Both
`bitwarden-sm:<UUID>` and bare UUID forms are accepted; the bootstrap
normalizes them to bare UUIDs, encrypts the mail-only index with
`systemd-creds`, verifies round-trip decryption and installs atomically.
It returns only a status and count. It rejects duplicates and an existing
index, and does not access the Bitwarden vault or mailbox.

If no trusted operator-only input route is available, STOP at
`NEEDS_OPERATOR`: do not copy private references through an agent,
substitute Runner's existing reference index, or bypass a denied operation.
Neither the bootstrap installer nor normal `Mail Worker` installation
runs the bootstrap. Keep the timer disabled until a separately reviewed
live read-only canary passes. Production source registration and operator
approval are independent gates; a test PASS does not authorize activation.
