from scripts import mail_operations_worker as worker

def test_pop3_without_trusted_registration_fails_closed():
    from core.mail_provider import MailProviderAccount
    from core.mail_operations import MailOperationError
    import pytest
    account = MailProviderAccount(
        "acct:pop3-iua-primary", "pop3", 60, 1, "all",
    )
    from integrations.mail_pop3_registered import Pop3RegistrationBlocked
    with pytest.raises(Pop3RegistrationBlocked) as error:
        worker._provider(account, None)
    assert str(error.value) == "POP3_TRUSTED_SYSTEMD_CREDENTIALS_REQUIRED"


def test_reject_tampered_registered_account_fields():
    from core.mail_provider import MailProviderAccount, MailProviderCursor
    from core.mail_operations import MailOperationError
    import pytest
    original = MailProviderAccount(
        "acct:gmail-primary", "gmail", 60, 1, "newer_than:7d",
    )
    changed = MailProviderAccount(
        "acct:gmail-primary", "gmail", 60, 100, "in:anywhere",
    )
    router = worker._AccountProviderRouter(
        "gmail", {original.account_ref: original}, None
    )
    with pytest.raises(MailOperationError) as error:
        router.poll(changed, MailProviderCursor(changed.account_ref), max_messages=100)
    assert error.value.reason_code == "MAIL_ACCOUNT_NOT_REGISTERED"
