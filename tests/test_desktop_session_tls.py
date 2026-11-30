import ssl

from cryptography import x509
from cryptography.hazmat.primitives import serialization

from desktop.tests.session_tls_harness import certificates, verification_code


def test_tls_evidence_follows_suppressed_context_and_never_treats_connection_refusal_as_certificate_failure():
    certificate = ssl.SSLCertVerificationError(1, 'test certificate')
    certificate.verify_code = 18
    inner, outer = RuntimeError('wrapped'), RuntimeError('outer')
    inner.__context__ = certificate
    outer.__cause__ = inner
    assert verification_code(outer) == 18
    assert verification_code(ConnectionRefusedError('refused')) is None
    inner.__context__ = outer
    assert verification_code(outer) is None  # A cycle must terminate.


def test_tls_qa_certificate_is_temporary_and_scoped_to_loopback_ip(tmp_path):
    cert, secret = certificates(tmp_path)
    value = x509.load_pem_x509_certificate(cert.read_bytes())
    names = value.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
    assert [str(ip) for ip in names.get_values_for_type(x509.IPAddress)] == ['127.0.0.1']
    assert names.get_values_for_type(x509.DNSName) == []
    assert (value.not_valid_after_utc - value.not_valid_before_utc).total_seconds() == 3660
    assert serialization.load_pem_private_key(secret.read_bytes(), password=None).key_size == 2048
