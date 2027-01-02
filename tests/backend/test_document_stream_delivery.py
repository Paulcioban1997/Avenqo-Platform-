from io import BytesIO

import pytest

from backend.app.services.document_stream_delivery import iter_document_bytes


class Body(BytesIO):
    def __init__(self, contents):
        super().__init__(contents)
        self.requests = []

    def read(self, size=-1):
        assert 0 < size <= 4
        self.requests.append(size)
        return super().read(size)


def test_stream_lazy_and_bounded():
    body = Body(b"0123456789")
    opened = []
    def opener():
        opened.append(True)
        return body
    stream = iter_document_bytes(opener, 10, chunk_bytes=4)
    assert not opened
    assert list(stream) == [b"0123", b"4567", b"89"]
    assert body.requests == [4, 4, 2, 1]
    assert body.closed


@pytest.mark.parametrize("payload,size", [(b"a", 2), (b"ab", 1), (b"a", 0)])
def test_length_mismatch_closes_body(payload, size):
    body = Body(payload)
    with pytest.raises(OSError, match="document"):
        list(iter_document_bytes(lambda: body, size, chunk_bytes=4))
    assert body.closed


def test_cancellation_releases_body():
    body = Body(b"abcdef")
    stream = iter_document_bytes(lambda: body, 6, chunk_bytes=4)
    assert next(stream) == b"abcd"
    stream.close()
    assert body.closed


def test_empty_document_is_checked_and_closed():
    body = Body(b"")
    assert list(iter_document_bytes(lambda: body, 0, chunk_bytes=4)) == []
    assert body.requests == [1]
    assert body.closed


def test_signed_grant_binds_company_document_actor_and_expiry():
    from uuid import uuid4
    from backend.app.services.document_stream_delivery import sign_document_grant, verify_document_grant
    company, document, actor = uuid4(), uuid4(), uuid4()
    secret = b"local-test-secret-not-for-deployment"
    token = sign_document_grant(secret, company, document, actor, 300)
    assert verify_document_grant(secret, token, now=200) == (company, document, actor)
    for value in (token.replace(str(actor), str(uuid4())), token.replace(str(company), str(uuid4())),
                  token.replace(str(document), str(uuid4())), token.replace(":300:", ":301:"), token[3:], token[:-1] + "é", "", "x"*257):
        with pytest.raises(PermissionError):
            verify_document_grant(secret, value, now=200)
    with pytest.raises(PermissionError):
        verify_document_grant(secret, token, now=300)
