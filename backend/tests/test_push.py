from cryptography.hazmat.primitives.asymmetric import ec

from app import push

# Source: https://www.rfc-editor.org/rfc/rfc8291#section-5
SERVER_PRIVATE = "yfWPiYE-n46HLnH0KqZOF1fJJU3MYrct3AELtAQ-oRw"
PHONE_PUBLIC = (
    "BCVxsr7N_eNgVRqvHtD0zTZsEc6-VV-JvLexhqUzORcxaOzi6-AYWXvTBHm4bjyPjs7Vd8pZGH6SRpkNtoIAiw4"
)
SALT = "DGv6ra1nlYgDCS1FRnbzlw"
AUTH = "BTBZMqHH6r4Tts7J_aSIgg"
SEALED = (
    "DGv6ra1nlYgDCS1FRnbzlwAAEABBBP4z9KsN6nGRTbVYI_c7VJSPQTBtkgcy27ml"
    "mlMoZIIgDll6e3vCYLocInmYWAmS6TlzAC8wEqKK6PBru3jl7A_yl95bQpu6cVPT"
    "pK4Mqgkf1CXztLVBSt2Ks3oZwbuwXPXLWyouBWLVWGNWQexSgSxsj_Qulcy4a-fN"
)


def test_a_message_is_sealed_exactly_as_the_standard_example():
    mine = ec.derive_private_key(int.from_bytes(push.unb64(SERVER_PRIVATE)), ec.SECP256R1())
    plain = b"When I grow up, I want to be a watermelon"
    sealed = push.encrypt(plain, PHONE_PUBLIC, AUTH, salt=push.unb64(SALT), mine=mine)
    assert push.b64(sealed) == SEALED
