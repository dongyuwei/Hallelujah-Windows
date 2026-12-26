VK_BACK = 0x08
VK_TAB = 0x09
VK_RETURN = 0x0D
VK_SHIFT = 0x10
VK_CONTROL = 0x11
VK_MENU = 0x12
VK_ESCAPE = 0x1B
VK_SPACE = 0x20
VK_PRIOR = 0x21
VK_NEXT = 0x22
VK_LEFT = 0x25
VK_UP = 0x26
VK_RIGHT = 0x27
VK_DOWN = 0x28
VK_OEM_3 = 0xC0

SHIFTED_DIGITS = {
    ord("0"): ")",
    ord("1"): "!",
    ord("2"): "@",
    ord("3"): "#",
    ord("4"): "$",
    ord("5"): "%",
    ord("6"): "^",
    ord("7"): "&",
    ord("8"): "*",
    ord("9"): "(",
}


def ascii_char_for_key(key_code, shift=False, caps_lock=False):
    if ord("A") <= key_code <= ord("Z"):
        upper = shift ^ caps_lock
        return chr(key_code if upper else key_code + 32)
    if key_code in SHIFTED_DIGITS:
        return SHIFTED_DIGITS[key_code] if shift else chr(key_code)
    if key_code == VK_OEM_3:
        return "~" if shift else "`"
    if key_code == VK_SPACE:
        return " "
    if key_code == VK_RETURN:
        return "\r"
    if key_code == VK_BACK:
        return "\b"
    if key_code == VK_ESCAPE:
        return "\x1b"
    return "\x00"


def build_key_msg(
    key_code,
    char_code=None,
    ctrl=False,
    alt=False,
    shift=False,
    caps_lock=False,
    seq_num=1,
):
    if char_code is None:
        char_code = ord(ascii_char_for_key(key_code, shift, caps_lock))

    key_states = [0] * 256
    if ctrl:
        key_states[VK_CONTROL] |= 0x80
    if alt:
        key_states[VK_MENU] |= 0x80
    if shift:
        key_states[VK_SHIFT] |= 0x80
    if caps_lock:
        key_states[0x14] |= 0x01
    key_states[key_code] |= 0x80

    return {
        "charCode": char_code,
        "keyCode": key_code,
        "repeatCount": 1,
        "scanCode": 0,
        "isExtended": False,
        "keyStates": key_states,
        "seqNum": seq_num,
    }
